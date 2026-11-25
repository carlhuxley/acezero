# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_r8_iterative_module_build_uses_canonical_helpers_and_exact_surface():
    import ast
    import inspect
    from pathlib import Path

    import acezero.cli.iterative_module_build as module
    from acezero.agents.gherkin_feature_bridge import GherkinFeatureBridge
    from acezero.cli.batch_module_build import ModuleBuildRequest
    from acezero.cli.project_results import ModuleOutcome, ModuleStatus
    from acezero.contracts.module_contract_features import (
        synthesize_feature_from_contract,
    )
    from acezero.contracts.module_contract_scaffold import scaffold_module
    from acezero.contracts.module_tdd_builder import (
        dep_import_lines,
        upstream_method_cheat_sheet,
    )
    from acezero.utils.ast_shape import extract_protected_shape

    assert module.GherkinFeatureBridge is GherkinFeatureBridge
    assert module.synthesize_feature_from_contract is synthesize_feature_from_contract
    assert module.scaffold_module is scaffold_module
    assert module.extract_protected_shape is extract_protected_shape
    assert module.dep_import_lines is dep_import_lines
    assert module.upstream_method_cheat_sheet is upstream_method_cheat_sheet
    assert module.ModuleBuildRequest is ModuleBuildRequest
    assert module.ModuleOutcome is ModuleOutcome
    assert module.ModuleStatus is ModuleStatus

    tree = ast.parse(Path(module.__file__).read_text())
    definition_names = {
        node.name
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.ClassDef))
    }
    assert definition_names == {
        "build_iterative_module",
        "dependency_context",
        "_try_scaffold_module",
    }

    signature = inspect.signature(module.build_iterative_module)
    parameters = list(signature.parameters.values())
    assert [parameter.name for parameter in parameters] == [
        "request",
        "make_runner",
        "diff_editing",
    ]
    assert parameters[0].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert all(
        parameter.kind is inspect.Parameter.KEYWORD_ONLY
        for parameter in parameters[1:]
    )
    assert all(
        parameter.default is inspect.Parameter.empty for parameter in parameters
    )


def test_iterative_build_removes_stale_files_before_runner_without_contract(tmp_path):
    from types import SimpleNamespace

    from acezero.cli.batch_module_build import ModuleBuildRequest
    from acezero.cli.iterative_module_build import build_iterative_module
    from acezero.cli.project_builder import ModuleSpec

    src_dir = tmp_path / "src"
    test_dir = tmp_path / "tests"
    src_dir.mkdir(parents=True, exist_ok=True)
    test_dir.mkdir(parents=True, exist_ok=True)

    impl_path = src_dir / "widget.py"
    test_path = test_dir / "test_widget.py"
    impl_path.write_text("OLD = 1\n")
    test_path.write_text("def test_old(): pass\n")

    feature_path = tmp_path / "widget.feature"
    feature_path.write_text(
        "Feature: widget\n"
        "  Scenario: works\n"
        "    Given a widget\n"
        "    When it is used\n"
        "    Then it works\n"
    )
    module = ModuleSpec("widget", "the widget module", feature_path=feature_path)
    request = ModuleBuildRequest(
        module, impl_path, test_path, (), {}, existing_code=None, entry=False
    )

    class Runner:
        def run(self, **kwargs):
            return SimpleNamespace(
                success=True, complete=True, iterations=0, cycles=[]
            )

    class Orchestrator:
        def stop(self):
            pass

    runner_calls = []

    def make_runner(src_dir, test_dir, **kwargs):
        runner_calls.append((src_dir, test_dir, kwargs))
        assert not impl_path.exists()
        return Runner(), Orchestrator()

    build_iterative_module(request, make_runner=make_runner, diff_editing=False)

    assert len(runner_calls) == 1
    assert not test_path.exists()


def test_feature_run_passes_both_widget_scenarios_and_exact_runner_arguments(tmp_path):
    from types import SimpleNamespace

    from acezero.cli.batch_module_build import ModuleBuildRequest
    from acezero.cli.iterative_module_build import build_iterative_module
    from acezero.cli.project_builder import ModuleSpec

    src_dir = tmp_path / "src"
    test_dir = tmp_path / "tests"
    src_dir.mkdir()
    test_dir.mkdir()

    feature_path = tmp_path / "widget.feature"
    feature_text = (
        "Feature: widget\n"
        "  Scenario: first behavior\n"
        "    Given a widget\n"
        "    When it is used\n"
        "    Then it works\n"
        "  Scenario: second behavior\n"
        "    Given a widget\n"
        "    When it is used twice\n"
        "    Then it still works\n"
    )
    feature_path.write_text(feature_text)

    impl_path = src_dir / "widget.py"
    test_path = test_dir / "test_widget.py"
    module = ModuleSpec("widget", "the widget module", feature_path=feature_path)
    request = ModuleBuildRequest(
        module, impl_path, test_path, (), {}, existing_code=None, entry=False
    )

    calls = []

    class Runner:
        def run(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(
                success=True, complete=True, iterations=0, cycles=[]
            )

    class Orchestrator:
        def stop(self):
            pass

    def make_runner(src_dir, test_dir, **kwargs):
        return Runner(), Orchestrator()

    build_iterative_module(request, make_runner=make_runner, diff_editing=False)

    assert len(calls) == 1
    runner_kwargs = calls[0]
    assert set(runner_kwargs) == {
        "requirement",
        "gherkin_context",
        "gherkin_scenarios",
        "test_file",
        "impl_file",
        "dependency_context",
    }
    assert runner_kwargs["test_file"] == test_path
    assert runner_kwargs["impl_file"] == impl_path
    assert runner_kwargs["gherkin_context"] == feature_text
    assert len(runner_kwargs["gherkin_scenarios"]) == 2
    assert [
        scenario.name for scenario in runner_kwargs["gherkin_scenarios"]
    ] == ["first behavior", "second behavior"]
    assert runner_kwargs["dependency_context"] is None
    assert "widget" in runner_kwargs["requirement"].lower()


def test_runner_receives_explicit_unprotected_patch_mode_for_both_diff_settings(tmp_path):
    from types import SimpleNamespace

    from acezero.cli.batch_module_build import ModuleBuildRequest
    from acezero.cli.iterative_module_build import build_iterative_module
    from acezero.cli.project_builder import ModuleSpec

    src_dir = tmp_path / "src"
    test_dir = tmp_path / "tests"
    src_dir.mkdir()
    test_dir.mkdir()

    feature_path = tmp_path / "widget.feature"
    feature_path.write_text(
        "Feature: widget\n"
        "  Scenario: works\n"
        "    Given a widget\n"
        "    When it is used\n"
        "    Then it works\n"
    )

    impl_path = src_dir / "widget.py"
    test_path = test_dir / "test_widget.py"
    module = ModuleSpec("widget", "the widget module", feature_path=feature_path)
    request = ModuleBuildRequest(
        module, impl_path, test_path, (), {}, existing_code=None, entry=False
    )

    class Runner:
        def run(self, **kwargs):
            return SimpleNamespace(success=True, complete=True, iterations=0, cycles=[])

    class Orchestrator:
        def stop(self):
            pass

    calls = []

    def make_runner(actual_src_dir, actual_test_dir, **kwargs):
        calls.append((actual_src_dir, actual_test_dir, kwargs))
        return Runner(), Orchestrator()

    for diff_editing in (False, True):
        build_iterative_module(
            request, make_runner=make_runner, diff_editing=diff_editing
        )

    assert len(calls) == 2
    assert calls[0] == (
        src_dir,
        test_dir,
        {"use_patch_mode": False, "protected_shape": None},
    )
    assert calls[1] == (
        src_dir,
        test_dir,
        {"use_patch_mode": True, "protected_shape": None},
    )


def test_schema_driven_widget_is_scaffolded_patched_and_locked_with_diff_editing_false(
    tmp_path,
):
    from types import SimpleNamespace

    from acezero.cli.batch_module_build import ModuleBuildRequest
    from acezero.cli.iterative_module_build import build_iterative_module
    from acezero.cli.project_builder import ModuleSpec
    from acezero.contracts.module_contract_schema import ContractDocument

    src_dir = tmp_path / "src"
    test_dir = tmp_path / "tests"
    src_dir.mkdir()
    test_dir.mkdir()

    feature_path = tmp_path / "widget.feature"
    feature_path.write_text(
        "Feature: widget\n"
        "  Scenario: first behavior\n"
        "    Given a widget\n"
        "    When it is used\n"
        "    Then it works\n"
        "  Scenario: second behavior\n"
        "    Given a widget\n"
        "    When it is used twice\n"
        "    Then it still works\n"
    )

    contract_yaml = (
        "module: widget\n"
        "public_api:\n"
        "  - name: Widget\n"
        "    kind: frozen_dataclass\n"
        "    fields:\n"
        "      - name: size\n"
        "        type: int\n"
    )
    module = ModuleSpec(
        "widget",
        "the widget module",
        feature_path=feature_path,
        contract_yaml=contract_yaml,
        parsed_contract=ContractDocument.from_yaml(contract_yaml),
    )
    impl_path = src_dir / "widget.py"
    test_path = test_dir / "test_widget.py"
    request = ModuleBuildRequest(
        module, impl_path, test_path, (), {}, existing_code=None, entry=False
    )

    runner_calls = []

    class Runner:
        def run(self, **kwargs):
            return SimpleNamespace(success=True, complete=True, iterations=0, cycles=[])

    class Orchestrator:
        def stop(self):
            pass

    def make_runner(actual_src_dir, actual_test_dir, **kwargs):
        runner_calls.append(
            (
                actual_src_dir,
                actual_test_dir,
                kwargs,
                impl_path.read_text(encoding="utf-8") if impl_path.exists() else None,
            )
        )
        return Runner(), Orchestrator()

    build_iterative_module(request, make_runner=make_runner, diff_editing=False)

    assert len(runner_calls) == 1
    actual_src_dir, actual_test_dir, kwargs, scaffold = runner_calls[0]
    assert actual_src_dir == src_dir
    assert actual_test_dir == test_dir
    assert scaffold is not None
    assert "class Widget:" in scaffold
    assert "@dataclass(frozen=True)" in scaffold
    assert kwargs["use_patch_mode"] is True
    assert kwargs["protected_shape"] is not None
    assert "Widget" in kwargs["protected_shape"].classes


def test_gadget_scaffold_imports_only_available_dependency_contract_exports(tmp_path):
    from types import SimpleNamespace

    from acezero.cli.batch_module_build import ModuleBuildRequest
    from acezero.cli.iterative_module_build import build_iterative_module
    from acezero.cli.project_builder import ModuleSpec
    from acezero.contracts.module_contract_schema import ContractDocument

    widget_yaml = (
        "module: widget\n"
        "public_api:\n"
        "  - name: Widget\n"
        "    kind: frozen_dataclass\n"
        "    fields:\n"
        "      - name: size\n"
        "        type: int\n"
    )
    widget = ModuleSpec(
        "widget",
        "the widget module",
        contract_yaml=widget_yaml,
        parsed_contract=ContractDocument.from_yaml(widget_yaml),
    )

    gadget_yaml = (
        "module: gadget\n"
        "depends_on: [widget]\n"
        "public_api:\n"
        "  - name: Gadget\n"
        "    kind: concrete_class\n"
        "    constructor:\n"
        "      params:\n"
        "        - name: widget\n"
        "          type: Widget\n"
    )
    gadget = ModuleSpec(
        "gadget",
        "the gadget module",
        depends_on=["widget"],
        contract_yaml=gadget_yaml,
        parsed_contract=ContractDocument.from_yaml(gadget_yaml),
    )

    src_dir = tmp_path / "src"
    test_dir = tmp_path / "tests"
    src_dir.mkdir()
    test_dir.mkdir()
    impl_path = src_dir / "gadget.py"
    test_path = test_dir / "test_gadget.py"

    class Runner:
        def run(self, **kwargs):
            return SimpleNamespace(success=True, complete=True, iterations=0, cycles=[])

    class Orchestrator:
        def stop(self):
            pass

    def make_runner(src_dir, test_dir, **kwargs):
        return Runner(), Orchestrator()

    request = ModuleBuildRequest(
        gadget,
        impl_path,
        test_path,
        (),
        {"widget": widget, "gadget": gadget},
        existing_code=None,
        entry=False,
    )
    build_iterative_module(request, make_runner=make_runner, diff_editing=False)
    assert "from widget import Widget" in impl_path.read_text(encoding="utf-8")

    request_without_widget = ModuleBuildRequest(
        gadget,
        impl_path,
        test_path,
        (),
        {"gadget": gadget},
        existing_code=None,
        entry=False,
    )
    build_iterative_module(
        request_without_widget, make_runner=make_runner, diff_editing=False
    )
    assert "from widget import" not in impl_path.read_text(encoding="utf-8")


def test_contract_synthesis_without_feature_path_passes_text_and_scenarios_to_runner(
    tmp_path,
):
    from types import SimpleNamespace

    from acezero.cli.batch_module_build import ModuleBuildRequest
    from acezero.cli.iterative_module_build import build_iterative_module
    from acezero.cli.project_builder import ModuleSpec
    from acezero.contracts.module_contract_features import (
        synthesize_feature_from_contract,
    )
    from acezero.contracts.module_contract_schema import ContractDocument

    contract_yaml = (
        "module: widget\n"
        "public_api:\n"
        "  - name: Widget\n"
        "    kind: frozen_dataclass\n"
        "    fields:\n"
        "      - name: size\n"
        "        type: int\n"
    )
    contract = ContractDocument.from_yaml(contract_yaml)
    module = ModuleSpec(
        "widget",
        "the widget module",
        contract_yaml=contract_yaml,
        parsed_contract=contract,
    )
    impl_path = tmp_path / "src" / "widget.py"
    test_path = tmp_path / "tests" / "test_widget.py"
    impl_path.parent.mkdir(parents=True, exist_ok=True)
    test_path.parent.mkdir(parents=True, exist_ok=True)
    request = ModuleBuildRequest(
        module, impl_path, test_path, (), {}, existing_code=None, entry=False
    )

    expected_spec, expected_text = synthesize_feature_from_contract(contract)
    runner_calls = []

    class Runner:
        def run(self, **kwargs):
            runner_calls.append(kwargs)
            return SimpleNamespace(success=True, complete=True, iterations=0, cycles=[])

    class Orchestrator:
        def stop(self):
            pass

    def make_runner(src_dir, test_dir, **kwargs):
        return Runner(), Orchestrator()

    build_iterative_module(request, make_runner=make_runner, diff_editing=False)

    assert len(runner_calls) == 1
    assert runner_calls[0]["gherkin_context"] == expected_text
    assert runner_calls[0]["gherkin_scenarios"] == expected_spec.scenarios


def test_built_sibling_dependency_context_reaches_runner_and_ignores_missing_files(tmp_path):
    from types import SimpleNamespace

    from acezero.cli.batch_module_build import ModuleBuildRequest
    from acezero.cli.iterative_module_build import (
        build_iterative_module,
        dependency_context,
    )
    from acezero.cli.project_builder import ModuleSpec

    src = tmp_path / "src"
    tests = tmp_path / "tests"
    src.mkdir()
    tests.mkdir()
    (src / "core.py").write_text("def core_fn():\n    return 1\n")

    feature_path = tmp_path / "web.feature"
    feature_path.write_text(
        "Feature: web\n"
        "  Scenario: works\n"
        "    Given web\n"
        "    When it runs\n"
        "    Then it works\n"
    )
    module = ModuleSpec(
        "web", "the web module", depends_on=["core"], feature_path=feature_path
    )
    request = ModuleBuildRequest(
        module,
        src / "web.py",
        tests / "test_web.py",
        (),
        {},
        existing_code=None,
        entry=False,
    )
    runner_calls = []

    class Runner:
        def run(self, **kwargs):
            runner_calls.append(kwargs)
            return SimpleNamespace(success=True, complete=True, iterations=0, cycles=[])

    class Orchestrator:
        def stop(self):
            pass

    def make_runner(src_dir, test_dir, **kwargs):
        return Runner(), Orchestrator()

    build_iterative_module(request, make_runner=make_runner, diff_editing=False)

    assert len(runner_calls) == 1
    context = runner_calls[0]["dependency_context"]
    assert context.startswith("Already-built sibling modules")
    assert "from core import core_fn" in context
    assert dependency_context(ModuleSpec("solo", "the solo module"), src) is None

    missing_dependency = ModuleSpec(
        "waiting", "the waiting module", depends_on=["not_built"]
    )
    assert dependency_context(missing_dependency, src) is None


def test_iterative_outcomes_report_learned_bullets_and_unknown_failure(tmp_path):
    from types import SimpleNamespace

    from acezero.cli.batch_module_build import ModuleBuildRequest
    from acezero.cli.iterative_module_build import build_iterative_module
    from acezero.cli.project_builder import ModuleSpec
    from acezero.cli.project_results import ModuleOutcome, ModuleStatus

    src_dir = tmp_path / "src"
    test_dir = tmp_path / "tests"
    src_dir.mkdir()
    test_dir.mkdir()
    feature_path = tmp_path / "widget.feature"
    feature_path.write_text(
        "Feature: widget\n"
        "  Scenario: first behavior\n"
        "    Given a widget\n"
        "    When it is used\n"
        "    Then it works\n"
        "  Scenario: second behavior\n"
        "    Given a widget\n"
        "    When it is used twice\n"
        "    Then it still works\n"
    )
    module = ModuleSpec("widget", "the widget module", feature_path=feature_path)
    request = ModuleBuildRequest(
        module,
        src_dir / "widget.py",
        test_dir / "test_widget.py",
        (),
        {},
        existing_code=None,
        entry=False,
    )

    def build_outcome(result):
        class Runner:
            def run(self, **kwargs):
                return result

        class Orchestrator:
            def stop(self):
                pass

        return build_iterative_module(
            request,
            make_runner=lambda src, tests, **kwargs: (Runner(), Orchestrator()),
            diff_editing=False,
        )

    successful_result = SimpleNamespace(
        success=True,
        complete=True,
        iterations=2,
        cycles=[
            SimpleNamespace(success=True, error=None, learned_bullets=["a"]),
            SimpleNamespace(success=True, error=None, learned_bullets=["b", "c"]),
        ],
    )
    assert build_outcome(successful_result) == ModuleOutcome(
        "widget", ModuleStatus.BUILT, cycles=2, learned=3, strategy="iterative"
    )

    failed_result = SimpleNamespace(
        success=False,
        complete=False,
        iterations=3,
        cycles=[
            SimpleNamespace(success=False, error="boom", learned_bullets=None)
        ],
    )
    assert build_outcome(failed_result) == ModuleOutcome(
        "widget",
        ModuleStatus.FAILED,
        cycles=3,
        learned=0,
        strategy="iterative",
        error=(
            "iterative TDD did not complete all scenarios "
            "(1/2 cycles ran, complete=False); first failure: boom"
        ),
    )

    unsuccessful_without_failure = SimpleNamespace(
        success=False,
        complete=False,
        iterations=3,
        cycles=[
            SimpleNamespace(success=True, error=None, learned_bullets=None)
        ],
    )
    outcome = build_outcome(unsuccessful_without_failure)
    assert outcome.error.endswith("first failure: unknown")


def test_iterative_build_stops_orchestrator_on_raise_and_once_on_normal_run(tmp_path):
    from types import SimpleNamespace

    import pytest

    from acezero.cli.batch_module_build import ModuleBuildRequest
    from acezero.cli.iterative_module_build import build_iterative_module
    from acezero.cli.project_builder import ModuleSpec

    src_dir = tmp_path / "src"
    test_dir = tmp_path / "tests"
    src_dir.mkdir()
    test_dir.mkdir()
    feature_path = tmp_path / "widget.feature"
    feature_path.write_text(
        "Feature: widget\n"
        "  Scenario: works\n"
        "    Given a widget\n"
        "    When it is used\n"
        "    Then it works\n"
    )
    module = ModuleSpec("widget", "the widget module", feature_path=feature_path)
    request = ModuleBuildRequest(
        module,
        src_dir / "widget.py",
        test_dir / "test_widget.py",
        (),
        {},
        existing_code=None,
        entry=False,
    )

    class Orchestrator:
        def __init__(self):
            self.stop_calls = 0

        def stop(self):
            self.stop_calls += 1

    class RaisingRunner:
        def run(self, **kwargs):
            raise RuntimeError("sandbox died")

    raising_orchestrator = Orchestrator()
    with pytest.raises(RuntimeError, match="^sandbox died$"):
        build_iterative_module(
            request,
            make_runner=lambda src, tests, **kwargs: (
                RaisingRunner(),
                raising_orchestrator,
            ),
            diff_editing=False,
        )
    assert raising_orchestrator.stop_calls == 1

    class NormalRunner:
        def run(self, **kwargs):
            return SimpleNamespace(success=True, complete=True, iterations=0, cycles=[])

    normal_orchestrator = Orchestrator()
    build_iterative_module(
        request,
        make_runner=lambda src, tests, **kwargs: (
            NormalRunner(),
            normal_orchestrator,
        ),
        diff_editing=False,
    )
    assert normal_orchestrator.stop_calls == 1


def test_dependency_context_renders_class_methods_with_exact_guidance_text(tmp_path):
    from acezero.cli.iterative_module_build import dependency_context
    from acezero.cli.project_builder import ModuleSpec

    src = tmp_path / "src"
    src.mkdir()
    (src / "core.py").write_text(
        "class Core:\n"
        "    def ping(self) -> int:\n"
        "        return 1\n"
    )

    assert dependency_context(
        ModuleSpec("web", "the web module", depends_on=["core"]), src
    ) == (
        "Already-built sibling modules — import what you need, do NOT "
        "reimplement their functions:\n"
        "```python\n"
        "from core import Core\n"
        "```\n"
        "\n"
        "These imported classes' own methods — call them as instance methods, "
        "never import a method name as if it were a free function:\n"
        "```python\n"
        "Core.ping() -> int\n"
        "```"
    )


def test_iterative_outcome_uses_success_and_preserves_none_as_first_failure(tmp_path):
    from types import SimpleNamespace

    from acezero.cli.batch_module_build import ModuleBuildRequest
    from acezero.cli.iterative_module_build import build_iterative_module
    from acezero.cli.project_builder import ModuleSpec
    from acezero.cli.project_results import ModuleOutcome, ModuleStatus

    src_dir = tmp_path / "src"
    test_dir = tmp_path / "tests"
    src_dir.mkdir()
    test_dir.mkdir()
    feature_path = tmp_path / "widget.feature"
    feature_path.write_text(
        "Feature: widget\n"
        "  Scenario: first behavior\n"
        "    Given a widget\n"
        "    When it is used\n"
        "    Then it works\n"
        "  Scenario: second behavior\n"
        "    Given a widget\n"
        "    When it is used twice\n"
        "    Then it still works\n"
    )
    request = ModuleBuildRequest(
        ModuleSpec("widget", "the widget module", feature_path=feature_path),
        src_dir / "widget.py",
        test_dir / "test_widget.py",
        (),
        {},
        existing_code=None,
        entry=False,
    )

    def build_outcome(result):
        class Runner:
            def run(self, **kwargs):
                return result

        class Orchestrator:
            def stop(self):
                pass

        return build_iterative_module(
            request,
            make_runner=lambda src, tests, **kwargs: (Runner(), Orchestrator()),
            diff_editing=False,
        )

    successful_result = SimpleNamespace(
        success=True,
        complete=False,
        iterations=2,
        cycles=[SimpleNamespace(success=True, error=None, learned_bullets=None)],
    )
    assert build_outcome(successful_result) == ModuleOutcome(
        "widget", ModuleStatus.BUILT, cycles=2, learned=0, strategy="iterative"
    )

    failing_result = SimpleNamespace(
        success=False,
        complete=False,
        iterations=4,
        cycles=[
            SimpleNamespace(success=False, error=None, learned_bullets=None),
            SimpleNamespace(success=False, error="boom", learned_bullets=None),
        ],
    )
    assert build_outcome(failing_result).error.endswith("first failure: None")
