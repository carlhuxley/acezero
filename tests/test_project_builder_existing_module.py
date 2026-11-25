# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from types import SimpleNamespace

import pytest

from acezero.cli.project_builder import ProjectBuilder
from acezero.cli.project_options import ProjectOptions
from acezero.contracts.module_architect import FunctionSpec, IntegrationTest, ModuleContract
from acezero.contracts.project_architect import ModuleSpec, ProjectPlan


def _plan(*modules):
    return ProjectPlan(spec="x", modules=list(modules))


@pytest.fixture
def dirs(tmp_path):
    src = tmp_path / "src"
    tests = tmp_path / "tests"
    src.mkdir(parents=True, exist_ok=True)
    tests.mkdir(parents=True, exist_ok=True)
    return tmp_path, src, tests


class FakeArchitect:
    def __init__(self):
        self.existing_code_by_module = {}

    def generate_module_contract(self, requirement, *args, existing_code=None, **kwargs):
        self.existing_code_by_module["cli"] = existing_code
        contract = ModuleContract(
            id="cli-1",
            name="cli",
            description="the cli module",
            shared_state="",
            functions=[FunctionSpec("cli_fn", "() -> str", "does a thing")],
            integration_tests=[IntegrationTest("cli_works", "", ["cli_fn()"], "True")],
            complexity=1,
        )
        return SimpleNamespace(
            success=True,
            contract=contract,
            id=contract.id,
            name=contract.name,
            description=contract.description,
            shared_state=contract.shared_state,
            functions=contract.functions,
            integration_tests=contract.integration_tests,
            complexity=contract.complexity,
            error=None,
        )


class FakeBuilder:
    def build(self, *args, **kwargs):
        return SimpleNamespace(
            success=True,
            module_code="def cli_fn():\n    return 'built'\n",
            total_cycles=1,
            cycles=[],
            learned_bullets=[],
            error=None,
        )

    def build_module(self, *args, **kwargs):
        return self.build(*args, **kwargs)


def test_existing_cli_source_is_passed_to_its_architect(dirs):
    project_root, src_dir, test_dir = dirs
    existing_source = "def cli_fn():\n    return 'v1'\n"
    (src_dir / "cli.py").write_text(existing_source)
    architect = FakeArchitect()

    project_builder = ProjectBuilder(
        options=ProjectOptions(llm_client=object()),
        architect_factory=lambda: architect,
        builder_factory=FakeBuilder,
        assembler=lambda t, s, **kw: (True, []),
    )
    plan = _plan(ModuleSpec("cli", "the cli module"))

    project_builder.build(plan, project_root, src_dir, test_dir)

    assert architect.existing_code_by_module == {"cli": existing_source}


def test_existing_core_and_new_dependent_web_receive_distinct_architect_arguments(dirs):
    project_root, src_dir, test_dir = dirs
    existing_source = "def core_fn():\n    return 1\n"
    (src_dir / "core.py").write_text(existing_source)

    class RecordingArchitect:
        def __init__(self):
            self.calls = {}
            self.module_names = ("core", "web")

        def generate_module_contract(self, requirement, *args, **kwargs):
            name = self.module_names[len(self.calls)]
            self.calls[name] = kwargs
            contract = ModuleContract(
                id=f"{name}-1",
                name=name,
                description=f"the {name} module",
                shared_state="",
                functions=[FunctionSpec(f"{name}_fn", "() -> int", "does a thing")],
                integration_tests=[
                    IntegrationTest(f"{name}_works", "", [f"{name}_fn()"], "True")
                ],
                complexity=1,
            )
            return SimpleNamespace(
                success=True,
                contract=contract,
                id=contract.id,
                name=contract.name,
                description=contract.description,
                shared_state=contract.shared_state,
                functions=contract.functions,
                integration_tests=contract.integration_tests,
                complexity=contract.complexity,
                error=None,
            )

    architect = RecordingArchitect()
    project_builder = ProjectBuilder(
        options=ProjectOptions(llm_client=object()),
        architect_factory=lambda: architect,
        builder_factory=FakeBuilder,
        assembler=lambda t, s, **kw: (True, []),
    )
    plan = _plan(
        ModuleSpec("core", "the core module"),
        ModuleSpec("web", "the web module", depends_on=("core",)),
    )

    result = project_builder.build(plan, project_root, src_dir, test_dir)

    assert len(architect.calls) == 2
    assert architect.calls["core"]["existing_code"] == existing_source
    assert architect.calls["web"].get("existing_code") is None
    assert len(result.outcomes) == 2
    assert {outcome.name for outcome in result.outcomes} == {"core", "web"}
    assert all(outcome.status.value == "built" for outcome in result.outcomes)


def test_retry_uses_cli_source_from_before_the_failed_build(dirs):
    project_root, src_dir, test_dir = dirs
    existing_source = "def cli_fn():\n    return 'v1'\n"
    (src_dir / "cli.py").write_text(existing_source)

    class RecordingArchitect(FakeArchitect):
        def __init__(self):
            super().__init__()
            self.existing_code_calls = []

        def generate_module_contract(self, requirement, *args, existing_code=None, **kwargs):
            self.existing_code_calls.append(existing_code)
            return super().generate_module_contract(
                requirement, *args, existing_code=existing_code, **kwargs
            )

    class FailOnceBuilder:
        def __init__(self):
            self.attempts = 0
            self.successful_builder = FakeBuilder()

        def build(self, *args, **kwargs):
            self.attempts += 1
            if self.attempts == 1:
                return SimpleNamespace(
                    success=False,
                    module_code="FAILED ATTEMPT\n",
                    total_cycles=1,
                    error="boom",
                )
            return self.successful_builder.build(*args, **kwargs)

        def build_module(self, *args, **kwargs):
            return self.build(*args, **kwargs)

    architect = RecordingArchitect()
    builder = FailOnceBuilder()
    project_builder = ProjectBuilder(
        options=ProjectOptions(llm_client=object()),
        architect_factory=lambda: architect,
        builder_factory=lambda: builder,
        assembler=lambda t, s, **kw: (True, []),
    )

    project_builder.build(_plan(ModuleSpec("cli", "the cli module")), project_root, src_dir, test_dir)

    assert len(architect.existing_code_calls) == 2
    assert architect.existing_code_calls[0] == existing_source
    assert architect.existing_code_calls[1] == existing_source


def test_a_module_whose_last_build_failed_gets_no_existing_source(dirs):
    # Added in review: a failed build leaves junk on disk, not code to keep.
    import json

    project_root, src_dir, test_dir = dirs
    (src_dir / "cli.py").write_text("FAILED ATTEMPT\n")
    (project_root / ".ace").mkdir()
    (project_root / ".ace" / "module_status.json").write_text(json.dumps({"cli": "failed"}))
    architect = FakeArchitect()

    ProjectBuilder(
        options=ProjectOptions(llm_client=object()),
        architect_factory=lambda: architect,
        builder_factory=FakeBuilder,
        assembler=lambda t, s, **kw: (True, []),
    ).build(_plan(ModuleSpec("cli", "the cli module")), project_root, src_dir, test_dir)

    assert architect.existing_code_by_module == {"cli": None}
