# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import threading

import pytest

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.tdd_cycle_runner import TDDCycleRunner
from acezero.ui.broadcaster import broadcast_event
from acezero.ui.events import ExecutionStreamEvent


def test_green_phase_streams_sink_pulses_and_caps_logged_lines(tmp_path):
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

    class Pod:
        def __init__(self, green_action):
            self.sink = None
            self.green_action = green_action

        def set_event_sink(self, sink):
            self.sink = sink

        def run_red(self, spec):
            return PhaseResult(passed=False, output="1 failed")

        def run_green(self, spec, escalate=False):
            self.green_action(self)
            return PhaseResult(passed=True, output="1 passed")

        def run_refactor(self, spec):
            return PhaseResult(passed=True, output="1 passed")

        def token_usage(self):
            return []

    def broadcast_chunks(phase, chunks):
        def send():
            for chunk in chunks:
                broadcast_event(
                    ExecutionStreamEvent(phase=phase, status="chunk", stdout_chunk=chunk),
                    project_root=tmp_path,
                )

        thread = threading.Thread(target=send)
        thread.start()
        thread.join()

    def run_case(label, green_action):
        log = EventLog()
        pod = Pod(green_action)
        spec = PodSpec(
            feature_requirement="add two numbers",
            test_file=tmp_path / f"test_{label}.py",
            implementation_file=tmp_path / f"{label}.py",
            cycle_number=2,
            scenario_name="Adds",
        )
        TDDCycleRunner(pod, event_log=log).run(spec)
        return log

    def pulse_if_attached(pod, kind, data):
        if pod.sink is not None:
            pod.sink(kind, data)

    def first_green(pod):
        pulse_if_attached(pod, "pulse", {"stage": "start", "purpose": "GREEN"})
        broadcast_chunks("GREEN", [
            "test_add.py::test_add PASSED",
            "=== 1 passed in 0.10s ===",
            "{",
            "x" * 600,
            "ignored RED output",
        ])
        pulse_if_attached(pod, "pulse", {"stage": "end", "purpose": "GREEN"})

    first_log = run_case("first", first_green)
    green_start = next(
        index for index, event in enumerate(first_log.events)
        if event["kind"] == "phase_start" and event["phase"] == "GREEN"
    )
    green_end = next(
        index for index in range(green_start + 1, len(first_log.events))
        if first_log.events[index]["kind"] == "phase_end"
        and first_log.events[index]["phase"] == "GREEN"
    )
    green_events = first_log.events[green_start + 1:green_end]
    assert [
        (event["kind"], event["data"])
        for event in green_events
    ] == [
        ("pulse", {"stage": "start", "purpose": "GREEN"}),
        ("pulse", {"stage": "line", "line": "test_add.py::test_add PASSED"}),
        ("pulse", {"stage": "line", "line": "=== 1 passed in 0.10s ==="}),
        ("pulse", {"stage": "end", "purpose": "GREEN"}),
    ]
    assert all(
        event["scenario"] == "Adds"
        and event["cycle"] == 2
        and event["phase"] == "GREEN"
        for event in green_events
    )

    def many_lines(pod):
        pulse_if_attached(pod, "pulse", {"stage": "start", "purpose": "GREEN"})
        broadcast_chunks("GREEN", [f"line {index}" for index in range(450)])

    capped_log = run_case("capped", many_lines)
    assert [
        event["data"]["line"]
        for event in capped_log.events
        if event["kind"] == "pulse" and event["data"].get("stage") == "line"
    ] == [f"line {index}" for index in range(400)]

    def long_line_before_summary(pod):
        pulse_if_attached(pod, "pulse", {"stage": "start", "purpose": "GREEN"})
        broadcast_chunks("GREEN", ["x" * 600, "=== 1 passed in 0.10s ==="])

    long_line_log = run_case("long_line", long_line_before_summary)
    assert [
        event["data"]["line"]
        for event in long_line_log.events
        if event["kind"] == "pulse" and event["data"].get("stage") == "line"
        and event["data"]["line"].startswith("x")
    ] == ["x" * 500]


def test_phase_gates_and_live_event_attachments_are_cleaned_up(tmp_path):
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

    class Pod:
        def __init__(self, *, raise_in_green=False):
            self.sink = None
            self.sink_calls = []
            self.last_gates = None
            self.raise_in_green = raise_in_green

        def set_event_sink(self, sink):
            self.sink_calls.append(sink)
            self.sink = sink

        def run_red(self, spec):
            self.last_gates = None
            return PhaseResult(passed=False, output="1 failed")

        def run_green(self, spec, escalate=False):
            if self.raise_in_green:
                raise RuntimeError("GREEN failed")
            self.last_gates = [
                {"gate": "model reply", "passed": True, "detail": ""},
                {
                    "gate": "tests",
                    "passed": True,
                    "detail": "1 passed",
                    "exit_code": 0,
                },
            ]
            return PhaseResult(passed=True, output="1 passed")

        def run_refactor(self, spec):
            return PhaseResult(passed=True, output="1 passed")

        def token_usage(self):
            return []

    def make_spec(label):
        return PodSpec(
            feature_requirement="add two numbers",
            test_file=tmp_path / f"test_{label}.py",
            implementation_file=tmp_path / f"{label}.py",
            cycle_number=2,
            scenario_name="Adds",
        )

    def broadcast_green_chunk():
        broadcast_event(
            ExecutionStreamEvent(
                phase="GREEN",
                status="chunk",
                stdout_chunk="after the run",
            ),
            project_root=tmp_path,
        )

    log = EventLog()
    pod = Pod()
    TDDCycleRunner(pod, event_log=log).run(make_spec("normal"))

    green_end = next(
        event for event in log.events
        if event["kind"] == "phase_end" and event["phase"] == "GREEN"
    )
    assert green_end["data"]["gates"] == [
        {"gate": "model reply", "passed": True, "detail": ""},
        {
            "gate": "tests",
            "passed": True,
            "detail": "1 passed",
            "exit_code": 0,
        },
    ]
    red_end = next(
        event for event in log.events
        if event["kind"] == "phase_end" and event["phase"] == "RED"
    )
    assert "gates" not in red_end["data"]
    assert pod.sink is None
    event_count = len(log.events)
    broadcast_green_chunk()
    assert len(log.events) == event_count

    error_log = EventLog()
    error_pod = Pod(raise_in_green=True)
    with pytest.raises(RuntimeError, match="GREEN failed"):
        TDDCycleRunner(error_pod, event_log=error_log).run(make_spec("error"))
    assert error_pod.sink is None
    event_count = len(error_log.events)
    broadcast_green_chunk()
    assert len(error_log.events) == event_count

    no_log_pod = Pod()
    TDDCycleRunner(no_log_pod, event_log=None).run(make_spec("no_log"))
    assert no_log_pod.sink_calls == []
