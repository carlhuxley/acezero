# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import ast
from pathlib import Path

from acezero.agents.language_pod import PhaseResult
from tests.test_python_language_pod import (
    _write_multi_file_targets,
    make_multi_file_pod,
    make_multi_file_spec,
    make_patch_pod,
    spec,
)


def test_patch_green_retry_receives_previous_attempt_in_cycle(tmp_path):
    pod = make_patch_pod(tmp_path)
    pod._orchestrator.pulse.side_effect = [
        PhaseResult(passed=False, output="1 failed", error=None),
        PhaseResult(passed=False, output="1 failed", error=None),
    ]
    current_spec = spec(tmp_path, cycle=2)
    current_spec.implementation_file.parent.mkdir(parents=True, exist_ok=True)
    current_spec.implementation_file.write_text("def foo():\n    return 1\n")

    pod.run_green(current_spec)
    pod.run_green(current_spec)

    calls = pod._worker.generate_patch.call_args_list
    assert len(calls) == 2
    assert "previous_attempts" not in calls[0].kwargs
    assert calls[1].kwargs["previous_attempts"] == [
        "--- a/order.py\n"
        "+++ b/order.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def foo():\n"
        "-    return 1\n"
        "+    return 2\n"
    ]


def test_patch_green_third_retry_receives_both_prior_attempts(tmp_path):
    pod = make_patch_pod(tmp_path)
    pod._orchestrator.pulse.side_effect = [
        PhaseResult(passed=False, output="1 failed", error=None),
        PhaseResult(passed=False, output="1 failed", error=None),
        PhaseResult(passed=False, output="1 failed", error=None),
    ]
    current_spec = spec(tmp_path, cycle=2)
    current_spec.implementation_file.parent.mkdir(parents=True, exist_ok=True)
    current_spec.implementation_file.write_text("def foo():\n    return 1\n")

    pod.run_green(current_spec)
    pod.run_green(current_spec)
    pod.run_green(current_spec)

    calls = pod._worker.generate_patch.call_args_list
    assert len(calls) == 3
    d1 = (
        "--- a/order.py\n"
        "+++ b/order.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def foo():\n"
        "-    return 1\n"
        "+    return 2\n"
    )
    assert calls[2].kwargs["previous_attempts"] == [d1, d1]


def test_patch_green_retry_context_resets_for_next_cycle(tmp_path):
    pod = make_patch_pod(tmp_path)
    pod._orchestrator.pulse.side_effect = [
        PhaseResult(passed=False, output="1 failed", error=None),
        PhaseResult(passed=False, output="1 failed", error=None),
    ]
    cycle_two_spec = spec(tmp_path, cycle=2)
    cycle_two_spec.implementation_file.parent.mkdir(parents=True, exist_ok=True)
    cycle_two_spec.implementation_file.write_text("def foo():\n    return 1\n")
    cycle_three_spec = spec(tmp_path, cycle=3)

    pod.run_green(cycle_two_spec)
    pod.run_green(cycle_three_spec)

    calls = pod._worker.generate_patch.call_args_list
    assert len(calls) == 2
    assert "previous_attempts" not in calls[1].kwargs


def test_patch_green_passing_attempt_clears_retry_context(tmp_path):
    pod = make_patch_pod(tmp_path)
    pod._orchestrator.pulse.side_effect = [
        PhaseResult(passed=False, output="1 failed", error=None),
        PhaseResult(passed=True, output="1 passed", error=None),
        PhaseResult(passed=True, output="1 passed", error=None),
    ]
    current_spec = spec(tmp_path, cycle=2)
    current_spec.implementation_file.parent.mkdir(parents=True, exist_ok=True)
    current_spec.implementation_file.write_text("def foo():\n    return 1\n")

    pod.run_green(current_spec)
    pod.run_green(current_spec)
    pod.run_green(current_spec)

    calls = pod._worker.generate_patch.call_args_list
    assert len(calls) == 3
    assert "previous_attempts" not in calls[2].kwargs


def test_unapplied_patch_does_not_add_retry_context(tmp_path):
    pod = make_patch_pod(
        tmp_path,
        pulse_result=PhaseResult(passed=False, output="1 failed", error=None),
    )
    current_spec = spec(tmp_path, cycle=2)
    current_spec.implementation_file.parent.mkdir(parents=True, exist_ok=True)
    current_spec.implementation_file.write_text("def foo():\n    return 7\n")

    results = [pod.run_green(current_spec), pod.run_green(current_spec)]

    assert len(results) == 2
    assert all(
        result.error is not None
        and result.error.startswith("PATCH_APPLY_FAILED:")
        for result in results
    )
    calls = pod._worker.generate_patch.call_args_list
    assert len(calls) == 2
    assert "previous_attempts" not in calls[1].kwargs


def test_green_method_ast_size_caps_and_retry_helpers():
    source_path = Path(__file__).resolve().parents[1] / "acezero" / "agents" / "python_language_pod.py"
    module = ast.parse(source_path.read_text())
    pod_class = next(
        node
        for node in module.body
        if isinstance(node, ast.ClassDef) and node.name == "PythonLanguagePod"
    )
    methods = {
        node.name: node
        for node in pod_class.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }

    assert "_previous_attempts_kwargs" in methods
    assert "_record_green_attempt" in methods
    assert "_run_green_impl" in methods
    assert "_run_multi_file_green" in methods
    assert methods["_run_green_impl"].end_lineno - methods["_run_green_impl"].lineno + 1 <= 135
    assert methods["_run_multi_file_green"].end_lineno - methods["_run_multi_file_green"].lineno + 1 <= 128


def test_multi_file_green_retries_do_not_receive_previous_attempts(tmp_path):
    pod = make_multi_file_pod(tmp_path)
    pod._orchestrator.pulse.side_effect = [
        PhaseResult(passed=False, output="1 failed", error=None),
        PhaseResult(passed=False, output="1 failed", error=None),
    ]
    current_spec = make_multi_file_spec(tmp_path, cycle=2)
    _write_multi_file_targets(current_spec)

    pod.run_green(current_spec)
    pod.run_green(current_spec)

    calls = pod._worker.generate_multi_file_patch.call_args_list
    assert len(calls) == 2
    assert all("previous_attempts" not in call.kwargs for call in calls)
