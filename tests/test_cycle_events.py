# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import ast
import hashlib
import inspect
from pathlib import Path

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.tdd_cycle_runner import TDDCycleRunner


def test_run_phase_event_wrapper_ast_contract_r8_r9():
    source_path = Path(__file__).parents[1] / "acezero" / "agents" / "tdd_cycle_runner.py"
    module = ast.parse(source_path.read_text())

    runner = next(
        node
        for node in module.body
        if isinstance(node, ast.ClassDef) and node.name == "TDDCycleRunner"
    )
    run_phase = next(
        node
        for node in runner.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "_run_phase"
    )
    docstring = ast.get_docstring(run_phase) or ""
    assert "`TDDCycleRunner.run()` is the only real" in docstring
    assert "`call` is a zero-arg callable so each call site keeps its own exact" in docstring
    assert "set_current_phase() tags this thread for the duration of `call()`" in docstring
    assert "event log" in docstring

    forbidden_constants = {
        "phase_start",
        "phase_end",
        "test_code",
        "code_diff",
        "red_rejected",
    }
    assert not any(
        isinstance(node, ast.Constant) and node.value in forbidden_constants
        for node in ast.walk(run_phase)
    )

    complexity_nodes = (ast.If, ast.For, ast.While, ast.IfExp, ast.BoolOp, ast.comprehension)
    assert sum(isinstance(node, complexity_nodes) for node in ast.walk(run_phase)) <= 4

    run = next(
        node
        for node in runner.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "run"
    )
    assert not any(
        isinstance(node, ast.Name)
        and node.id == "green_attempt_limit"
        and isinstance(node.ctx, ast.Store)
        for node in ast.walk(run)
    )


def test_cycle_without_event_log_preserves_retry_behavior_and_signature(tmp_path):
    class Pod:
        def __init__(self):
            self.phase_calls = []
            self.green_count = 0

        def run_red(self, spec):
            self.phase_calls.append("RED")
            return PhaseResult(passed=False, output="1 failed")

        def run_green(self, spec, escalate=False):
            self.phase_calls.append("GREEN")
            self.green_count += 1
            if self.green_count == 1:
                return PhaseResult(
                    passed=False, output="AssertionError: expected 3 got 0"
                )
            spec.implementation_file.write_text(
                "def add(a, b):\n    return a + b\n"
            )
            return PhaseResult(passed=True, output="1 passed")

        def run_refactor(self, spec):
            self.phase_calls.append("REFACTOR")
            return PhaseResult(passed=True, output="1 passed")

        def token_usage(self):
            return []

    pods = []
    specs = []
    for name in ("first", "second"):
        root = tmp_path / name
        root.mkdir()
        test_file = root / "test_add.py"
        test_file.write_text("def test_add():\n    assert add(1, 2) == 3\n")
        spec = PodSpec(
            feature_requirement="add two numbers",
            test_file=test_file,
            implementation_file=root / "add.py",
            cycle_number=1,
        )
        pods.append(Pod())
        specs.append(spec)

    pod, other_pod = pods
    result = TDDCycleRunner(pod).run(specs[0])
    other_result = TDDCycleRunner(other_pod, event_log=None).run(specs[1])

    assert result.success is True
    assert result.green_attempts == 2
    assert other_result.success is True
    assert other_result.green_attempts == 2
    assert pod.phase_calls == other_pod.phase_calls
    assert pod.phase_calls == ["RED", "GREEN", "GREEN", "REFACTOR"]

    init_parameters = list(inspect.signature(TDDCycleRunner.__init__).parameters.values())
    assert init_parameters[-1].name == "event_log"
    assert init_parameters[-1].default is None
    run_phase_parameters = inspect.signature(TDDCycleRunner._run_phase).parameters
    assert run_phase_parameters["spec"].default is None


def test_event_log_records_retry_attempts_and_green_file_digest(tmp_path):
    class Pod:
        def __init__(self):
            self.green_count = 0

        def run_red(self, spec):
            return PhaseResult(passed=False, output="1 failed")

        def run_green(self, spec, escalate=False):
            self.green_count += 1
            if self.green_count == 1:
                return PhaseResult(
                    passed=False, output="AssertionError: expected 3 got 0"
                )
            spec.implementation_file.write_text(
                "def add(a, b):\n    return a + b\n"
            )
            return PhaseResult(passed=True, output="1 passed")

        def run_refactor(self, spec):
            return PhaseResult(passed=True, output="1 passed")

        def token_usage(self):
            return []

    class EventLog:
        def __init__(self):
            self.events = []

        def emit(self, kind, *, scenario=None, cycle=None, phase=None, data=None):
            self.events.append({
                "kind": kind,
                "scenario": scenario,
                "cycle": cycle,
                "phase": phase,
                "data": data,
            })

    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "test_add.py",
        implementation_file=tmp_path / "add.py",
        cycle_number=2,
        scenario_name="Adds",
    )
    log = EventLog()

    TDDCycleRunner(Pod(), event_log=log).run(spec)

    assert [(event["kind"], event["phase"]) for event in log.events] == [
        ("phase_start", "RED"),
        ("phase_end", "RED"),
        ("phase_start", "GREEN"),
        ("phase_end", "GREEN"),
        ("phase_start", "GREEN"),
        ("phase_end", "GREEN"),
        ("code_diff", "GREEN"),
        ("phase_start", "REFACTOR"),
        ("phase_end", "REFACTOR"),
    ]
    assert all(event["scenario"] == "Adds" for event in log.events)
    assert all(event["cycle"] == 2 for event in log.events)

    green_starts = [
        event for event in log.events
        if event["kind"] == "phase_start" and event["phase"] == "GREEN"
    ]
    assert [event["data"]["attempt"] for event in green_starts] == [1, 2]

    green_ends = [
        event for event in log.events
        if event["kind"] == "phase_end" and event["phase"] == "GREEN"
    ]
    assert green_ends[0]["data"]["passed"] is False
    assert green_ends[0]["data"]["error"] is None
    assert green_ends[0]["data"]["output"] == "AssertionError: expected 3 got 0"
    assert green_ends[1]["data"]["files"] == {
        str(spec.test_file): None,
        str(spec.implementation_file): hashlib.sha256(
            spec.implementation_file.read_bytes()
        ).hexdigest(),
    }


def test_red_test_code_event_follows_changed_red_and_unchanged_red_emits_none(tmp_path):
    code = "def test_add():\n    assert add(1, 2) == 3\n"

    class Pod:
        def __init__(self, write_red):
            self.write_red = write_red

        def run_red(self, spec):
            if self.write_red:
                spec.test_file.write_text(code)
            return PhaseResult(passed=False, output="1 failed")

        def run_green(self, spec, escalate=False):
            return PhaseResult(passed=False, output="1 failed")

        def run_refactor(self, spec):
            return PhaseResult(passed=True, output="1 passed")

        def token_usage(self):
            return []

    class EventLog:
        def __init__(self):
            self.events = []

        def emit(self, kind, *, scenario=None, cycle=None, phase=None, data=None):
            self.events.append({
                "kind": kind,
                "scenario": scenario,
                "cycle": cycle,
                "phase": phase,
                "data": data,
            })

    changed_spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "test_add.py",
        implementation_file=tmp_path / "add.py",
        cycle_number=2,
        scenario_name="Adds",
    )
    changed_log = EventLog()
    TDDCycleRunner(Pod(write_red=True), event_log=changed_log).run(changed_spec)

    red_end_index = next(
        index
        for index, event in enumerate(changed_log.events)
        if event["kind"] == "phase_end" and event["phase"] == "RED"
    )
    assert changed_log.events[red_end_index + 1]["kind"] == "test_code"
    assert changed_log.events[red_end_index + 1]["data"] == {
        "path": str(tmp_path / "test_add.py"),
        "code": "def test_add():\n    assert add(1, 2) == 3\n",
    }
    green_ends = [
        event for event in changed_log.events
        if event["kind"] == "phase_end" and event["phase"] == "GREEN"
    ]
    assert len(green_ends) == 3
    assert [event["data"]["attempt"] for event in green_ends] == [1, 2, 3]
    assert not any(event["kind"] == "code_diff" for event in changed_log.events)

    unchanged_spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "unchanged" / "test_add.py",
        implementation_file=tmp_path / "unchanged" / "add.py",
        cycle_number=2,
        scenario_name="Adds",
    )
    unchanged_spec.test_file.parent.mkdir(parents=True, exist_ok=True)
    unchanged_spec.test_file.write_text(code)
    unchanged_log = EventLog()
    TDDCycleRunner(Pod(write_red=False), event_log=unchanged_log).run(unchanged_spec)

    assert not any(event["kind"] == "test_code" for event in unchanged_log.events)


def test_green_and_refactor_emit_ordered_diffs_for_all_changed_targets(tmp_path):
    class Pod:
        def run_red(self, spec):
            return PhaseResult(passed=False, output="1 failed")

        def run_green(self, spec, escalate=False):
            spec.implementation_file.write_text("def add(a, b):\n    return a + b\n")
            spec.extra_target_files[0].write_text("X = 2\n")
            return PhaseResult(passed=True, output="1 passed")

        def run_refactor(self, spec):
            spec.implementation_file.write_text("def add(a, b):\n    return b + a\n")
            return PhaseResult(passed=True, output="1 passed")

        def token_usage(self):
            return []

    class EventLog:
        def __init__(self):
            self.events = []

        def emit(self, kind, *, scenario=None, cycle=None, phase=None, data=None):
            self.events.append({
                "kind": kind,
                "scenario": scenario,
                "cycle": cycle,
                "phase": phase,
                "data": data,
            })

    add_file = tmp_path / "add.py"
    helper_file = tmp_path / "helper.py"
    add_file.write_text("def add(a, b):\n    return 0\n")
    helper_file.write_text("X = 1\n")
    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "test_add.py",
        implementation_file=add_file,
        cycle_number=2,
        scenario_name="Adds",
        extra_target_files=[helper_file],
    )
    log = EventLog()

    TDDCycleRunner(Pod(), event_log=log).run(spec)

    green_end = next(
        index for index, event in enumerate(log.events)
        if event["kind"] == "phase_end" and event["phase"] == "GREEN"
    )
    green_diffs = [
        (index, event) for index, event in enumerate(log.events)
        if event["kind"] == "code_diff" and event["phase"] == "GREEN"
    ]
    assert len(green_diffs) == 2
    assert [event["data"]["path"] for _, event in green_diffs] == [
        str(add_file), str(helper_file)
    ]
    assert all(index > green_end for index, _ in green_diffs)
    add_diff = green_diffs[0][1]["data"]["diff"]
    assert add_diff.startswith(f"--- a/{add_file}\n+++ b/{add_file}\n")
    assert "-    return 0\n" in add_diff
    assert "+    return a + b\n" in add_diff
    helper_diff = green_diffs[1][1]["data"]["diff"]
    assert helper_diff.startswith(f"--- a/{helper_file}\n+++ b/{helper_file}\n")
    assert "-X = 1\n" in helper_diff
    assert "+X = 2\n" in helper_diff

    refactor_end = next(
        index for index, event in enumerate(log.events)
        if event["kind"] == "phase_end" and event["phase"] == "REFACTOR"
    )
    refactor_diffs = [
        (index, event) for index, event in enumerate(log.events)
        if event["kind"] == "code_diff" and event["phase"] == "REFACTOR"
    ]
    assert len(refactor_diffs) == 1
    assert refactor_diffs[0][0] > refactor_end
    assert refactor_diffs[0][1]["data"]["path"] == str(add_file)
    assert "+    return b + a\n" in refactor_diffs[0][1]["data"]["diff"]

    unchanged_log = EventLog()
    add_file.write_text("def add(a, b):\n    return 0\n")
    unchanged_runner = TDDCycleRunner(Pod(), event_log=unchanged_log)
    unchanged_result = unchanged_runner._run_phase(
        "GREEN",
        lambda: (
            add_file.write_text("def add(a, b):\n    return 0\n"),
            PhaseResult(passed=True, output="1 passed"),
        )[1],
        2,
        spec=spec,
    )
    assert unchanged_result.passed is True
    assert not any(event["kind"] == "code_diff" for event in unchanged_log.events)

    failed_log = EventLog()
    failed_runner = TDDCycleRunner(Pod(), event_log=failed_log)
    failed_result = failed_runner._run_phase(
        "GREEN",
        lambda: (
            add_file.write_text("def add(a, b):\n    return 1\n"),
            PhaseResult(passed=False, output="1 failed"),
        )[1],
        2,
        spec=spec,
    )
    assert failed_result.passed is False
    failed_end = next(
        index for index, event in enumerate(failed_log.events)
        if event["kind"] == "phase_end" and event["phase"] == "GREEN"
    )
    failed_diffs = [
        (index, event) for index, event in enumerate(failed_log.events)
        if event["kind"] == "code_diff" and event["phase"] == "GREEN"
    ]
    assert len(failed_diffs) == 1
    assert failed_diffs[0][0] > failed_end
    assert failed_diffs[0][1]["data"]["path"] == str(add_file)

    no_spec_log = EventLog()
    no_spec_runner = TDDCycleRunner(Pod(), event_log=no_spec_log)
    no_spec_result = no_spec_runner._run_phase(
        "GREEN", lambda: PhaseResult(passed=True, output="1 passed"), 2
    )
    assert no_spec_result.passed is True
    assert no_spec_log.events == []


def test_red_rejections_include_each_attempt_reason_and_ignore_test_output(tmp_path):
    class Pod:
        def __init__(self, red_result):
            self.red_result = red_result

        def run_red(self, spec):
            return self.red_result

        def run_green(self, spec, escalate=False):
            return PhaseResult(passed=True, output="1 passed")

        def run_refactor(self, spec):
            return PhaseResult(passed=True, output="1 passed")

        def token_usage(self):
            return []

    class EventLog:
        def __init__(self):
            self.events = []

        def emit(self, kind, *, scenario=None, cycle=None, phase=None, data=None):
            self.events.append({
                "kind": kind,
                "scenario": scenario,
                "cycle": cycle,
                "phase": phase,
                "data": data,
            })

    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "test_add.py",
        implementation_file=tmp_path / "add.py",
        cycle_number=2,
        scenario_name="Adds",
    )
    reason = "RED_INVALID: the test fails at import"
    rejected_log = EventLog()

    TDDCycleRunner(
        Pod(PhaseResult(passed=False, output="", error=reason)),
        event_log=rejected_log,
        max_red_attempts=2,
    ).run(spec)

    assert [(event["kind"], event["phase"]) for event in rejected_log.events] == [
        ("phase_start", "RED"),
        ("phase_end", "RED"),
        ("red_rejected", "RED"),
        ("phase_start", "RED"),
        ("phase_end", "RED"),
        ("red_rejected", "RED"),
    ]
    rejected = [event for event in rejected_log.events if event["kind"] == "red_rejected"]
    assert len(rejected) == 2
    assert [event["data"] for event in rejected] == [
        {"attempt": 1, "reason": reason},
        {"attempt": 2, "reason": reason},
    ]

    test_output_log = EventLog()
    TDDCycleRunner(
        Pod(PhaseResult(passed=False, output="1 failed", error=None)),
        event_log=test_output_log,
        max_red_attempts=2,
    ).run(spec)

    assert not any(event["kind"] == "red_rejected" for event in test_output_log.events)


def test_event_log_emit_failure_warns_once_without_breaking_cycle(tmp_path, caplog):
    class Pod:
        def __init__(self):
            self.green_count = 0

        def run_red(self, spec):
            return PhaseResult(passed=False, output="1 failed")

        def run_green(self, spec, escalate=False):
            self.green_count += 1
            if self.green_count == 1:
                return PhaseResult(
                    passed=False, output="AssertionError: expected 3 got 0"
                )
            spec.implementation_file.write_text(
                "def add(a, b):\n    return a + b\n"
            )
            return PhaseResult(passed=True, output="1 passed")

        def run_refactor(self, spec):
            return PhaseResult(passed=True, output="1 passed")

        def token_usage(self):
            return []

    class FailingEventLog:
        def emit(self, kind, *, scenario=None, cycle=None, phase=None, data=None):
            raise RuntimeError("disk gone")

    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "test_add.py",
        implementation_file=tmp_path / "add.py",
        cycle_number=2,
        scenario_name="Adds",
    )

    result = TDDCycleRunner(Pod(), event_log=FailingEventLog()).run(spec)

    assert result.success is True
    assert result.green_attempts == 2
    warnings = [
        record
        for record in caplog.records
        if record.name == "acezero.agents.tdd_cycle_runner"
        and record.levelname == "WARNING"
    ]
    assert len(warnings) == 1
    assert "disk gone" in warnings[0].getMessage()


def test_run_ast_preserves_dashboard_docstring_without_attempt_state_or_extra_emitters():
    source_path = Path(__file__).parents[1] / "acezero" / "agents" / "tdd_cycle_runner.py"
    module = ast.parse(source_path.read_text())
    runner = next(
        node
        for node in module.body
        if isinstance(node, ast.ClassDef) and node.name == "TDDCycleRunner"
    )
    run_phase = next(
        node
        for node in runner.body
        if isinstance(node, ast.FunctionDef) and node.name == "_run_phase"
    )
    run = next(
        node
        for node in runner.body
        if isinstance(node, ast.FunctionDef) and node.name == "run"
    )

    docstring = ast.get_docstring(run_phase) or ""
    assert "dashboard (`ace dashboard`). `TDDCycleRunner.run()` is the only real" in docstring
    assert "dashboard event log" not in docstring

    assert not any(
        isinstance(node, ast.Name)
        and node.id == "green_attempt_limit"
        and isinstance(node.ctx, ast.Store)
        or isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "self"
        and node.attr == "_phase_attempts"
        and isinstance(node.ctx, ast.Store)
        for node in ast.walk(run)
    )
    assert not any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "self"
        and node.func.attr.startswith("_emit")
        and node.func.attr not in {"_emit", "_emit_cycle_completed"}
        for node in ast.walk(run)
    )


def test_cycle_without_event_log_retries_rejected_red_before_stopping(tmp_path):
    class Pod:
        def __init__(self):
            self.phase_calls = []

        def run_red(self, spec):
            self.phase_calls.append("RED")
            return PhaseResult(
                passed=False, output="", error="RED_INVALID: test cannot be imported"
            )

        def run_green(self, spec, escalate=False):
            self.phase_calls.append("GREEN")
            return PhaseResult(passed=True, output="1 passed")

        def run_refactor(self, spec):
            self.phase_calls.append("REFACTOR")
            return PhaseResult(passed=True, output="1 passed")

        def token_usage(self):
            return []

    pod = Pod()
    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "test_add.py",
        implementation_file=tmp_path / "add.py",
        cycle_number=2,
    )

    result = TDDCycleRunner(pod, max_red_attempts=2).run(spec)

    assert result.success is False
    assert pod.phase_calls == ["RED", "RED"]


def test_standalone_red_rejection_emits_attempt_reason_events(tmp_path):
    class EventLog:
        def __init__(self):
            self.events = []

        def emit(self, kind, *, scenario=None, cycle=None, phase=None, data=None):
            self.events.append({
                "kind": kind,
                "scenario": scenario,
                "cycle": cycle,
                "phase": phase,
                "data": data,
            })

    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "test_add.py",
        implementation_file=tmp_path / "add.py",
        cycle_number=2,
        scenario_name="Adds",
    )
    log = EventLog()
    runner = TDDCycleRunner(object(), event_log=log)

    runner._run_phase(
        "RED",
        lambda: PhaseResult(passed=False, output="", error="RED_INVALID: x"),
        2,
        spec=spec,
    )

    assert [event["kind"] for event in log.events] == [
        "phase_start",
        "phase_end",
        "red_rejected",
    ]
    assert log.events[-1]["data"] == {"attempt": 1, "reason": "RED_INVALID: x"}
