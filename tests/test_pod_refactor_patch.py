# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""#85: REFACTOR in patch mode uses SEARCH/REPLACE blocks instead of
regenerating the whole file (whose response truncated on large modules),
and an unusable REFACTOR output no longer fails a cycle whose GREEN passed."""
from unittest.mock import MagicMock

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod
from acezero.agents.worker_agent import NO_REFACTOR_CHANGES, WorkerAgent

IMPL = "def total(xs):\n    result = 0\n    for x in xs:\n        result += x\n    return result\n"
PATCH = (
    "<<<<<<< SEARCH\n"
    "    result = 0\n    for x in xs:\n        result += x\n    return result\n"
    "=======\n"
    "    return sum(xs)\n"
    ">>>>>>> REPLACE\n"
)


def _setup(tmp_path, *, patch_mode: bool, pulse_passes: bool = True):
    test_file = tmp_path / "tests" / "test_m.py"
    test_file.parent.mkdir()
    test_file.write_text("from m import total\n\ndef test_total():\n    assert total([1, 2]) == 3\n")
    impl = tmp_path / "src" / "m.py"
    impl.parent.mkdir()
    impl.write_text(IMPL)
    worker = MagicMock()
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=pulse_passes, output="1 passed" if pulse_passes else "1 failed")
    pod = PythonLanguagePod(worker, tmp_path, orchestrator, use_patch_mode=patch_mode)
    spec = PodSpec(feature_requirement="sum", test_file=test_file, implementation_file=impl, cycle_number=1)
    return pod, worker, orchestrator, spec, impl


def test_patch_mode_refactor_applies_search_replace_blocks(tmp_path):
    pod, worker, orchestrator, spec, impl = _setup(tmp_path, patch_mode=True)
    worker.generate_refactor_patch.return_value = PATCH

    result = pod.run_refactor(spec)

    assert result.passed is True
    assert impl.read_text() == "def total(xs):\n    return sum(xs)\n"
    worker.generate_refactor.assert_not_called()
    assert orchestrator.pulse.call_count == 1


def test_patch_mode_no_changes_keeps_code_without_pulsing(tmp_path):
    pod, worker, orchestrator, spec, impl = _setup(tmp_path, patch_mode=True)
    worker.generate_refactor_patch.return_value = f"  {NO_REFACTOR_CHANGES}\n"

    result = pod.run_refactor(spec)

    assert result.passed is True
    assert impl.read_text() == IMPL
    orchestrator.pulse.assert_not_called()


def test_unappliable_refactor_patch_is_skipped_not_a_cycle_failure(tmp_path):
    pod, worker, orchestrator, spec, impl = _setup(tmp_path, patch_mode=True)
    worker.generate_refactor_patch.return_value = (
        "<<<<<<< SEARCH\n    nothing like this exists\n=======\n    x\n>>>>>>> REPLACE\n"
    )

    result = pod.run_refactor(spec)

    assert result.passed is True
    assert "REFACTOR skipped" in result.output
    assert impl.read_text() == IMPL
    orchestrator.pulse.assert_not_called()


def test_truncated_whole_file_refactor_is_skipped_not_a_cycle_failure(tmp_path):
    pod, worker, orchestrator, spec, impl = _setup(tmp_path, patch_mode=False)
    worker.generate_refactor.return_value = 'def total(xs):\n    return "unterminated'

    result = pod.run_refactor(spec)

    assert result.passed is True
    assert "not valid Python" in result.output
    assert impl.read_text() == IMPL
    orchestrator.pulse.assert_not_called()


def test_refactor_patch_that_breaks_tests_still_fails_and_is_not_committed(tmp_path):
    pod, worker, _, spec, impl = _setup(tmp_path, patch_mode=True, pulse_passes=False)
    worker.generate_refactor_patch.return_value = PATCH

    result = pod.run_refactor(spec)

    assert result.passed is False
    assert impl.read_text() == IMPL


def test_refactor_patch_prompt_asks_for_blocks_or_no_changes(tmp_path):
    llm = MagicMock()
    llm.generate.return_value = {"content": NO_REFACTOR_CHANGES}
    spec = PodSpec(
        feature_requirement="sum", test_file=tmp_path / "test_m.py",
        implementation_file=tmp_path / "m.py", cycle_number=1,
    )

    WorkerAgent(llm).generate_refactor_patch(spec, current_code=IMPL)

    prompt = llm.generate.call_args.args[0]
    assert "<<<<<<< SEARCH" in prompt
    assert NO_REFACTOR_CHANGES in prompt
    assert IMPL in prompt
