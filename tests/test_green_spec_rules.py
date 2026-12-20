# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""features/green_spec_rules.feature: GREEN's prompts state the spec rules
the scenario is tagged with, whether or not the cognitive trace is on."""

import pytest

from acezero.agents.language_pod import PodSpec
from acezero.agents.worker_agent import WorkerAgent

_FEATURE = """# [R1] Totals are rounded to cents.
# [R2] Names match in the plural too: birth, births.

Feature: Records

  @rule-R2
  Scenario: Plural names match
    Given x
    Then y

  Scenario: Untagged
    Given x
    Then y
"""
_EXISTING = "def match(name):\n    return False\n"
_HEADING = "Spec rules this scenario must meet"


class _Client:
    def generate(self, prompt, temperature=0.0):
        raise AssertionError("no model call is expected")


def _prompts(tmp_path, *, trace, scenario):
    spec = PodSpec(
        feature_requirement="match names",
        test_file=tmp_path / "test_records.py",
        implementation_file=tmp_path / "records.py",
        cycle_number=1,
        gherkin_context=_FEATURE,
        scenario_name=scenario,
    )
    worker = WorkerAgent(_Client(), cognitive_trace=trace)
    return [
        worker._impl_prompt(spec, "", "", []),
        worker._patch_prompt(spec, _EXISTING, "", "", []),
        worker._multi_file_patch_prompt(spec, {"records.py": _EXISTING}, "", "", []),
    ]


def test_with_the_trace_off_greens_prompts_state_the_tagged_rules(tmp_path):
    for prompt in _prompts(tmp_path, trace=False, scenario="Plural names match"):
        assert f"{_HEADING} (from the spec's header; the test gives one example of each, " in prompt
        assert "the code must meet the rule, not just the example):\n" in prompt
        assert "[R2] Names match in the plural too: birth, births.\n" in prompt
        assert "[R1]" not in prompt
        assert "<cognitive_trace>" not in prompt


def test_with_the_trace_on_the_rules_are_stated_once_before_the_trace(tmp_path):
    for prompt in _prompts(tmp_path, trace=True, scenario="Plural names match"):
        assert prompt.count(_HEADING) == 1
        assert prompt.index(_HEADING) < prompt.index("<cognitive_trace>")
        assert 'own <requirement rule="ID"> with exactly these ids: R2.' in prompt


@pytest.mark.parametrize("trace", [False, True])
def test_an_untagged_scenario_gets_no_rules_section(tmp_path, trace):
    for prompt in _prompts(tmp_path, trace=trace, scenario="Untagged"):
        assert _HEADING not in prompt
