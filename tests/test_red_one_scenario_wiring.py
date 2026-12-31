# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""features/red_one_scenario.feature, glue: RED and the planner see only the
cycle's scenario and aren't told its test must fail, and the build log keeps
what the planner asked for."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from acezero.agents.incremental_planner import IncrementalPlanner
from acezero.agents.iterative_tdd_runner import IterativeTDDRunner
from acezero.agents.language_pod import PodSpec
from acezero.agents.typescript_worker_agent import TypeScriptWorkerAgent
from acezero.agents.worker_agent import WorkerAgent

_FEATURE = (
    "# Rules:\n#   [R1] add(a, b) returns the sum.\n\nFeature: Sums\n\n"
    "  Scenario: Two numbers\n    Then add(1, 2) is 3\n\n"
    "  Scenario: Zero\n    Then add(0, 2) is 2\n"
)


def _prompt(worker, tmp_path, scenario):
    return worker(MagicMock())._test_prompt(PodSpec(
        feature_requirement="add", test_file=tmp_path / "test_add.py",
        implementation_file=tmp_path / "add.py", cycle_number=1,
        scenario_name=scenario, gherkin_context=_FEATURE,
    ), "")


@pytest.mark.parametrize("worker", [WorkerAgent, TypeScriptWorkerAgent])
def test_red_sees_the_rules_and_only_its_own_scenario(worker, tmp_path):
    prompt = _prompt(worker, tmp_path, "Two numbers")

    assert "Acceptance criteria (Gherkin — this scenario only; use its exact values):" in prompt
    assert "[R1] add(a, b) returns the sum." in prompt and "add(1, 2) is 3" in prompt
    assert "Scenario: Zero" not in prompt
    assert "Test this scenario and no other." in prompt and "FAIL" not in prompt


@pytest.mark.parametrize("worker", [WorkerAgent, TypeScriptWorkerAgent])
@pytest.mark.parametrize("scenario", [None, "Missing"])
def test_red_sees_the_whole_file_when_the_scenario_is_not_known(worker, scenario, tmp_path):
    prompt = _prompt(worker, tmp_path, scenario)

    assert "(Gherkin — use exact values from relevant scenarios):" in prompt
    assert _FEATURE in prompt


def test_the_planner_sees_only_the_scenario_and_is_not_told_to_fail(tmp_path):
    llm = MagicMock()
    llm.generate.return_value = {"content": "test_a | adds | tests/test_add.py | src/add.py"}

    IncrementalPlanner(llm, tmp_path, tmp_path).next_increment_for_scenario(
        "Sums", 1, {"name": "Zero", "steps": ["Then add(0, 2) is 2"]}, _FEATURE,
    )

    prompt = llm.generate.call_args.args[0]
    assert "The feature file, with only this scenario:" in prompt
    assert "[R1] add(a, b) returns the sum." in prompt and "Scenario: Two numbers" not in prompt
    assert "2. Test this scenario and no other" in prompt and "FAIL" not in prompt


def _runner(event_log):
    runner = IterativeTDDRunner.__new__(IterativeTDDRunner)
    runner.event_log = event_log
    return runner


def test_the_build_log_keeps_what_the_planner_asked_for():
    log = MagicMock()

    _runner(log)._emit_test_planned(SimpleNamespace(test_name="test_a", description="adds"), "Zero", 2)

    log.emit.assert_called_once_with(
        "test_planned", scenario="Zero", cycle=2, data={"test_name": "test_a", "description": "adds"},
    )


def test_a_failing_or_missing_log_does_not_stop_the_build():
    log = MagicMock()
    log.emit.side_effect = OSError("disk full")
    increment = SimpleNamespace(test_name="test_a", description="adds")

    _runner(log)._emit_test_planned(increment, "Zero", 2)
    _runner(None)._emit_test_planned(increment, "Zero", 2)
