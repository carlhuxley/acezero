# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from unittest.mock import MagicMock

import pytest

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod
from acezero.utils.refactor_size import code_size, refactor_growth


def test_code_size_ignores_docstrings_comments_and_line_breaks_across_exact_sources():
    assert code_size("def f(x):\n    return x + 1\n") == 10
    assert code_size(
        "def f(x):\n    \"\"\"Add one.\"\"\"\n    # one more\n\n    return x + 1\n"
    ) == 10
    assert code_size("\"\"\"Adds.\"\"\"\n\ndef f(x):\n    return x + 1\n") == 10
    assert code_size("def f(x):\n    return (\n        x\n        + 1\n    )\n") == 10


def test_code_size_counts_renamed_parameter_source_as_ten_nodes():
    assert code_size("def f(value):\n    return value + 1\n") == 10


def test_code_size_counts_string_expression_after_first_statement():
    assert code_size("def f(x):\n    x = 1\n    'note'\n    return x\n") == 13


def test_code_size_propagates_syntax_error_for_malformed_function():
    with pytest.raises(SyntaxError):
        code_size("def f(:\n")


def test_refactor_growth_reports_extracted_helper_as_larger():
    assert refactor_growth(
        "def f(x):\n    return x * 2 + 1\n",
        "def _double(x):\n    return x * 2\n\n\ndef f(x):\n    return _double(x) + 1\n",
    ) == (13, 22)


def test_refactor_growth_reports_single_use_constant_as_larger():
    assert refactor_growth(
        "def f(x):\n    return x > 10\n",
        "LIMIT = 10\n\n\ndef f(x):\n    return x > LIMIT\n",
    ) == (10, 15)


def test_refactor_growth_treats_removing_duplication_as_not_growth():
    assert refactor_growth(
        "def a(s):\n    return s.strip().lower().replace(' ', '-')\n\n"
        "\ndef b(s):\n    return 'x-' + s.strip().lower().replace(' ', '-')\n",
        "def a(s):\n    return s.strip().lower().replace(' ', '-')\n\n"
        "\ndef b(s):\n    return 'x-' + a(s)\n",
    ) is None


def test_refactor_growth_returns_none_for_same_size_and_unparseable_refactor():
    assert refactor_growth(
        "def f(x):\n    return x + 1\n",
        "def f(value):\n    return value + 1\n",
    ) is None
    assert refactor_growth(
        "def f(x):\n    return x + 1\n",
        "def f(:\n",
    ) is None


_GROWN = "def f(x):\n    return x * 2 + 1\n"
_WITH_HELPER = "def _double(x):\n    return x * 2\n\n\ndef f(x):\n    return _double(x) + 1\n"
_DUPLICATED = (
    "def a(s):\n    return s.strip().lower().replace(' ', '-')\n\n\n"
    "def b(s):\n    return 'x-' + s.strip().lower().replace(' ', '-')\n"
)
_DEDUPLICATED = (
    "def a(s):\n    return s.strip().lower().replace(' ', '-')\n\n\n"
    "def b(s):\n    return 'x-' + a(s)\n"
)


def _refactor(tmp_path, current, refactored, **pod_options):
    """run_refactor on a file holding `current`, with the worker's
    whole-file refactor returning `refactored` and the pulse passing."""
    worker = MagicMock()
    worker.generate_refactor.return_value = refactored
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="1 passed")
    pod = PythonLanguagePod(worker, tmp_path, orchestrator, **pod_options)
    impl = tmp_path / "src" / "calc.py"
    impl.parent.mkdir(parents=True, exist_ok=True)
    impl.write_text(current)
    spec = PodSpec(
        feature_requirement="calc",
        test_file=tmp_path / "tests" / "test_calc.py",
        implementation_file=impl,
        cycle_number=1,
    )
    result = pod.run_refactor(spec)
    gates = {gate["gate"]: gate for gate in pod.last_gates}
    return result, gates, orchestrator, impl.read_text()


def test_a_refactor_that_grows_the_code_is_dropped_before_the_sandbox_runs(tmp_path):
    result, gates, orchestrator, on_disk = _refactor(
        tmp_path, _GROWN, _WITH_HELPER, refactor_size_check=True
    )

    detail = "made the code bigger: 13 to 22 code nodes"
    assert (gates["refactor size"]["passed"], gates["refactor size"]["detail"]) == (False, detail)
    orchestrator.pulse.assert_not_called()
    assert on_disk == _GROWN
    assert result.passed and detail in result.output


def test_a_refactor_that_shrinks_the_code_goes_on_to_the_sandbox(tmp_path):
    _, gates, orchestrator, on_disk = _refactor(
        tmp_path, _DUPLICATED, _DEDUPLICATED, refactor_size_check=True
    )

    assert (gates["refactor size"]["passed"], gates["refactor size"]["detail"]) == (True, "")
    orchestrator.pulse.assert_called_once()
    assert on_disk == _DEDUPLICATED


def test_by_default_a_growing_refactor_goes_on_to_the_sandbox(tmp_path):
    result, gates, orchestrator, on_disk = _refactor(tmp_path, _GROWN, _WITH_HELPER)

    assert "refactor size" not in gates
    orchestrator.pulse.assert_called_once()
    assert result.passed and on_disk == _WITH_HELPER
