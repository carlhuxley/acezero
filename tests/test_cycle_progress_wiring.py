# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""features/cycle_progress.feature, part 2: IterativeTDDRunner reports each
cycle's start and end to its progress hook, and `ace tdd` prints them."""

from pathlib import Path
from unittest.mock import MagicMock, patch

from acezero.agents.gherkin_feature_bridge import ScenarioSpec
from acezero.agents.incremental_planner import TestIncrement
from acezero.agents.iterative_tdd_runner import IterativeTDDRunner
from acezero.agents.language_pod import PhaseResult
from acezero.agents.tdd_cycle_runner import CycleResult
from acezero.analytics.token_efficiency import TokenUsage
from acezero.cli.main import _TerminalProgress


class _Recorder:
    def __init__(self) -> None:
        self.events: list[tuple] = []

    def started(self, position, total, name):
        self.events.append(("started", position, total, name))

    def finished(self, outcome, *, seconds, cycle=None, detail=None):
        assert seconds >= 0
        self.events.append(("finished", outcome, detail))


def _cycle(*, success=True, already_satisfied=False, error=None, attempt_errors=()):
    phase = PhaseResult(passed=success, output="")
    return CycleResult(
        success=success,
        feature_requirement="r",
        red_result=PhaseResult(passed=False, output=""),
        green_result=phase,
        refactor_result=None,
        green_attempts=1,
        token_usage=[],
        error=error,
        already_satisfied=already_satisfied,
        attempt_errors=list(attempt_errors),
    )


class _Planner:
    """Plans every scenario, except those named in `unplannable`."""

    def __init__(self, tmp_path: Path, unplannable=()) -> None:
        self._tmp = tmp_path
        self._unplannable = set(unplannable)
        self._planned = 0

    def next_increment_for_scenario(self, requirement, cycle_number, scenario, gherkin_context, **_):
        if scenario.name in self._unplannable:
            raise RuntimeError("bad plan")
        return self._increment(f"test_{cycle_number}", scenario.name)

    def next_increment(self, requirement, cycle_number, **_):
        from acezero.agents.incremental_planner import COMPLETE

        self._planned += 1
        return COMPLETE if self._planned > 1 else self._increment("test_one", "Planned behaviour")

    def _increment(self, name, description):
        return TestIncrement(
            test_name=name,
            description=description,
            test_file=self._tmp / "tests" / "test_x.py",
            implementation_file=self._tmp / "src" / "x.py",
        )

    def record_test_written(self, **_):
        return None


def _runner(tmp_path, results, *, unplannable=()):
    progress = _Recorder()
    runner = IterativeTDDRunner(pod=MagicMock(), planner=_Planner(tmp_path, unplannable), progress=progress)
    cycle_runner = MagicMock()
    cycle_runner.run.side_effect = list(results)
    return runner, progress, patch.object(IterativeTDDRunner, "_cycle_runner", return_value=cycle_runner)


def _scenario(name, *steps):
    return ScenarioSpec(name=name, steps=list(steps or [f"Given {name}"]))


def test_each_scenario_is_reported_as_it_starts_and_ends(tmp_path):
    results = [
        _cycle(),
        _cycle(already_satisfied=True),
        _cycle(success=False, error="GREEN phase failed", attempt_errors=[{"type": "TEST_FAILED", "message": "x"}]),
    ]
    runner, progress, patched = _runner(tmp_path, results)
    with patched:
        runner.run("req", gherkin_scenarios=[_scenario("A"), _scenario("B"), _scenario("C")])
    assert progress.events == [
        ("started", 1, 3, "A"),
        ("finished", "passed", None),
        ("started", 2, 3, "B"),
        ("finished", "already satisfied", None),
        ("started", 3, 3, "C"),
        ("finished", "failed", "GREEN phase failed (TEST_FAILED)"),
    ]


def test_skipped_and_unplannable_scenarios_are_reported(tmp_path):
    runner, progress, patched = _runner(tmp_path, [_cycle()], unplannable={"C"})
    scenarios = [_scenario("A", "Given x"), _scenario("B", "And x"), _scenario("C")]
    with patched:
        runner.run("req", gherkin_scenarios=scenarios)
    assert progress.events == [
        ("started", 1, 3, "A"),
        ("finished", "passed", None),
        ("started", 2, 3, "B"),
        ("finished", "skipped", "Pre-check: same steps as scenario 'A'"),
        ("started", 3, 3, "C"),
        ("finished", "failed", "could not plan a test for this scenario"),
    ]


def test_selected_scenarios_are_counted_among_themselves(tmp_path):
    runner, progress, patched = _runner(tmp_path, [_cycle()])
    with patched:
        runner.run("req", gherkin_scenarios=[_scenario("A"), _scenario("B")], only_scenarios=["B"])
    assert progress.events == [("started", 1, 1, "B"), ("finished", "passed", None)]


def test_planner_driven_cycles_have_no_total(tmp_path):
    runner, progress, patched = _runner(tmp_path, [_cycle()])
    with patched:
        runner.run("req")
    assert progress.events == [("started", 1, None, "Planned behaviour"), ("finished", "passed", None)]


def test_no_progress_hook_reports_nothing(tmp_path):
    runner = IterativeTDDRunner(pod=MagicMock(), planner=_Planner(tmp_path))
    cycle_runner = MagicMock()
    cycle_runner.run.return_value = _cycle()
    with patch.object(IterativeTDDRunner, "_cycle_runner", return_value=cycle_runner):
        result = runner.run("req", gherkin_scenarios=[_scenario("A")])
    assert result.success


def test_terminal_progress_prints_the_cycle_lines(capsys):
    cycle = _cycle()
    cycle.token_usage = [
        TokenUsage(1, 100, 20, llm_calls=3, priced_calls=3, cost_usd=0.00214),
    ]
    printer = _TerminalProgress()
    printer.started(1, 2, "Lowercases")
    printer.finished("passed", seconds=26.6, cycle=cycle)
    printer.finished("failed", seconds=0.2, detail="could not plan a test for this scenario")
    assert capsys.readouterr().out.splitlines() == [
        "  [1/2] Lowercases",
        "        passed in 27s · 1 GREEN attempt · $0.0021",
        "        failed in 0s — could not plan a test for this scenario",
    ]


def test_a_test_failure_shows_its_first_assertion(tmp_path):
    """features/pytest_failure_digest.feature, part 2: the progress detail
    names the first E line of the last attempt's digest."""
    digest = "test_strips (tests/test_x.py:9)\nE   AssertionError: assert 1 == 2\n1 failed in 0.01s"
    failed = _cycle(
        success=False,
        error="GREEN phase failed",
        attempt_errors=[{"type": "TRACE_INVALID", "message": "x"}, {"type": "TEST_FAILED", "message": digest}],
    )
    runner, progress, patched = _runner(tmp_path, [failed])
    with patched:
        runner.run("req", gherkin_scenarios=[_scenario("A")])
    assert progress.events[-1] == (
        "finished", "failed", "GREEN phase failed (TEST_FAILED: AssertionError: assert 1 == 2)",
    )
