# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import inspect
from types import SimpleNamespace

from acezero.agents.gherkin_feature_bridge import ScenarioSpec
from acezero.agents.incremental_planner import TestIncrement
from acezero.agents.iterative_tdd_runner import IterativeTDDRunner
from acezero.agents.language_pod import PhaseResult, PodSpec


def test_iterative_runner_forwards_event_log_to_routed_and_unrouted_cycles(tmp_path):
    pod = object()
    planner = object()
    runner = IterativeTDDRunner(pod, planner)

    assert runner.event_log is None
    assert "event_log" not in inspect.signature(IterativeTDDRunner.__init__).parameters

    log = object()
    runner.event_log = log
    spec = PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "test_add.py",
        implementation_file=tmp_path / "add.py",
        cycle_number=1,
    )
    assert runner._cycle_runner(spec)._event_log is log

    class CycleRouter:
        clients = {"m1": object()}

        def route(self, cycle_number, *, impl_exists, edit_files):
            return SimpleNamespace(task_type="python", plan=["m1"])

    routed_runner = IterativeTDDRunner(pod, planner, cycle_router=CycleRouter())
    routed_runner.event_log = log

    assert routed_runner._cycle_runner(spec)._event_log is log


def test_iterative_runner_emits_guard_selection_and_records_unchanged_test(tmp_path):
    selection = {
        "target": "add.py",
        "candidates": ["test_a.py", "test_b.py"],
        "guards": ["test_a.py"],
        "skipped": [
            {"path": "test_b.py", "error": "AssertionError", "output": "1 failed"}
        ],
    }
    test_text = "def test_add():\n    assert add(1, 2) == 3\n"
    scenario = ScenarioSpec(name="Pinned scenario", steps=["Given a pinned scenario"])

    class Pod:
        def __init__(self, *, select=True):
            self.select = select
            self.calls = []
            if select:
                self.last_guard_selection = selection

        def pre_build_check(self, spec):
            self.calls.append("pre_build")
            if self.select:
                self.last_guard_selection = selection
            return PhaseResult(
                passed=True,
                output="guarding with 1 test file(s), 1 skipped: fail at baseline",
            )

        def run_red(self, spec):
            self.calls.append("RED")
            return PhaseResult(passed=False, output="1 failed")

        def run_green(self, spec, escalate=False):
            self.calls.append("GREEN")
            return PhaseResult(passed=True, output="1 passed")

        def run_refactor(self, spec):
            self.calls.append("REFACTOR")
            return PhaseResult(passed=True, output="1 passed")

        def token_usage(self):
            return []

    class Planner:
        def __init__(self, test_file, impl_file):
            self.test_file = test_file
            self.impl_file = impl_file
            self.recorded = []

        def next_increment_for_scenario(
            self, *, requirement, cycle_number, scenario, gherkin_context,
            test_file, impl_file,
        ):
            return TestIncrement(
                test_name="test_add",
                description=requirement,
                test_file=test_file,
                implementation_file=impl_file,
                scenario_context=gherkin_context,
            )

        def record_test_written(
            self, *, test_file, test_name, test_code, cycle_number
        ):
            self.recorded.append(
                {
                    "test_file": test_file,
                    "test_name": test_name,
                    "test_code": test_code,
                    "cycle_number": cycle_number,
                }
            )

    class EventLog:
        def __init__(self, shared, *, raises=False):
            self.shared = shared
            self.raises = raises
            self.events = []

        def emit(self, kind, *, scenario=None, cycle=None, phase=None, data=None):
            if kind == "guard_selection" and self.raises:
                raise RuntimeError("guard log unavailable")
            self.events.append(
                {
                    "kind": kind,
                    "scenario": scenario,
                    "cycle": cycle,
                    "phase": phase,
                    "data": data,
                }
            )
            self.shared.append(("emit", kind))

    class Progress:
        def __init__(self, shared):
            self.shared = shared

        def pre_build(self, result):
            self.shared.append(("pre_build", result.passed))

        def __getattr__(self, name):
            return lambda *args, **kwargs: None

    def run_case(root, *, with_log, select=True, raises=False):
        test_file = root / "tests" / "test_add.py"
        impl_file = root / "src" / "add.py"
        test_file.parent.mkdir(parents=True, exist_ok=True)
        impl_file.parent.mkdir(parents=True, exist_ok=True)
        test_file.write_text(test_text)
        pod = Pod(select=select)
        planner = Planner(test_file, impl_file)
        shared = []
        log = EventLog(shared, raises=raises) if with_log else None
        runner = IterativeTDDRunner(pod, planner, progress=Progress(shared))
        runner.event_log = log
        result = runner.run(
            "add two numbers",
            gherkin_context="Feature: Add\n",
            gherkin_scenarios=[scenario],
            test_file=test_file,
            impl_file=impl_file,
        )
        assert result.success
        assert len(result.cycles) == 1
        assert pod.calls == ["pre_build", "RED", "GREEN", "REFACTOR"]
        assert test_file.read_text() == test_text
        assert len(planner.recorded) == 1
        assert planner.recorded[0]["test_code"] == test_text
        return log, shared

    shared = []
    test_file = tmp_path / "selected" / "tests" / "test_add.py"
    impl_file = tmp_path / "selected" / "src" / "add.py"
    test_file.parent.mkdir(parents=True)
    impl_file.parent.mkdir(parents=True)
    test_file.write_text(test_text)
    pod = Pod()
    planner = Planner(test_file, impl_file)
    log = EventLog(shared)
    runner = IterativeTDDRunner(pod, planner, progress=Progress(shared))
    runner.event_log = log
    result = runner.run(
        "add two numbers",
        gherkin_context="Feature: Add\n",
        gherkin_scenarios=[scenario],
        test_file=test_file,
        impl_file=impl_file,
    )
    assert result.success
    assert len(result.cycles) == 1
    assert pod.calls == ["pre_build", "RED", "GREEN", "REFACTOR"]
    assert len(planner.recorded) == 1
    assert planner.recorded[0]["test_code"] == test_text
    guard_events = [event for event in log.events if event["kind"] == "guard_selection"]
    assert len(guard_events) == 1
    assert guard_events[0] == {
        "kind": "guard_selection",
        "scenario": None,
        "cycle": None,
        "phase": None,
        "data": selection,
    }
    assert shared.index(("emit", "guard_selection")) < shared.index(("pre_build", True))

    no_log, _ = run_case(tmp_path / "no-log", with_log=False)
    assert no_log is None

    missing_log, _ = run_case(
        tmp_path / "missing-selection", with_log=True, select=False
    )
    assert not any(event["kind"] == "guard_selection" for event in missing_log.events)

    # The emitter raises before recording guard_selection; the cycle and test
    # recording must still complete.
    run_case(tmp_path / "raising-log", with_log=True, raises=True)
