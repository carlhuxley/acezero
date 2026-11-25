# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import dataclasses
from pathlib import Path
from types import SimpleNamespace

import pytest

from acezero.cli.batch_module_build import ModuleBuildRequest, build_batch_module
from acezero.contracts.project_architect import ModuleSpec


def test_module_build_request_defaults_are_frozen_and_ordered():
    request = ModuleBuildRequest(
        ModuleSpec("db", "the db module"),
        Path("src/db.py"),
        Path("tests/test_db.py"),
    )

    assert request.built_paths == ()
    assert request.by_name == {}
    assert request.existing_code is None
    assert request.entry is False
    with pytest.raises(dataclasses.FrozenInstanceError):
        request.entry = True
    assert [field.name for field in dataclasses.fields(request)] == [
        "module",
        "impl_path",
        "test_path",
        "built_paths",
        "by_name",
        "existing_code",
        "entry",
    ]


def test_batch_architect_always_receives_existing_code(tmp_path):
    module = ModuleSpec("db", "the db module", contract_yaml="name: db")

    class Architect:
        def __init__(self):
            self.calls = []

        def generate_module_contract(self, **kwargs):
            self.calls.append(kwargs)
            return SimpleNamespace(success=False, contract=None, error="architect boom")

    architect = Architect()
    request = ModuleBuildRequest(module, tmp_path / "src/db.py", tmp_path / "tests/test_db.py")
    build_batch_module(request, architect=architect, builder=object())

    assert len(architect.calls) == 1
    assert architect.calls[0] == {
        "requirement": "the db module",
        "context": None,
        "contract_yaml": "name: db",
        "existing_code": None,
    }

    existing_code = "def db_fn():\n    return 0\n"
    architect = Architect()
    request = ModuleBuildRequest(
        module,
        tmp_path / "src/db.py",
        tmp_path / "tests/test_db.py",
        existing_code=existing_code,
    )
    build_batch_module(request, architect=architect, builder=object())

    assert len(architect.calls) == 1
    assert architect.calls[0] == {
        "requirement": "the db module",
        "context": None,
        "contract_yaml": "name: db",
        "existing_code": existing_code,
    }


def test_batch_architect_failure_returns_failed_outcome_without_writing(tmp_path):
    from acezero.cli.project_builder import ModuleOutcome, ModuleStatus

    module = ModuleSpec("db", "the db module")
    impl_path = tmp_path / "src/db.py"
    test_path = tmp_path / "tests/test_db.py"

    class Architect:
        def generate_module_contract(self, **kwargs):
            return SimpleNamespace(
                success=False,
                contract=None,
                error="architect boom",
            )

    class Builder:
        def __init__(self):
            self.calls = []

        def build_module(self, *args, **kwargs):
            self.calls.append((args, kwargs))

    builder = Builder()
    outcome = build_batch_module(
        ModuleBuildRequest(module, impl_path, test_path),
        architect=Architect(),
        builder=builder,
    )

    assert outcome == ModuleOutcome(
        "db",
        ModuleStatus.FAILED,
        error="architect: architect boom",
    )
    assert builder.calls == []
    assert not impl_path.exists()
    assert not test_path.exists()


def test_batch_architect_context_extracts_functions_and_constants_and_omits_empty_context(tmp_path):
    from acezero.contracts.module_architect import CodebaseContext

    src = tmp_path / "src"
    src.mkdir(parents=True, exist_ok=True)
    core_path = src / "core.py"
    core_path.write_text("LIMIT = 3\n\ndef core_fn(x):\n    return x\n")
    blank_path = src / "blank.py"
    blank_path.write_text("\n")

    module = ModuleSpec("web", "the web module")

    class Architect:
        def __init__(self):
            self.contexts = []

        def generate_module_contract(self, **kwargs):
            self.contexts.append(kwargs["context"])
            return SimpleNamespace(success=False, contract=None, error="stop")

    def run_with_built_path(path):
        architect = Architect()
        build_batch_module(
            ModuleBuildRequest(
                module,
                src / "web.py",
                tmp_path / "tests/test_web.py",
                built_paths=(path,),
            ),
            architect=architect,
            builder=object(),
        )
        assert len(architect.contexts) == 1
        return architect.contexts[0]

    context = run_with_built_path(core_path)
    assert isinstance(context, CodebaseContext)

    def names(items):
        if isinstance(items, dict):
            return set(items)
        return {
            item if isinstance(item, str)
            else item.get("name") if isinstance(item, dict)
            else getattr(item, "name", None)
            for item in items
        }

    assert "core_fn" in names(context.existing_functions)
    assert "LIMIT" in names(context.constants)
    assert run_with_built_path(blank_path) is None


def test_batch_cli_builder_receives_exact_inputs_and_entry_flag(tmp_path):
    from acezero.contracts.module_architect import FunctionSpec, IntegrationTest, ModuleContract

    module = ModuleSpec("cli", "the cli module")
    contract = ModuleContract(
        id="cli-1",
        name="cli",
        description="the cli module",
        shared_state="",
        functions=[FunctionSpec("cli_fn", "() -> int", "does a thing")],
        integration_tests=[IntegrationTest("cli_works", "", ["cli_fn()"], "True")],
        complexity=1,
    )

    class Architect:
        def generate_module_contract(self, **kwargs):
            return SimpleNamespace(success=True, contract=contract, error=None)

    class Builder:
        def __init__(self):
            self.calls = []

        def build_module(self, received_contract, **kwargs):
            self.calls.append((received_contract, kwargs))
            return SimpleNamespace(
                success=True,
                module_code="",
                total_cycles=0,
                error=None,
                learned_bullets=[],
            )

    src = tmp_path / "src"
    tests = tmp_path / "tests"
    src.mkdir(parents=True, exist_ok=True)
    tests.mkdir(parents=True, exist_ok=True)
    request_args = (module, src / "cli.py", tests / "test_cli.py")

    builder = Builder()
    build_batch_module(
        ModuleBuildRequest(*request_args),
        architect=Architect(),
        builder=builder,
    )
    assert len(builder.calls) == 1
    assert builder.calls[0][0] is contract
    assert builder.calls[0][1] == {
        "dep_modules": {},
        "known_project_modules": set(),
        "entry": False,
    }

    entry_builder = Builder()
    build_batch_module(
        ModuleBuildRequest(*request_args, entry=True),
        architect=Architect(),
        builder=entry_builder,
    )
    assert len(entry_builder.calls) == 1
    assert entry_builder.calls[0][0] is contract
    assert entry_builder.calls[0][1] == {
        "dep_modules": {},
        "known_project_modules": set(),
        "entry": True,
    }


def test_batch_db_success_writes_exact_code_rendered_tests_and_outcome(tmp_path):
    from acezero.cli.project_results import ModuleOutcome, ModuleStatus
    from acezero.contracts.module_architect import (
        FunctionSpec,
        IntegrationTest,
        ModuleContract,
    )
    from acezero.contracts.module_tdd_builder import render_integration_tests

    module = ModuleSpec("db", "the db module")
    contract = ModuleContract(
        id="db-1",
        name="db",
        description="the db module",
        shared_state="",
        functions=[FunctionSpec("db_fn", "() -> int", "does a thing")],
        integration_tests=[IntegrationTest("db_works", "", ["db_fn()"], "True")],
        complexity=1,
    )
    module_code = "def db_fn():\n    return 1\n"

    class Architect:
        def generate_module_contract(self, **kwargs):
            return SimpleNamespace(success=True, contract=contract, error=None)

    class Builder:
        def build_module(self, received_contract, **kwargs):
            return SimpleNamespace(
                success=True,
                module_code=module_code,
                total_cycles=2,
                error=None,
                learned_bullets=["b1", "b2"],
            )

    impl_path = tmp_path / "src/db.py"
    test_path = tmp_path / "tests/test_db.py"
    impl_path.parent.mkdir(parents=True, exist_ok=True)
    test_path.parent.mkdir(parents=True, exist_ok=True)

    outcome = build_batch_module(
        ModuleBuildRequest(module, impl_path, test_path),
        architect=Architect(),
        builder=Builder(),
    )

    assert impl_path.read_text() == module_code
    assert test_path.read_text() == render_integration_tests(contract, "db", dep_modules={})
    assert outcome == ModuleOutcome(
        "db",
        ModuleStatus.BUILT,
        contract_id="db-1",
        cycles=2,
        learned=2,
        strategy="batch",
    )


def test_batch_failed_build_without_learned_bullets_writes_partial_or_empty_code(tmp_path):
    from acezero.cli.project_results import ModuleOutcome, ModuleStatus
    from acezero.contracts.module_architect import (
        FunctionSpec,
        IntegrationTest,
        ModuleContract,
    )
    from acezero.contracts.module_tdd_builder import render_integration_tests

    module = ModuleSpec("db", "the db module")
    contract = ModuleContract(
        id="db-1",
        name="db",
        description="the db module",
        shared_state="",
        functions=[FunctionSpec("db_fn", "() -> int", "does a thing")],
        integration_tests=[IntegrationTest("db_works", "", ["db_fn()"], "True")],
        complexity=1,
    )

    class Architect:
        def generate_module_contract(self, **kwargs):
            return SimpleNamespace(success=True, contract=contract, error=None)

    class Builder:
        module_code = "partial"

        def build_module(self, received_contract, **kwargs):
            return SimpleNamespace(
                success=False,
                module_code=self.module_code,
                total_cycles=1,
                error="green failed",
            )

    impl_path = tmp_path / "src/db.py"
    test_path = tmp_path / "tests/test_db.py"
    impl_path.parent.mkdir(parents=True, exist_ok=True)
    test_path.parent.mkdir(parents=True, exist_ok=True)
    builder = Builder()
    request = ModuleBuildRequest(module, impl_path, test_path)

    outcome = build_batch_module(request, architect=Architect(), builder=builder)

    assert impl_path.read_text() == "partial"
    assert test_path.read_text() == render_integration_tests(
        contract, "db", dep_modules={}
    )
    assert outcome == ModuleOutcome(
        "db",
        ModuleStatus.FAILED,
        contract_id="db-1",
        cycles=1,
        error="green failed",
        learned=0,
    )

    builder.module_code = None
    build_batch_module(request, architect=Architect(), builder=builder)

    assert impl_path.read_text() == ""


def test_batch_api_receives_transitive_dependency_sources_and_renders_with_them(tmp_path):
    from acezero.contracts.module_architect import (
        FunctionSpec,
        IntegrationTest,
        ModuleContract,
    )
    from acezero.contracts.module_tdd_builder import render_integration_tests

    src = tmp_path / "src"
    tests = tmp_path / "tests"
    src.mkdir(parents=True, exist_ok=True)
    tests.mkdir(parents=True, exist_ok=True)

    storage = ModuleSpec("storage", "the storage module")
    service = ModuleSpec("service", "the service module", depends_on=("storage",))
    other = ModuleSpec("other", "the other module")
    api = ModuleSpec("api", "the api module", depends_on=("service",))

    storage_path = src / "storage.py"
    service_path = src / "service.py"
    other_path = src / "other.py"
    storage_path.write_text("S = 1\n")
    service_path.write_text("V = 2\n")
    other_path.write_text("O = 3\n")

    contract = ModuleContract(
        id="api-1",
        name="api",
        description="the api module",
        shared_state="",
        functions=[FunctionSpec("api_fn", "() -> int", "does a thing")],
        integration_tests=[IntegrationTest("api_works", "", ["api_fn()"], "True")],
        complexity=1,
    )

    class Architect:
        def generate_module_contract(self, **kwargs):
            return SimpleNamespace(success=True, contract=contract, error=None)

    class Builder:
        def __init__(self):
            self.calls = []

        def build_module(self, received_contract, **kwargs):
            self.calls.append((received_contract, kwargs))
            return SimpleNamespace(
                success=True,
                module_code="",
                total_cycles=0,
                error=None,
                learned_bullets=[],
            )

    dep_modules = {"storage": "S = 1\n", "service": "V = 2\n"}
    test_path = tests / "test_api.py"
    builder = Builder()
    build_batch_module(
        ModuleBuildRequest(
            api,
            src / "api.py",
            test_path,
            built_paths=(storage_path, service_path, other_path),
            by_name={
                "storage": storage,
                "service": service,
                "other": other,
                "api": api,
            },
        ),
        architect=Architect(),
        builder=builder,
    )

    assert len(builder.calls) == 1
    assert builder.calls[0][0] is contract
    assert builder.calls[0][1] == {
        "dep_modules": dep_modules,
        "known_project_modules": {"storage", "service", "other"},
        "entry": False,
    }
    assert test_path.read_text() == render_integration_tests(
        contract, "api", dep_modules=dep_modules
    )
