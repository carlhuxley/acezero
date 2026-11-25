# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from acezero.agents.red_failure_classifier import RedVerdict, classify_red_failure


def test_red_verdict_accepts_unexpected_kwarg_on_target_class_as_valid_red():
    target_source = (
        "class Gate:\n"
        "    def __init__(self, curator):\n"
        "        self.curator = curator\n"
    )
    output = (
        "___________________________ test_new_param ___________________________\n"
        "E   TypeError: Gate.__init__() got an unexpected keyword argument 'judge'\n"
    )

    verdict = classify_red_failure(output, "test_new_param", target_source)

    assert isinstance(verdict, RedVerdict)
    assert verdict.valid is True
    assert verdict.reason == ""


def test_red_verdict_accepts_missing_method_on_target_as_valid_red():
    target_source = (
        "class Gate:\n"
        "    def __init__(self, curator):\n"
        "        self.curator = curator\n"
    )
    output = (
        "___________________________ test_drain ___________________________\n"
        "E   AttributeError: 'Gate' object has no attribute 'drain_rejections'\n"
    )

    verdict = classify_red_failure(output, "test_drain", target_source)

    assert verdict.valid is True


def test_red_verdict_accepts_import_error_for_drain_with_empty_target_as_valid_red():
    output = (
        "E   ImportError: cannot import name 'drain_rejections' from 'acezero.core.curator.gate'\n"
    )

    verdict = classify_red_failure(output, "test_drain", "")

    assert verdict.valid is True


def test_red_verdict_rejects_missing_pytest_fixture_as_setup_defect():
    target_source = (
        "class Gate:\n"
        "    def __init__(self, curator):\n"
        "        self.curator = curator\n"
    )
    output = (
        "_________________ ERROR at setup of test_with_fixture _________________\n"
        "file /workspace/test_m.py, line 5\n"
        "  def test_with_fixture(gate_factory):\n"
        "E       fixture 'gate_factory' not found\n"
    )

    verdict = classify_red_failure(output, "test_with_fixture", target_source)

    assert verdict.valid is False
    assert "gate_factory" in verdict.reason


def test_red_verdict_only_inspects_new_tests_own_section_ignoring_old_validation_error():
    target_source = (
        "class Gate:\n"
        "    def __init__(self, curator):\n"
        "        self.curator = curator\n"
    )
    output = (
        "___________________________ test_old ___________________________\n"
        "E   pydantic_core._pydantic_core.ValidationError: 1 validation error for DeltaBullet\n"
        "___________________________ test_new ___________________________\n"
        "E   AssertionError: assert 1 == 2\n"
    )

    verdict = classify_red_failure(output, "test_new", target_source)

    assert verdict.valid is True


def test_red_verdict_rejects_pydantic_validation_error_on_collaborator_model_in_drain_section():
    target_source = (
        "class Gate:\n"
        "    def __init__(self, curator):\n"
        "        self.curator = curator\n"
    )
    output = (
        "___________________________ test_drain ___________________________\n"
        "E   pydantic_core._pydantic_core.ValidationError: 1 validation error for DeltaBullet\n"
        "E   section\n"
        "E     Field required [type=missing, input_value={'content': 'rule A'}, input_type=dict]\n"
    )

    verdict = classify_red_failure(output, "test_drain", target_source)

    assert verdict.valid is False
    assert "DeltaBullet" in verdict.reason
    assert "validation error" in verdict.reason


def test_red_verdict_rejects_missing_required_arg_on_collaborator_phase_result_in_cycle_section():
    target_source = (
        "class Gate:\n"
        "    def __init__(self, curator):\n"
        "        self.curator = curator\n"
    )
    output = (
        "___________________________ test_cycle ___________________________\n"
        "test_m.py:20: in test_cycle\n"
        "    result = PhaseResult(output=\"x\")\n"
        "E   TypeError: PhaseResult.__init__() missing 1 required positional argument: 'passed'\n"
    )

    verdict = classify_red_failure(output, "test_cycle", target_source)

    assert verdict.valid is False
    assert "PhaseResult" in verdict.reason


def test_red_verdict_rejects_unexpected_keyword_on_collaborator_podspec_in_cycle_section():
    target_source = (
        "class Gate:\n"
        "    def __init__(self, curator):\n"
        "        self.curator = curator\n"
    )
    output = (
        "___________________________ test_cycle ___________________________\n"
        "E   TypeError: PodSpec.__init__() got an unexpected keyword argument 'cycle'\n"
    )

    verdict = classify_red_failure(output, "test_cycle", target_source)

    assert verdict.valid is False
    assert "PodSpec" in verdict.reason
    assert "test_cycle" in verdict.reason


def test_red_verdict_accepts_assertion_failure_with_empty_tuple_as_valid_red_for_drain():
    target_source = (
        "class Gate:\n"
        "    def __init__(self, curator):\n"
        "        self.curator = curator\n"
    )
    output = (
        "___________________________ test_drain ___________________________\n"
        "E   AssertionError: assert () == ('breaks rule A',)\n"
    )

    verdict = classify_red_failure(output, "test_drain", target_source)

    assert verdict.valid is True
    assert verdict.reason == ""


def test_red_verdict_treats_unparseable_target_source_as_defining_no_classes():
    target_source = "def broken(:\n"
    output = (
        "___________________________ test_x ___________________________\n"
        "E   TypeError: Foo.__init__() missing 1 required positional argument: 'a'\n"
    )

    verdict = classify_red_failure(output, "test_x", target_source)

    assert verdict.valid is False
    assert "Foo" in verdict.reason


# Note: this scenario overlaps with test_red_verdict_accepts_import_error_for_drain_with_empty_target_as_valid_red
# (same input and valid=True assertion). It additionally pins reason == "" per the spec.
def test_red_verdict_import_error_drain_empty_target_has_empty_reason_when_valid():
    output = (
        "E   ImportError: cannot import name 'drain_rejections' from 'acezero.core.curator.gate'\n"
    )

    verdict = classify_red_failure(output, "test_drain", "")

    assert verdict.valid is True
    assert verdict.reason == ""


def test_red_verdict_accepts_empty_output_as_valid_nothing_to_classify():
    target_source = (
        "class Gate:\n"
        "    def __init__(self, curator):\n"
        "        self.curator = curator\n"
    )

    verdict = classify_red_failure("", "test_x", target_source)

    assert verdict.valid is True


# Note: this scenario overlaps with test_red_verdict_accepts_empty_output_as_valid_nothing_to_classify
# (same input and valid=True assertion). It additionally pins that the verdict is a RedVerdict
# with reason == "" when valid, per the spec ("" when valid).
def test_red_verdict_empty_output_returns_redverdict_with_empty_reason():
    target_source = (
        "class Gate:\n"
        "    def __init__(self, curator):\n"
        "        self.curator = curator\n"
    )

    verdict = classify_red_failure("", "test_x", target_source)

    assert isinstance(verdict, RedVerdict)
    assert verdict.valid is True
    assert verdict.reason == ""


# Note: this scenario overlaps with test_red_verdict_only_inspects_new_tests_own_section_ignoring_old_validation_error
# (same input, same test_new target, same valid=True assertion). It is appended as requested.
def test_red_verdict_new_section_with_assertion_is_valid_when_old_section_has_pydantic_error():
    target_source = (
        "class Gate:\n"
        "    def __init__(self, curator):\n"
        "        self.curator = curator\n"
    )
    output = (
        "___________________________ test_old ___________________________\n"
        "E   pydantic_core._pydantic_core.ValidationError: 1 validation error for DeltaBullet\n"
        "___________________________ test_new ___________________________\n"
        "E   AssertionError: assert 1 == 2\n"
    )

    verdict = classify_red_failure(output, "test_new", target_source)

    assert verdict.valid is True


def test_red_verdict_rejects_phase_result_missing_arg_in_new_section_after_passing_old_section():
    target_source = (
        "class Gate:\n"
        "    def __init__(self, curator):\n"
        "        self.curator = curator\n"
    )
    output = (
        "___________________________ test_old ___________________________\n"
        "E   AssertionError: assert 1 == 2\n"
        "___________________________ test_new ___________________________\n"
        "E   TypeError: PhaseResult.__init__() missing 1 required positional argument: 'passed'\n"
    )

    verdict = classify_red_failure(output, "test_new", target_source)

    assert verdict.valid is False
    assert "PhaseResult" in verdict.reason


# Note: the input below is identical to test_red_verdict_treats_unparseable_target_source_as_defining_no_classes.
# This version differs only in its assertion: it also pins that the reason names the test ("test_x"),
# which the existing test does not check.
def test_red_verdict_unparseable_target_reason_names_both_model_and_test():
    target_source = "def broken(:\n"
    output = (
        "___________________________ test_x ___________________________\n"
        "E   TypeError: Foo.__init__() missing 1 required positional argument: 'a'\n"
    )

    verdict = classify_red_failure(output, "test_x", target_source)

    assert verdict.valid is False
    assert "Foo" in verdict.reason and "test_x" in verdict.reason


def test_red_verdict_accepts_collection_error_for_missing_target_module_as_valid_red():
    output = (
        "==================================== ERRORS ====================================\n"
        "______________________ ERROR collecting tests/test_m.py _______________________\n"
        "ImportError while importing test module '/workspace/tests/test_m.py'.\n"
        "tests/test_m.py:1: in <module>\n"
        "    from acezero.agents.red_gate import *\n"
        "E   ModuleNotFoundError: No module named 'acezero.agents.red_gate'\n"
    )

    verdict = classify_red_failure(output, "test_new", "")

    assert isinstance(verdict, RedVerdict)
    assert verdict.valid is True
    assert verdict.reason == ""


def test_red_verdict_accepts_sectionless_assertion_output_as_valid_red():
    target_source = (
        "class Gate:\n"
        "    def __init__(self, curator):\n"
        "        self.curator = curator\n"
    )
    output = "E   AssertionError: assert 1 == 2\n"

    verdict = classify_red_failure(output, "test_x", target_source)

    assert verdict.valid is True


def test_red_verdict_rejects_sectionless_pydantic_error_on_absent_model_as_invalid_red():
    target_source = (
        "class Gate:\n"
        "    def __init__(self, curator):\n"
        "        self.curator = curator\n"
    )
    output = (
        "E   pydantic_core._pydantic_core.ValidationError: 1 validation error for DeltaBullet\n"
    )

    verdict = classify_red_failure(output, "test_x", target_source)

    assert verdict.valid is False
    assert verdict.reason
    assert "DeltaBullet" in verdict.reason


def test_red_verdict_accepts_sectionless_runtime_error_as_valid_red_by_default():
    target_source = (
        "class Gate:\n"
        "    def __init__(self, curator):\n"
        "        self.curator = curator\n"
    )
    output = "E   RuntimeError: not implemented yet\n"

    verdict = classify_red_failure(output, "test_x", target_source)

    assert isinstance(verdict, RedVerdict)
    assert verdict.valid is True
    assert verdict.reason == ""

def test_red_verdict_accepts_flat_layout_missing_target_module_collection_error():
    from acezero.agents.red_failure_classifier import classify_red_failure

    output = (
        "______________________ ERROR collecting test_add.py _______________________\n"
        "ImportError while importing test module '/workspace/test_add.py'.\n"
        "test_add.py:1: in <module>\n"
        "    from add import add\n"
        "E   ModuleNotFoundError: No module named 'add'\n"
    )
    verdict = classify_red_failure(output, "test_add", "")
    assert verdict.valid is True
    assert verdict.reason == ""


def test_red_verdict_accepts_test_that_only_expects_validation_error_text_as_valid_red():
    """Live false positive: a WorkerAgent test asserting the RED prompt
    shows a prior rejection carried "validation error for DeltaBullet" as
    data -- in its own source and its assertion message -- and was rejected
    as if it had constructed DeltaBullet itself."""
    from acezero.agents.red_failure_classifier import classify_red_failure

    output = (
        "_________________ test_red_prompt_shows_rejection_reason _________________\n"
        "    def test_red_prompt_shows_rejection_reason():\n"
        "        spec = make_spec(error_output=\"RED_INVALID: 1 validation error for DeltaBullet\")\n"
        "        prompt = WorkerAgent(MagicMock())._test_prompt(spec, \"\")\n"
        ">       assert \"validation error for DeltaBullet\" in prompt\n"
        "E       AssertionError: assert 'validation error for DeltaBullet' in 'Write a test...'\n"
    )

    verdict = classify_red_failure(output, "test_red_prompt_shows_rejection_reason", "")

    assert verdict.valid is True
    assert verdict.reason == ""


def test_red_verdict_rejects_bare_traceback_validation_error_without_pytest_prefix():
    from acezero.agents.red_failure_classifier import classify_red_failure

    output = (
        "Traceback (most recent call last):\n"
        "  File \"test_x.py\", line 4, in test_x\n"
        "pydantic_core._pydantic_core.ValidationError: 1 validation error for PhaseResult\n"
    )

    verdict = classify_red_failure(output, "test_x", "")

    assert verdict.valid is False
    assert "PhaseResult" in verdict.reason


def test_red_verdict_accepts_module_outcome_error_raised_in_target_frame():
    output = (
        "___________________________ test_widget_build ___________________________\n"
        "tests/test_widget.py:14: in test_widget_build\n"
        "    outcome = build_iterative_module(request, make_runner=runner, diff_editing=False)\n"
        "acezero/cli/iterative_module_build.py:27: in build_iterative_module\n"
        "    return ModuleOutcome()\n"
        "E   TypeError: ModuleOutcome.__init__() missing 2 required positional arguments: 'name' and 'status'\n"
    )

    verdict = classify_red_failure(
        output,
        "test_widget_build",
        "from acezero.cli.project_results import ModuleOutcome\n",
        test_file="test_widget.py",
        target_file="iterative_module_build.py",
        test_source="",
    )

    assert verdict.valid is True
    assert verdict.reason == ""


def test_red_verdict_rejects_module_outcome_constructor_error_in_test_frame():
    output = (
        "___________________________ test_widget_build ___________________________\n"
        "tests/test_widget.py:9: in test_widget_build\n"
        "    outcome = ModuleOutcome()\n"
        "E   TypeError: ModuleOutcome.__init__() missing 2 required positional arguments: 'name' and 'status'\n"
    )

    verdict = classify_red_failure(
        output,
        "test_widget_build",
        "from acezero.cli.project_results import ModuleOutcome\n",
        test_file="test_widget.py",
        target_file="iterative_module_build.py",
        test_source="",
    )

    assert verdict.valid is False
    assert "ModuleOutcome" in verdict.reason


def test_red_verdict_rejects_constructor_error_in_collaborator_module_frame():
    output = (
        "___________________________ test_widget_build ___________________________\n"
        "tests/test_widget.py:9: in test_widget_build\n"
        "    outcome = make_outcome()\n"
        "acezero/cli/project_results.py:40: in make_outcome\n"
        "    return ModuleOutcome()\n"
        "E   TypeError: ModuleOutcome.__init__() missing 2 required positional arguments: 'name' and 'status'\n"
    )

    verdict = classify_red_failure(
        output,
        "test_widget_build",
        "from acezero.cli.project_results import ModuleOutcome\n",
        test_file="test_widget.py",
        target_file="iterative_module_build.py",
        test_source="",
    )

    assert verdict.valid is False
