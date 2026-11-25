# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_pod_pulses_refactor_without_green_in_the_same_cycle(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.python_language_pod import PythonLanguagePod

    implementation_file = tmp_path / "implementation.py"
    implementation_file.write_text("def a():\n    return 1\n")
    test_file = tmp_path / "test_implementation.py"
    test_file.write_text("def test_placeholder():\n    assert True\n")

    spec = PodSpec(
        feature_requirement="Refactor a",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=5,
    )

    worker = MagicMock()
    worker.generate_refactor.return_value = (
        "def a():\n    one = 1\n    return one\n"
    )

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="1 passed")

    pod = PythonLanguagePod(worker, tmp_path, orchestrator)

    pod.run_refactor(spec)

    assert orchestrator.pulse.call_count == 1


def test_out_of_scope_changes_allows_any_added_unit_and_import_changes():
    from acezero.utils.refactor_scope import out_of_scope_changes

    # Spec: added units and <imports> are always allowed, whoever uses them.
    assert out_of_scope_changes(
        "def b():\n    return 2\n",
        "def b():\n    return 3\n",
        "import json\n\n"
        "def _unused():\n"
        "    return 4\n\n"
        "def b():\n"
        "    return 3\n",
    ) == []


def test_out_of_scope_changes_allows_extracting_a_new_helper_and_import():
    from acezero.utils.refactor_scope import out_of_scope_changes

    assert out_of_scope_changes(
        "def b():\n    return 2\n",
        "def b():\n    return sum([1, 1])\n",
        "import math\n\ndef _two():\n    return math.prod([1, 2])\n\ndef b():\n    return _two()\n",
    ) == []


def test_out_of_scope_changes_allows_reverting_only_the_green_changed_function():
    from acezero.utils.refactor_scope import out_of_scope_changes

    assert out_of_scope_changes(
        "def a():\n    return 1\n\ndef b():\n    return 2\n",
        "def a():\n    return 1\n\ndef b():\n    x = 2\n    return x\n",
        "def a():\n    return 1\n\ndef b():\n    return 2\n",
    ) == []


def test_changed_units_reports_import_module_and_class_changes():
    from acezero.utils.refactor_scope import changed_units

    before = (
        "import json\n"
        "\n"
        "LIMIT = 1\n"
        "\n"
        "class C:\n"
        "    X = 1\n"
        "\n"
        "    def m(self):\n"
        "        pass\n"
    )
    after = (
        "import json\n"
        "import re\n"
        "\n"
        "LIMIT = 2\n"
        "\n"
        "class C:\n"
        "    X = 2\n"
        "\n"
        "    def m(self):\n"
        "        pass\n"
    )

    assert changed_units(before, after) == {"<imports>", "<module>", "C"}


def test_changed_units_reports_changed_top_level_function_and_class_method():
    from acezero.utils.refactor_scope import changed_units

    before = (
        "def a():\n"
        "    return 1\n"
        "\n"
        "def b():\n"
        "    return 2\n"
        "\n"
        "class C:\n"
        "    def m(self):\n"
        "        return 3\n"
    )
    after = (
        "def a():\n"
        "    return 1\n"
        "\n"
        "def b():\n"
        "    return 20\n"
        "\n"
        "class C:\n"
        "    def m(self):\n"
        "        return 30\n"
    )

    assert changed_units(before, after) == {"b", "C.m"}


def test_pod_skips_refactor_that_changes_a_function_green_did_not_touch(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.python_language_pod import PythonLanguagePod

    initial_code = "def a():\n    return 1\n\ndef b():\n    return 2\n"
    green_code = "def a():\n    return 1\n\ndef b():\n    return 3\n"
    refactored_code = "def a():\n    value = 1\n    return value\n\ndef b():\n    return 3\n"

    implementation_file = tmp_path / "implementation.py"
    implementation_file.write_text(initial_code)
    test_file = tmp_path / "test_implementation.py"
    test_file.write_text("def test_placeholder():\n    assert True\n")

    spec = PodSpec(
        feature_requirement="Update b to return 3",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=3,
    )

    worker = MagicMock()
    worker.generate_implementation.return_value = green_code
    worker.generate_refactor.return_value = refactored_code

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="1 passed")

    pod = PythonLanguagePod(worker, tmp_path, orchestrator)

    green_result = pod.run_green(spec)
    refactor_result = pod.run_refactor(spec)

    assert green_result.passed is True
    assert refactor_result.passed is True
    assert "touched code outside this cycle's change: a" in refactor_result.output
    assert orchestrator.pulse.call_count == 1
    assert implementation_file.read_text() == green_code


def test_pod_keeps_in_scope_refactor_for_green_changed_function(tmp_path):
    from unittest.mock import MagicMock

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.python_language_pod import PythonLanguagePod

    initial_code = "def a():\n    return 1\n\ndef b():\n    return 2\n"
    green_code = "def a():\n    return 1\n\ndef b():\n    x = 3\n    return x\n"
    refactored_code = "def a():\n    return 1\n\ndef b():\n    return 3\n"

    implementation_file = tmp_path / "implementation.py"
    implementation_file.write_text(initial_code)
    test_file = tmp_path / "test_implementation.py"
    test_file.write_text("def test_placeholder():\n    assert True\n")

    spec = PodSpec(
        feature_requirement="Update b to return 3",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=3,
    )

    worker = MagicMock()
    worker.generate_implementation.return_value = green_code
    worker.generate_refactor.return_value = refactored_code

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="1 passed")

    pod = PythonLanguagePod(worker, tmp_path, orchestrator)

    green_result = pod.run_green(spec)
    refactor_result = pod.run_refactor(spec)

    assert green_result.passed is True
    assert refactor_result.passed is True
    assert orchestrator.pulse.call_count == 2
    assert implementation_file.read_text() == refactored_code

def test_changed_units_reports_added_and_removed_units():
    from acezero.utils.refactor_scope import changed_units

    assert changed_units("def a():\n    pass\n", "def b():\n    pass\n") == {"a", "b"}


def test_identical_sources_have_no_changed_units():
    from acezero.utils.refactor_scope import changed_units

    assert changed_units("def a():\n    pass\n", "def a():\n    pass\n") == set()


def test_comment_only_change_counts_as_a_change():
    from acezero.utils.refactor_scope import changed_units

    assert changed_units("def a():\n    return 1\n", "def a():\n    # one\n    return 1\n") == {"a"}


def test_decorators_belong_to_their_function():
    from acezero.utils.refactor_scope import changed_units

    assert changed_units(
        "import functools\n\n@functools.cache\ndef a():\n    return 1\n",
        "import functools\n\n@functools.lru_cache\ndef a():\n    return 1\n",
    ) == {"a"}


def test_refactor_touching_an_unrelated_function_is_out_of_scope():
    from acezero.utils.refactor_scope import out_of_scope_changes

    assert out_of_scope_changes(
        "def a():\n    return 1\n\ndef b():\n    return 2\n",
        "def a():\n    return 1\n\ndef b():\n    return 3\n",
        "def a():\n    value = 1\n    return value\n\ndef b():\n    return 3\n",
    ) == ["a"]


def test_removing_a_function_green_did_not_touch_is_out_of_scope():
    from acezero.utils.refactor_scope import out_of_scope_changes

    assert out_of_scope_changes(
        "def a():\n    pass\n\ndef b():\n    return 2\n",
        "def a():\n    pass\n\ndef b():\n    return 3\n",
        "def b():\n    return 3\n",
    ) == ["a"]


def test_a_new_module_puts_everything_green_wrote_in_scope():
    from acezero.utils.refactor_scope import out_of_scope_changes

    assert out_of_scope_changes(
        "", "def a():\n    return 1\n", "def a():\n    one = 1\n    return one\n"
    ) == []


def test_unparseable_source_raises_syntax_error():
    import pytest

    from acezero.utils.refactor_scope import changed_units

    with pytest.raises(SyntaxError):
        changed_units("def a(:\n", "def a():\n    pass\n")
