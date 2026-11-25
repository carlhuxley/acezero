# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_entry_assembly_extra_tests_and_failed_core_outcomes(tmp_path):
    from types import SimpleNamespace

    from acezero.cli.project_assembly import ENTRY_SMOKE_TEST, entry_smoke_test
    from acezero.cli.project_builder import ModuleStatus, ProjectBuilder
    from acezero.cli.project_options import ProjectOptions
    from acezero.contracts.module_architect import FunctionSpec, ModuleContract
    from acezero.contracts.project_architect import ModuleSpec, ProjectPlan

    class Architect:
        def generate_module_contract(
            self, *, requirement, context=None, contract_yaml=None, existing_code=None
        ):
            name = requirement.split()[1]
            return SimpleNamespace(
                success=True,
                contract=ModuleContract(
                    id=f"{name}-1",
                    name=name,
                    description=f"the {name} module",
                    shared_state="",
                    functions=[FunctionSpec(f"{name}_fn", "() -> int", "does a thing")],
                    integration_tests=[],
                    complexity=1,
                ),
                error=None,
            )

    class Builder:
        def __init__(self, *, fail_core=False):
            self.fail_core = fail_core
            self.calls = {}

        def build_module(
            self, contract, dep_modules=None, known_project_modules=None, **kwargs
        ):
            count = self.calls.get(contract.name, 0) + 1
            self.calls[contract.name] = count
            success = not (self.fail_core and contract.name == "core")
            return SimpleNamespace(
                success=success,
                module_code=f"def {contract.name}_fn():\n    return 1\n",
                total_cycles=1,
                error=None if success else "boom",
            )

    plan = ProjectPlan(
        spec="x",
        modules=[
            ModuleSpec("core", "the core module"),
            ModuleSpec("cli", "the cli module", depends_on=("core",)),
        ],
    )

    recorded_extra_tests = []
    successful_statuses = []
    for entry in ("", "cli"):
        root = tmp_path / (entry or "no-entry")
        src_dir = root / "src"
        test_dir = root / "tests"
        src_dir.mkdir(parents=True, exist_ok=True)
        test_dir.mkdir(parents=True, exist_ok=True)

        def assembler(test_dir, src_dir, *, extra_tests):
            recorded_extra_tests.append(dict(extra_tests))
            return True, []

        project = ProjectBuilder(
            options=ProjectOptions(llm_client=object(), entry=entry),
            architect_factory=Architect,
            builder_factory=Builder,
            assembler=assembler,
        )
        result = project.build(plan, root, src_dir, test_dir)
        successful_statuses.append([outcome.status for outcome in result.outcomes])

    assert recorded_extra_tests == [
        {},
        {ENTRY_SMOKE_TEST: entry_smoke_test("cli")},
    ]
    assert successful_statuses == [
        [ModuleStatus.BUILT, ModuleStatus.BUILT],
        [ModuleStatus.BUILT, ModuleStatus.BUILT],
    ]

    failed_extra_tests = []
    failed_root = tmp_path / "failed"
    failed_src_dir = failed_root / "src"
    failed_test_dir = failed_root / "tests"
    failed_src_dir.mkdir(parents=True, exist_ok=True)
    failed_test_dir.mkdir(parents=True, exist_ok=True)

    def failed_assembler(test_dir, src_dir, *, extra_tests):
        failed_extra_tests.append(dict(extra_tests))
        return True, []

    failed_project = ProjectBuilder(
        options=ProjectOptions(llm_client=object()),
        architect_factory=Architect,
        builder_factory=lambda: Builder(fail_core=True),
        assembler=failed_assembler,
    )
    failed_result = failed_project.build(
        plan, failed_root, failed_src_dir, failed_test_dir
    )

    assert failed_extra_tests == []
    assert [outcome.status for outcome in failed_result.outcomes] == [
        ModuleStatus.FAILED,
        ModuleStatus.BLOCKED,
    ]


def test_project_builder_build_delegates_through_a_thin_loop():
    import ast
    from pathlib import Path

    source = Path("acezero/cli/project_builder.py").read_text()
    tree = ast.parse(source)
    project_builder = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "ProjectBuilder"
    )
    methods = [
        node.name
        for node in project_builder.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    assert methods == [
        "__init__",
        "_default_architect",
        "_default_builder",
        "_default_iterative_runner",
        "build",
        "_build_planned_module",
        "_run_project_assembly",
        "_build_module",
        "_persist_dependency_graph",
        "_emit",
    ]

    build = next(
        node
        for node in project_builder.body
        if isinstance(node, ast.FunctionDef) and node.name == "build"
    )
    self_calls = [
        node
        for node in ast.walk(build)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "self"
    ]
    assert sum(call.func.attr == "_build_planned_module" for call in self_calls) == 1
    assert sum(call.func.attr == "_run_project_assembly" for call in self_calls) == 1

    assert sum(
        isinstance(node, (ast.If, ast.For, ast.While, ast.IfExp))
        for node in ast.walk(build)
    ) <= 10
    assert not any(isinstance(node, ast.Try) for node in ast.walk(build))
    assert "if extra_tests else {}" not in source


def test_app_retry_builds_then_resume_skips_with_exact_helper_signature(tmp_path):
    import inspect
    from types import SimpleNamespace

    from acezero.cli.project_builder import ModuleStatus, ProjectBuilder
    from acezero.cli.project_options import ProjectOptions
    from acezero.contracts.module_architect import FunctionSpec, ModuleContract
    from acezero.contracts.project_architect import ModuleSpec, ProjectPlan

    class Architect:
        def generate_module_contract(
            self, *, requirement, context=None, contract_yaml=None, existing_code=None
        ):
            name = requirement.split()[1]
            return SimpleNamespace(
                success=True,
                contract=ModuleContract(
                    id=f"{name}-1",
                    name=name,
                    description=f"the {name} module",
                    shared_state="",
                    functions=[FunctionSpec(f"{name}_fn", "() -> int", "does a thing")],
                    integration_tests=[],
                    complexity=1,
                ),
                error=None,
            )

    class Builder:
        def __init__(self):
            self.calls = {}

        def build_module(
            self, contract, dep_modules=None, known_project_modules=None, **kwargs
        ):
            count = self.calls.get(contract.name, 0) + 1
            self.calls[contract.name] = count
            success = contract.name != "app" or count > 1
            return SimpleNamespace(
                success=success,
                module_code=f"def {contract.name}_fn():\n    return 1\n",
                total_cycles=1,
                error=None if success else "boom",
            )

    plan = ProjectPlan(
        spec="x",
        modules=[
            ModuleSpec("core", "the core module"),
            ModuleSpec("app", "the app module", depends_on=("core",)),
        ],
    )
    root = tmp_path
    src_dir = root / "src"
    test_dir = root / "tests"
    src_dir.mkdir(parents=True, exist_ok=True)
    test_dir.mkdir(parents=True, exist_ok=True)
    builder = Builder()
    project = ProjectBuilder(
        options=ProjectOptions(llm_client=object()),
        architect_factory=Architect,
        builder_factory=lambda: builder,
        assembler=lambda test_dir, src_dir, **kwargs: (True, []),
    )

    result = project.build(
        plan, root, src_dir, test_dir, stop_on_failure=True
    )
    assert [outcome.status for outcome in result.outcomes] == [
        ModuleStatus.BUILT,
        ModuleStatus.BUILT,
    ]
    assert builder.calls["app"] == 2

    parameters = list(
        inspect.signature(ProjectBuilder._build_planned_module).parameters.values()
    )
    assert [parameter.name for parameter in parameters] == [
        "self",
        "module",
        "by_name",
        "built_paths",
        "module_status",
        "src_dir",
        "test_dir",
        "resume",
    ]
    assert all(
        parameter.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
        and parameter.default is inspect.Parameter.empty
        for parameter in parameters[:7]
    )
    assert (
        parameters[7].kind is inspect.Parameter.KEYWORD_ONLY
        and parameters[7].default is inspect.Parameter.empty
    )

    calls_before_resume = dict(builder.calls)
    resumed = project.build(plan, root, src_dir, test_dir, resume=True)
    assert [outcome.status for outcome in resumed.outcomes] == [
        ModuleStatus.SKIPPED,
        ModuleStatus.SKIPPED,
    ]
    assert builder.calls == calls_before_resume
