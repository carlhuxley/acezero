# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0
"""features/call_trace.feature, glue: PythonLanguagePod traces the failing
tests once per cycle, on a multi-file GREEN's first retry, and passes what
ran to the worker as ran_by_file. Hand-written with the glue."""

from unittest.mock import MagicMock

from acezero.agents.language_pod import PhaseResult
from tests.test_python_language_pod import (
    _write_multi_file_targets,
    make_multi_file_pod,
    make_multi_file_spec,
)

_FAILING = PhaseResult(passed=False, output="1 failed", error="assert 1 == 2")
_TRACE = (
    "F\n"
    "FAILED tests/test_order.py::test_x - assert 1 == 2\n"
    "ACE-RAN /workspace/order.py foo\n"
    "ACE-RAN /workspace/schemas.py E\n"
)


def _pod_and_spec(tmp_path, *, cycle=1, failed_ids=("tests/test_order.py::test_x",)):
    s = make_multi_file_spec(tmp_path, cycle=cycle)
    _write_multi_file_targets(s)
    pod = make_multi_file_pod(tmp_path, pulse_result=_FAILING, patch_escalation_threshold=99)
    pod._orchestrator.trace_functions.return_value = _TRACE
    pod._red_failed_ids[cycle] = list(failed_ids)
    return pod, s


def _ran_by_file_of(pod, call_index):
    return pod._worker.generate_multi_file_patch.call_args_list[call_index].kwargs.get("ran_by_file")


def test_red_keeps_the_ids_of_the_tests_it_left_failing(tmp_path):
    s = make_multi_file_spec(tmp_path)
    _write_multi_file_targets(s)
    pod = make_multi_file_pod(tmp_path)
    pod._worker.generate_test.side_effect = None
    pod._worker.generate_test.return_value = "from order import foo\n\n\ndef test_x():\n    assert foo() == 2\n"
    pod._orchestrator.pulse.return_value = PhaseResult(
        passed=False,
        output="FAILED tests/test_order.py::test_x - assert 1 == 2\n1 failed in 0.01s\n",
        error="1 failed",
    )

    result = pod.run_red(s)

    assert not result.passed
    assert pod._red_failed_ids[s.cycle_number] == ["tests/test_order.py::test_x"]


def test_the_first_attempt_never_traces(tmp_path):
    pod, s = _pod_and_spec(tmp_path)

    pod.run_green(s)

    pod._orchestrator.trace_functions.assert_not_called()
    assert _ran_by_file_of(pod, 0) is None


def test_the_second_attempt_traces_once_and_later_attempts_reuse_it(tmp_path):
    pod, s = _pod_and_spec(tmp_path)

    pod.run_green(s)
    pod.run_green(s)
    pod.run_green(s)

    pod._orchestrator.trace_functions.assert_called_once()
    expected = {"order.py": {"foo"}, "schemas.py": {"E"}}
    assert _ran_by_file_of(pod, 1) == expected
    assert _ran_by_file_of(pod, 2) == expected


def test_the_trace_runs_reds_failing_tests_on_the_files_before_the_patch(tmp_path):
    pod, s = _pod_and_spec(tmp_path)

    pod.run_green(s)
    pod.run_green(s)

    files, test_ids, targets = pod._orchestrator.trace_functions.call_args[0]
    assert test_ids == ["tests/test_order.py::test_x"]
    assert sorted(targets) == ["order.py", "schemas.py"]
    assert files["order.py"] == "def foo():\n    return 1\n"
    assert files["schemas.py"] == "class E:\n    OLD = 1\n"
    assert "test_order.py" in files


def test_a_trace_that_fails_leaves_ran_by_file_out_and_is_not_retried(tmp_path):
    pod, s = _pod_and_spec(tmp_path)
    pod._orchestrator.trace_functions.side_effect = RuntimeError("podman: container gone")

    pod.run_green(s)
    second = pod.run_green(s)
    pod.run_green(s)

    assert second.error == _FAILING.error
    assert pod._orchestrator.trace_functions.call_count == 1
    assert _ran_by_file_of(pod, 1) is None
    assert _ran_by_file_of(pod, 2) is None


def test_an_empty_trace_leaves_ran_by_file_out(tmp_path):
    pod, s = _pod_and_spec(tmp_path)
    pod._orchestrator.trace_functions.return_value = ""

    pod.run_green(s)
    pod.run_green(s)

    assert _ran_by_file_of(pod, 1) is None


def test_no_trace_without_failing_tests_from_red(tmp_path):
    pod, s = _pod_and_spec(tmp_path, failed_ids=())

    pod.run_green(s)
    pod.run_green(s)

    pod._orchestrator.trace_functions.assert_not_called()


def test_no_trace_while_the_worker_cannot_take_ran_by_file(tmp_path):
    pod, s = _pod_and_spec(tmp_path)
    patch = pod._worker.generate_multi_file_patch.side_effect

    def without_ran_by_file(spec, *, existing_by_file, error_output="", test_code=""):
        return patch(spec, existing_by_file=existing_by_file)

    pod._worker.generate_multi_file_patch = MagicMock(spec=without_ran_by_file, side_effect=without_ran_by_file)

    pod.run_green(s)
    pod.run_green(s)

    pod._orchestrator.trace_functions.assert_not_called()


def test_each_cycle_traces_again(tmp_path):
    pod, s = _pod_and_spec(tmp_path)
    pod.run_green(s)
    pod.run_green(s)

    next_cycle = make_multi_file_spec(tmp_path, cycle=2)
    pod._red_failed_ids[2] = ["tests/test_order.py::test_y"]
    pod.run_green(next_cycle)
    pod.run_green(next_cycle)

    assert pod._orchestrator.trace_functions.call_count == 2
    assert pod._orchestrator.trace_functions.call_args[0][1] == ["tests/test_order.py::test_y"]
