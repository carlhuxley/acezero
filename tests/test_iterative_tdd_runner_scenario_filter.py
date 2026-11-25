# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import argparse
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from acezero.agents.gherkin_feature_bridge import ScenarioSpec
from acezero.agents.incremental_planner import TestIncrement
from acezero.agents.iterative_tdd_runner import IterativeResult, IterativeTDDRunner
from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.cli.main import _build_parser, cmd_tdd


def _tdd_args(project_dir: Path, feature_path: Path, *flags: str) -> argparse.Namespace:
    """Args exactly as `ace tdd` parses them, so cmd_tdd sees real types."""
    return _build_parser().parse_args(
        ["tdd", "--project", str(project_dir), "--feature", str(feature_path), "--no-learn", *flags]
    )

class _SucceedingPod:
    """Stub pod whose RED fails meaningfully and GREEN/REFACTOR pass."""

    def __init__(self) -> None:
        self.red_specs: list[PodSpec] = []

    def run_red(self, spec: PodSpec) -> PhaseResult:
        self.red_specs.append(spec)
        return PhaseResult(
            passed=False,
            output="E   AssertionError: assert 1 == 2\n1 failed",
        )

    def run_green(self, spec: PodSpec, **kwargs) -> PhaseResult:
        return PhaseResult(passed=True, output="1 passed")

    def run_refactor(self, spec: PodSpec) -> PhaseResult:
        return PhaseResult(passed=True, output="1 passed")

    def token_usage(self) -> list:
        return []


class _RecordingScenarioPlanner:
    """Stub planner recording (scenario.name, cycle_number) per request."""

    def __init__(self, test_file: Path, impl_file: Path) -> None:
        self.test_file = test_file
        self.impl_file = impl_file
        self.calls: list[tuple[str, int]] = []

    def next_increment_for_scenario(
        self,
        requirement,
        cycle_number,
        scenario,
        gherkin_context,
        *,
        test_file=None,
        impl_file=None,
    ):
        self.calls.append((scenario.name, cycle_number))
        slug = scenario.name.lower()
        return TestIncrement(
            test_name=f"test_scenario_{slug}_behaviour_{cycle_number}",
            description=f"Scenario {scenario.name}: " + " ".join(scenario.steps),
            test_file=test_file or self.test_file,
            implementation_file=impl_file or self.impl_file,
            scenario_context=scenario.name,
        )

    def next_increment(self, *args, **kwargs):
        raise AssertionError("gherkin-driven run must not call next_increment")

    def record_test_written(self, test_file, test_name, test_code, cycle_number) -> None:
        return None


def test_run_with_only_scenarios_none_plans_every_scenario_in_file_order(tmp_path: Path) -> None:
    test_file = tmp_path / "tests" / "test_widget.py"
    impl_file = tmp_path / "src" / "widget.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    impl_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("")
    impl_file.write_text("")

    scenario_a = ScenarioSpec(
        name="A",
        steps=["Given an empty widget", "When I add one gear", "Then it has 1 gear"],
    )
    scenario_b = ScenarioSpec(
        name="B",
        steps=["Given a painted widget", "When I strip the paint", "Then it is bare metal"],
    )
    scenario_c = ScenarioSpec(
        name="C",
        steps=["Given a frozen widget", "When I heat it to 90 degrees", "Then it thaws"],
    )
    gherkin_context = (
        "Feature: Widget\n"
        "  Scenario: A\n"
        "    Given an empty widget\n    When I add one gear\n    Then it has 1 gear\n"
        "  Scenario: B\n"
        "    Given a painted widget\n    When I strip the paint\n    Then it is bare metal\n"
        "  Scenario: C\n"
        "    Given a frozen widget\n    When I heat it to 90 degrees\n    Then it thaws\n"
    )

    pod = _SucceedingPod()
    planner = _RecordingScenarioPlanner(test_file, impl_file)
    runner = IterativeTDDRunner(pod=pod, planner=planner)

    runner.run(
        "Widget behaviour",
        gherkin_context=gherkin_context,
        gherkin_scenarios=[scenario_a, scenario_b, scenario_c],
        test_file=test_file,
        impl_file=impl_file,
        only_scenarios=None,
    )

    assert len(planner.calls) == 3
    assert planner.calls == [("A", 1), ("B", 2), ("C", 3)]


def test_run_with_only_scenarios_filter_keeps_file_position_as_cycle_number(
    tmp_path: Path,
) -> None:
    test_file = tmp_path / "tests" / "test_gadget.py"
    impl_file = tmp_path / "src" / "gadget.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    impl_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("")
    impl_file.write_text("")

    scenario_a = ScenarioSpec(
        name="A",
        steps=["Given a new gadget", "When I press the red button", "Then it beeps once"],
    )
    scenario_b = ScenarioSpec(
        name="B",
        steps=["Given a charged gadget", "When I drain the battery", "Then it powers off"],
    )
    scenario_c = ScenarioSpec(
        name="C",
        steps=["Given a locked gadget", "When I enter code 4321", "Then it unlocks"],
    )
    gherkin_context = (
        "Feature: Gadget\n"
        "  Scenario: A\n"
        "    Given a new gadget\n    When I press the red button\n    Then it beeps once\n"
        "  Scenario: B\n"
        "    Given a charged gadget\n    When I drain the battery\n    Then it powers off\n"
        "  Scenario: C\n"
        "    Given a locked gadget\n    When I enter code 4321\n    Then it unlocks\n"
    )

    pod = _SucceedingPod()
    planner = _RecordingScenarioPlanner(test_file, impl_file)
    runner = IterativeTDDRunner(pod=pod, planner=planner)

    runner.run(
        "Gadget behaviour",
        gherkin_context=gherkin_context,
        gherkin_scenarios=[scenario_a, scenario_b, scenario_c],
        test_file=test_file,
        impl_file=impl_file,
        only_scenarios={"C", "A"},
    )

    assert len(planner.calls) == 2
    assert planner.calls == [("A", 1), ("C", 3)]
    assert "B" not in [name for name, _cycle in planner.calls]


def test_run_from_feature_passes_only_scenarios_through(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "src").mkdir()
    feature = tmp_path / "gadget.feature"
    feature.write_text(
        "Feature: Gadget\n"
        "  Scenario: A\n    Given a new gadget\n    Then it beeps once\n"
        "  Scenario: B\n    Given a charged gadget\n    Then it powers off\n"
        "  Scenario: C\n    Given a locked gadget\n    Then it unlocks\n"
    )
    planner = _RecordingScenarioPlanner(tmp_path / "tests" / "test_gadget.py", tmp_path / "src" / "gadget.py")
    planner._test_dir = tmp_path / "tests"
    planner._src_dir = tmp_path / "src"
    runner = IterativeTDDRunner(pod=_SucceedingPod(), planner=planner)

    result = runner.run_from_feature(feature, only_scenarios=["B"])

    assert planner.calls == [("B", 2)]
    assert set(result.scenario_outcomes) == {"B"}

def test_run_with_unknown_scenario_name_raises_value_error_before_any_cycle(
    tmp_path: Path,
) -> None:
    test_file = tmp_path / "tests" / "test_lamp.py"
    impl_file = tmp_path / "src" / "lamp.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    impl_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("")
    impl_file.write_text("")

    scenario_a = ScenarioSpec(
        name="A",
        steps=["Given an unplugged lamp", "When I plug it in", "Then it stays dark"],
    )
    scenario_b = ScenarioSpec(
        name="B",
        steps=["Given a plugged lamp", "When I flip the switch", "Then it glows"],
    )
    scenario_c = ScenarioSpec(
        name="C",
        steps=["Given a glowing lamp", "When the bulb burns out", "Then it goes dark"],
    )
    gherkin_context = (
        "Feature: Lamp\n"
        "  Scenario: A\n"
        "    Given an unplugged lamp\n    When I plug it in\n    Then it stays dark\n"
        "  Scenario: B\n"
        "    Given a plugged lamp\n    When I flip the switch\n    Then it glows\n"
        "  Scenario: C\n"
        "    Given a glowing lamp\n    When the bulb burns out\n    Then it goes dark\n"
    )

    pod = _SucceedingPod()
    planner = _RecordingScenarioPlanner(test_file, impl_file)
    runner = IterativeTDDRunner(pod=pod, planner=planner)

    with pytest.raises(ValueError) as exc_info:
        runner.run(
            "Lamp behaviour",
            gherkin_context=gherkin_context,
            gherkin_scenarios=[scenario_a, scenario_b, scenario_c],
            test_file=test_file,
            impl_file=impl_file,
            only_scenarios={"A", "Z"},
        )

    message = str(exc_info.value)
    assert "Z" in message
    assert "A" in message
    assert "B" in message
    assert "C" in message
    assert planner.calls == []
    assert pod.red_specs == []


class _GreenFailsForScenarioBPod(_SucceedingPod):
    """Stub pod: RED fails with an AssertionError; GREEN fails only for scenario "B"."""

    def __init__(self) -> None:
        super().__init__()
        self.green_scenario_names: list[str | None] = []

    def run_green(self, spec: PodSpec, **kwargs) -> PhaseResult:
        self.green_scenario_names.append(spec.scenario_name)
        if spec.scenario_name == "B":
            return PhaseResult(
                passed=False,
                output="E   AssertionError: assert 'rusty' == 'bare'\n1 failed",
                error="still failing",
            )
        return PhaseResult(passed=True, output="1 passed")


class _PlannerRaisingForScenarioC(_RecordingScenarioPlanner):
    """Stub planner that records requests and raises RuntimeError for scenario "C"."""

    def next_increment_for_scenario(
        self,
        requirement,
        cycle_number,
        scenario,
        gherkin_context,
        *,
        test_file=None,
        impl_file=None,
    ):
        if scenario.name == "C":
            self.calls.append((scenario.name, cycle_number))
            raise RuntimeError("planner exploded for scenario C")
        return super().next_increment_for_scenario(
            requirement,
            cycle_number,
            scenario,
            gherkin_context,
            test_file=test_file,
            impl_file=impl_file,
        )


def test_run_records_scenario_outcomes_for_success_cycle_failure_and_planner_error(
    tmp_path: Path,
) -> None:
    test_file = tmp_path / "tests" / "test_kettle.py"
    impl_file = tmp_path / "src" / "kettle.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    impl_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("")
    impl_file.write_text("")

    scenario_a = ScenarioSpec(
        name="A",
        steps=["Given an empty kettle", "When I pour in 1 litre", "Then it holds 1 litre"],
    )
    scenario_b = ScenarioSpec(
        name="B",
        steps=["Given a cold kettle", "When I switch it on", "Then it reaches 100 degrees"],
    )
    scenario_c = ScenarioSpec(
        name="C",
        steps=["Given a boiling kettle", "When the water runs dry", "Then it cuts out"],
    )
    gherkin_context = (
        "Feature: Kettle\n"
        "  Scenario: A\n"
        "    Given an empty kettle\n    When I pour in 1 litre\n    Then it holds 1 litre\n"
        "  Scenario: B\n"
        "    Given a cold kettle\n    When I switch it on\n    Then it reaches 100 degrees\n"
        "  Scenario: C\n"
        "    Given a boiling kettle\n    When the water runs dry\n    Then it cuts out\n"
    )

    pod = _GreenFailsForScenarioBPod()
    planner = _PlannerRaisingForScenarioC(test_file, impl_file)
    runner = IterativeTDDRunner(pod=pod, planner=planner)

    result = runner.run(
        "Kettle behaviour",
        gherkin_context=gherkin_context,
        gherkin_scenarios=[scenario_a, scenario_b, scenario_c],
        test_file=test_file,
        impl_file=impl_file,
        only_scenarios=None,
    )

    assert len(planner.calls) == 3
    assert planner.calls == [("A", 1), ("B", 2), ("C", 3)]
    assert result.scenario_outcomes == {"A": True, "B": False, "C": False}
    assert list(result.scenario_outcomes) == ["A", "B", "C"]


def test_run_with_single_scenario_filter_records_only_that_scenarios_outcome(
    tmp_path: Path,
) -> None:
    test_file = tmp_path / "tests" / "test_toaster.py"
    impl_file = tmp_path / "src" / "toaster.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    impl_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("")
    impl_file.write_text("")

    scenario_a = ScenarioSpec(
        name="A",
        steps=["Given an empty toaster", "When I insert two slices", "Then it holds 2 slices"],
    )
    scenario_b = ScenarioSpec(
        name="B",
        steps=["Given a loaded toaster", "When I press the lever", "Then the slices brown"],
    )
    scenario_c = ScenarioSpec(
        name="C",
        steps=["Given a smoking toaster", "When the crumb tray overflows", "Then it trips the fuse"],
    )
    gherkin_context = (
        "Feature: Toaster\n"
        "  Scenario: A\n"
        "    Given an empty toaster\n    When I insert two slices\n    Then it holds 2 slices\n"
        "  Scenario: B\n"
        "    Given a loaded toaster\n    When I press the lever\n    Then the slices brown\n"
        "  Scenario: C\n"
        "    Given a smoking toaster\n    When the crumb tray overflows\n    Then it trips the fuse\n"
    )

    pod = _SucceedingPod()
    planner = _RecordingScenarioPlanner(test_file, impl_file)
    runner = IterativeTDDRunner(pod=pod, planner=planner)

    result = runner.run(
        "Toaster behaviour",
        gherkin_context=gherkin_context,
        gherkin_scenarios=[scenario_a, scenario_b, scenario_c],
        test_file=test_file,
        impl_file=impl_file,
        only_scenarios={"B"},
    )

    assert len(planner.calls) == 1
    assert planner.calls == [("B", 2)]
    assert result.scenario_outcomes == {"B": True}
    assert "A" not in result.scenario_outcomes
    assert "C" not in result.scenario_outcomes


def test_run_counts_same_steps_redundant_scenario_as_passed_without_planning_it(
    tmp_path: Path,
) -> None:
    test_file = tmp_path / "tests" / "test_jar.py"
    impl_file = tmp_path / "src" / "jar.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    impl_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("")
    impl_file.write_text("")

    shared_steps = [
        "Given an empty jar",
        "When I drop in 3 marbles",
        "Then it holds 3 marbles",
    ]
    scenario_a = ScenarioSpec(name="A", steps=list(shared_steps))
    scenario_b = ScenarioSpec(
        name="B",
        steps=["Given a full jar", "When I tip it over", "Then it is empty"],
    )
    scenario_c = ScenarioSpec(name="C", steps=list(shared_steps))
    gherkin_context = (
        "Feature: Jar\n"
        "  Scenario: A\n"
        "    Given an empty jar\n    When I drop in 3 marbles\n    Then it holds 3 marbles\n"
        "  Scenario: B\n"
        "    Given a full jar\n    When I tip it over\n    Then it is empty\n"
        "  Scenario: C\n"
        "    Given an empty jar\n    When I drop in 3 marbles\n    Then it holds 3 marbles\n"
    )

    pod = _SucceedingPod()
    planner = _RecordingScenarioPlanner(test_file, impl_file)
    runner = IterativeTDDRunner(pod=pod, planner=planner)

    result = runner.run(
        "Jar behaviour",
        gherkin_context=gherkin_context,
        gherkin_scenarios=[scenario_a, scenario_b, scenario_c],
        test_file=test_file,
        impl_file=impl_file,
        only_scenarios=None,
    )

    assert len(planner.calls) == 2
    assert planner.calls == [("A", 1), ("B", 2)]
    assert "C" in result.scenario_outcomes
    assert result.scenario_outcomes["C"] is True


def test_cmd_tdd_writes_run_record_with_scenario_statuses_and_relative_feature_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_dir = tmp_path / "proj"
    features_dir = project_dir / "features"
    features_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "src").mkdir(parents=True, exist_ok=True)
    (project_dir / "tests").mkdir(parents=True, exist_ok=True)

    stem = "thermostat"
    feature_path = features_dir / f"{stem}.feature"
    feature_path.write_text(
        "Feature: Thermostat\n"
        "\n"
        "  Scenario: A\n"
        "    Given a thermostat set to 18 degrees\n"
        "    When I raise it by 2\n"
        "    Then it reads 20 degrees\n"
        "\n"
        "  Scenario: B\n"
        "    Given a thermostat set to 20 degrees\n"
        "    When I lower it by 5\n"
        "    Then it reads 15 degrees\n"
        "\n"
        "  Scenario: C\n"
        "    Given a thermostat in eco mode\n"
        "    When I switch eco mode off\n"
        "    Then it reads 21 degrees\n"
    )

    test_path = project_dir / "tests" / f"test_{stem}.py"
    impl_path = project_dir / "src" / f"{stem}.py"

    handle = MagicMock()
    handle.build_from_feature.return_value = IterativeResult(
        complete=True,
        iterations=3,
        scenario_outcomes={"A": True, "B": False, "C": True},
    )
    handle.file_paths_for.return_value = (test_path, impl_path)

    monkeypatch.chdir(project_dir)

    args = _tdd_args(project_dir, feature_path)

    with patch("acezero.cli.factory.build_agent", return_value=handle):
        cmd_tdd(args)

    record_path = project_dir / ".ace" / "runs" / f"{stem}.json"
    assert record_path.exists()

    text = record_path.read_text()
    record = json.loads(text)
    assert record == {
        "feature": f"features/{stem}.feature",
        "scenarios": {"A": "passed", "B": "failed", "C": "passed"},
    }
    assert text == json.dumps(record, indent=2, sort_keys=True) + "\n"


def test_cmd_tdd_partial_scenario_run_merges_into_existing_run_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_dir = tmp_path / "proj"
    features_dir = project_dir / "features"
    features_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "src").mkdir(parents=True, exist_ok=True)
    (project_dir / "tests").mkdir(parents=True, exist_ok=True)

    stem = "thermostat"
    feature_path = features_dir / f"{stem}.feature"
    feature_path.write_text(
        "Feature: Thermostat\n"
        "\n"
        "  Scenario: A\n"
        "    Given a thermostat set to 18 degrees\n"
        "    When I raise it by 2\n"
        "    Then it reads 20 degrees\n"
        "\n"
        "  Scenario: B\n"
        "    Given a thermostat set to 20 degrees\n"
        "    When I lower it by 5\n"
        "    Then it reads 15 degrees\n"
        "\n"
        "  Scenario: C\n"
        "    Given a thermostat in eco mode\n"
        "    When I switch eco mode off\n"
        "    Then it reads 21 degrees\n"
    )

    runs_dir = project_dir / ".ace" / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    record_path = runs_dir / f"{stem}.json"
    record_path.write_text(
        json.dumps(
            {
                "feature": f"features/{stem}.feature",
                "scenarios": {"A": "passed", "B": "failed", "C": "passed"},
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )

    test_path = project_dir / "tests" / f"test_{stem}.py"
    impl_path = project_dir / "src" / f"{stem}.py"

    handle = MagicMock()
    handle.build_from_feature.return_value = IterativeResult(
        complete=True,
        iterations=1,
        scenario_outcomes={"B": True},
    )
    handle.file_paths_for.return_value = (test_path, impl_path)

    monkeypatch.chdir(project_dir)

    args = _tdd_args(project_dir, feature_path, "--scenario", "B")

    with patch("acezero.cli.factory.build_agent", return_value=handle):
        cmd_tdd(args)

    assert record_path.exists()
    record = json.loads(record_path.read_text())
    assert record["scenarios"] == {"A": "passed", "B": "passed", "C": "passed"}
    assert list(record["scenarios"]) == ["A", "B", "C"]


def test_cmd_tdd_skip_passed_builds_only_failed_and_new_scenarios_ignoring_stale_record_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_dir = tmp_path / "proj"
    features_dir = project_dir / "features"
    features_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "src").mkdir(parents=True, exist_ok=True)
    (project_dir / "tests").mkdir(parents=True, exist_ok=True)

    stem = "thermostat"
    feature_path = features_dir / f"{stem}.feature"
    feature_path.write_text(
        "Feature: Thermostat\n"
        "\n"
        "  Scenario: A\n"
        "    Given a thermostat set to 18 degrees\n"
        "    When I raise it by 2\n"
        "    Then it reads 20 degrees\n"
        "\n"
        "  Scenario: B\n"
        "    Given a thermostat set to 20 degrees\n"
        "    When I lower it by 5\n"
        "    Then it reads 15 degrees\n"
        "\n"
        "  Scenario: C\n"
        "    Given a thermostat in eco mode\n"
        "    When I switch eco mode off\n"
        "    Then it reads 21 degrees\n"
    )

    runs_dir = project_dir / ".ace" / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    record_path = runs_dir / f"{stem}.json"
    record_path.write_text(
        json.dumps(
            {
                "feature": f"features/{stem}.feature",
                "scenarios": {"A": "passed", "B": "failed", "Old": "failed"},
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )

    test_path = project_dir / "tests" / f"test_{stem}.py"
    impl_path = project_dir / "src" / f"{stem}.py"

    handle = MagicMock()
    handle.build_from_feature.return_value = IterativeResult(
        complete=True,
        iterations=2,
        scenario_outcomes={"B": True, "C": True},
    )
    handle.file_paths_for.return_value = (test_path, impl_path)

    monkeypatch.chdir(project_dir)

    args = _tdd_args(project_dir, feature_path, "--skip-passed")

    with patch("acezero.cli.factory.build_agent", return_value=handle):
        cmd_tdd(args)

    assert handle.build_from_feature.call_count == 1
    call_kwargs = handle.build_from_feature.call_args.kwargs
    assert "only_scenarios" in call_kwargs
    assert call_kwargs["only_scenarios"] is not None
    selected = set(call_kwargs["only_scenarios"])
    assert selected == {"B", "C"}
    assert "A" not in selected
    assert "Old" not in selected


def test_cmd_tdd_skip_passed_without_any_run_record_passes_only_scenarios_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_dir = tmp_path / "proj"
    features_dir = project_dir / "features"
    features_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "src").mkdir(parents=True, exist_ok=True)
    (project_dir / "tests").mkdir(parents=True, exist_ok=True)

    stem = "thermostat"
    feature_path = features_dir / f"{stem}.feature"
    feature_path.write_text(
        "Feature: Thermostat\n"
        "\n"
        "  Scenario: A\n"
        "    Given a thermostat set to 18 degrees\n"
        "    When I raise it by 2\n"
        "    Then it reads 20 degrees\n"
        "\n"
        "  Scenario: B\n"
        "    Given a thermostat set to 20 degrees\n"
        "    When I lower it by 5\n"
        "    Then it reads 15 degrees\n"
        "\n"
        "  Scenario: C\n"
        "    Given a thermostat in eco mode\n"
        "    When I switch eco mode off\n"
        "    Then it reads 21 degrees\n"
    )

    runs_dir = project_dir / ".ace" / "runs"
    assert not runs_dir.exists()
    assert not (runs_dir / f"{stem}.json").exists()

    test_path = project_dir / "tests" / f"test_{stem}.py"
    impl_path = project_dir / "src" / f"{stem}.py"

    handle = MagicMock()
    handle.build_from_feature.return_value = IterativeResult(
        complete=True,
        iterations=3,
        scenario_outcomes={"A": True, "B": True, "C": True},
    )
    handle.file_paths_for.return_value = (test_path, impl_path)

    monkeypatch.chdir(project_dir)

    args = _tdd_args(project_dir, feature_path, "--skip-passed")

    with patch("acezero.cli.factory.build_agent", return_value=handle) as build_agent_mock:
        cmd_tdd(args)

    assert build_agent_mock.call_count == 1
    assert handle.build_from_feature.call_count == 1
    only_scenarios = handle.build_from_feature.call_args.kwargs.get("only_scenarios")
    assert only_scenarios != ["A", "B", "C"]
    assert only_scenarios is None


def test_cmd_tdd_skip_passed_all_recorded_passed_prints_nothing_to_run_and_skips_build_agent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project_dir = tmp_path / "proj"
    features_dir = project_dir / "features"
    features_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "src").mkdir(parents=True, exist_ok=True)
    (project_dir / "tests").mkdir(parents=True, exist_ok=True)

    stem = "thermostat"
    feature_path = features_dir / f"{stem}.feature"
    feature_path.write_text(
        "Feature: Thermostat\n"
        "\n"
        "  Scenario: A\n"
        "    Given a thermostat set to 18 degrees\n"
        "    When I raise it by 2\n"
        "    Then it reads 20 degrees\n"
        "\n"
        "  Scenario: B\n"
        "    Given a thermostat set to 20 degrees\n"
        "    When I lower it by 5\n"
        "    Then it reads 15 degrees\n"
        "\n"
        "  Scenario: C\n"
        "    Given a thermostat in eco mode\n"
        "    When I switch eco mode off\n"
        "    Then it reads 21 degrees\n"
    )

    runs_dir = project_dir / ".ace" / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    record_path = runs_dir / f"{stem}.json"
    record_path.write_text(
        json.dumps(
            {
                "feature": f"features/{stem}.feature",
                "scenarios": {"A": "passed", "B": "passed", "C": "passed"},
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )

    monkeypatch.chdir(project_dir)

    args = _tdd_args(project_dir, feature_path, "--skip-passed")

    build_agent_mock = MagicMock()
    with patch("acezero.cli.factory.build_agent", build_agent_mock):
        exit_code = cmd_tdd(args)

    captured = capsys.readouterr()
    assert "Nothing to run: all 3 scenario(s) passed last run" in captured.out
    assert "already passed" not in captured.out
    assert build_agent_mock.call_count == 0
    assert build_agent_mock.return_value.build_from_feature.call_count == 0
    assert exit_code == 0


def test_cmd_tdd_repeated_scenario_flags_forward_exactly_named_scenarios_not_skip_passed_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_dir = tmp_path / "proj"
    features_dir = project_dir / "features"
    features_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "src").mkdir(parents=True, exist_ok=True)
    (project_dir / "tests").mkdir(parents=True, exist_ok=True)

    stem = "thermostat"
    feature_path = features_dir / f"{stem}.feature"
    feature_path.write_text(
        "Feature: Thermostat\n"
        "\n"
        "  Scenario: A\n"
        "    Given a thermostat set to 18 degrees\n"
        "    When I raise it by 2\n"
        "    Then it reads 20 degrees\n"
        "\n"
        "  Scenario: B\n"
        "    Given a thermostat set to 20 degrees\n"
        "    When I lower it by 5\n"
        "    Then it reads 15 degrees\n"
        "\n"
        "  Scenario: C\n"
        "    Given a thermostat in eco mode\n"
        "    When I switch eco mode off\n"
        "    Then it reads 21 degrees\n"
    )

    # A record where every scenario failed: a --skip-passed fallback would
    # select "B" too, so only a real --scenario pass-through yields {"A", "C"}.
    runs_dir = project_dir / ".ace" / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    record_path = runs_dir / f"{stem}.json"
    record_path.write_text(json.dumps({"A": "failed", "B": "failed", "C": "failed"}))

    test_path = project_dir / "tests" / f"test_{stem}.py"
    impl_path = project_dir / "src" / f"{stem}.py"

    handle = MagicMock()
    handle.build_from_feature.return_value = IterativeResult(
        complete=True,
        iterations=2,
        scenario_outcomes={"A": True, "C": True},
    )
    handle.file_paths_for.return_value = (test_path, impl_path)

    monkeypatch.chdir(project_dir)

    args = _tdd_args(project_dir, feature_path, "--scenario", "A", "--scenario", "C")

    with patch("acezero.cli.factory.build_agent", return_value=handle) as build_agent_mock:
        exit_code = cmd_tdd(args)

    assert exit_code == 0
    assert build_agent_mock.call_count == 1
    assert handle.build_from_feature.call_count == 1
    only_scenarios = handle.build_from_feature.call_args.kwargs.get("only_scenarios")
    assert only_scenarios is not None
    assert len(only_scenarios) == 2
    assert set(only_scenarios) == {"A", "C"}
    assert "B" not in only_scenarios


def test_cmd_tdd_unknown_scenario_flag_returns_1_before_build_agent_and_writes_no_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project_dir = tmp_path / "proj"
    features_dir = project_dir / "features"
    features_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "src").mkdir(parents=True, exist_ok=True)
    (project_dir / "tests").mkdir(parents=True, exist_ok=True)

    stem = "thermostat"
    feature_path = features_dir / f"{stem}.feature"
    feature_path.write_text(
        "Feature: Thermostat\n"
        "\n"
        "  Scenario: A\n"
        "    Given a thermostat set to 18 degrees\n"
        "    When I raise it by 2\n"
        "    Then it reads 20 degrees\n"
        "\n"
        "  Scenario: B\n"
        "    Given a thermostat set to 20 degrees\n"
        "    When I lower it by 5\n"
        "    Then it reads 15 degrees\n"
        "\n"
        "  Scenario: C\n"
        "    Given a thermostat in eco mode\n"
        "    When I switch eco mode off\n"
        "    Then it reads 21 degrees\n"
    )

    runs_dir = project_dir / ".ace" / "runs"
    assert not runs_dir.exists()

    monkeypatch.chdir(project_dir)

    args = _tdd_args(project_dir, feature_path, "--scenario", "Z")

    build_agent_mock = MagicMock()
    with patch("acezero.cli.factory.build_agent", build_agent_mock):
        exit_code = cmd_tdd(args)

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "Z" in captured.err
    assert build_agent_mock.call_count == 0
    assert build_agent_mock.return_value.build_from_feature.call_count == 0
    assert not runs_dir.exists() or not any(
        path.is_file() for path in runs_dir.rglob("*")
    )


def test_cmd_tdd_rejects_scenario_combined_with_skip_passed_before_building_anything(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project_dir = tmp_path / "proj"
    features_dir = project_dir / "features"
    features_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "src").mkdir(parents=True, exist_ok=True)
    (project_dir / "tests").mkdir(parents=True, exist_ok=True)

    stem = "thermostat"
    feature_path = features_dir / f"{stem}.feature"
    feature_path.write_text(
        "Feature: Thermostat\n"
        "\n"
        "  Scenario: A\n"
        "    Given a thermostat set to 18 degrees\n"
        "    When I raise it by 2\n"
        "    Then it reads 20 degrees\n"
        "\n"
        "  Scenario: B\n"
        "    Given a thermostat set to 20 degrees\n"
        "    When I lower it by 5\n"
        "    Then it reads 15 degrees\n"
        "\n"
        "  Scenario: C\n"
        "    Given a thermostat in eco mode\n"
        "    When I switch eco mode off\n"
        "    Then it reads 21 degrees\n"
    )

    runs_dir = project_dir / ".ace" / "runs"
    assert not runs_dir.exists()

    monkeypatch.chdir(project_dir)

    # "A" is a valid scenario name, so only the flag combination itself can
    # cause the rejection (not the unknown-name check).
    args = _tdd_args(project_dir, feature_path, "--scenario", "A", "--skip-passed")

    build_agent_mock = MagicMock()
    with patch("acezero.cli.factory.build_agent", build_agent_mock):
        exit_code = cmd_tdd(args)

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "--scenario" in captured.err
    assert "--skip-passed" in captured.err
    assert build_agent_mock.call_count == 0
    assert build_agent_mock.return_value.build_from_feature.call_count == 0
    assert not runs_dir.exists() or not any(
        path.is_file() for path in runs_dir.rglob("*")
    )


def test_cmd_tdd_magicmock_result_without_dict_scenario_outcomes_writes_no_run_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_dir = tmp_path / "proj"
    features_dir = project_dir / "features"
    features_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "src").mkdir(parents=True, exist_ok=True)
    (project_dir / "tests").mkdir(parents=True, exist_ok=True)

    stem = "thermostat"
    feature_path = features_dir / f"{stem}.feature"
    feature_path.write_text(
        "Feature: Thermostat\n"
        "\n"
        "  Scenario: A\n"
        "    Given a thermostat set to 18 degrees\n"
        "    When I raise it by 2\n"
        "    Then it reads 20 degrees\n"
        "\n"
        "  Scenario: B\n"
        "    Given a thermostat set to 20 degrees\n"
        "    When I lower it by 5\n"
        "    Then it reads 15 degrees\n"
        "\n"
        "  Scenario: C\n"
        "    Given a thermostat in eco mode\n"
        "    When I switch eco mode off\n"
        "    Then it reads 21 degrees\n"
    )

    runs_dir = project_dir / ".ace" / "runs"
    assert not runs_dir.exists()

    test_path = project_dir / "tests" / f"test_{stem}.py"
    impl_path = project_dir / "src" / f"{stem}.py"

    result = MagicMock()
    assert not isinstance(result.scenario_outcomes, dict)

    handle = MagicMock()
    handle.build_from_feature.return_value = result
    handle.file_paths_for.return_value = (test_path, impl_path)

    monkeypatch.chdir(project_dir)

    args = _tdd_args(project_dir, feature_path)

    with patch("acezero.cli.factory.build_agent", return_value=handle) as build_agent_mock:
        cmd_tdd(args)

    assert build_agent_mock.call_count == 1
    assert handle.build_from_feature.call_count == 1
    # The build snapshot (commit_delta.feature) lands in .ace/runs/ too.
    assert not (runs_dir / f"{stem}.json").exists()
