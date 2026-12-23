# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Cognitive-trace glue (features/cognitive_trace.feature, "Hand-written after
the build"): WorkerAgent's GREEN prompts, PythonLanguagePod.run_green's
check_reply before anything is applied, the IMPLEMENTATION_GENERATED payload
and the .ace/config.yaml flag.

Hand-written: ACE's sandbox cannot import WorkerAgent, the pod, the audit
schemas or PlaybookManager. Real WorkerAgent and pod over a scripted LLM
client and a mocked orchestrator; no live LLM or podman.
"""
from unittest.mock import MagicMock

import pytest

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod
from acezero.agents.tdd_cycle_runner import TDDCycleRunner
from acezero.agents.worker_agent import WorkerAgent
from acezero.audit.schemas import AuditEventType
from acezero.cli.config import ProjectConfig
from acezero.cli.factory import build_agent
from acezero.playbook.manager import PlaybookManager
from acezero.storage.schemas import DeltaBullet
from acezero.utils.curated_rules import CURATED_TAG

_STRATEGIES = "strategies_and_hard_rules"
_EXISTING = "def add(a, b):\n    return 0\n"
_CODE = "def add(a, b):\n    return a + b"
_FENCE = f"```python\n{_CODE}\n```\n"
_PATCH = "<<<<<<< SEARCH\n    return 0\n=======\n    return a + b\n>>>>>>> REPLACE\n"


def _trace(rule_ids=()):
    rules = "".join(f'    <rule id="{rule_id}">keep the change small</rule>\n' for rule_id in rule_ids)
    return (
        "<cognitive_trace>\n"
        "  <spec_requirements><requirement>add returns the sum</requirement></spec_requirements>\n"
        "  <test_assertions><assertion>add(2, 3) == 5</assertion></test_assertions>\n"
        "  <gaps><gap>none: the test asserts every requirement</gap></gaps>\n"
        f"  <playbook_rules>\n{rules}  </playbook_rules>\n"
        "  <shapes>\n"
        '    <input name="a">an int</input>\n'
        "    <returns>an int</returns>\n"
        "    <edge_case>negative numbers</edge_case>\n"
        "  </shapes>\n"
        "</cognitive_trace>"
    )


class ScriptedClient:
    """Replies with `replies` in turn and records every prompt."""

    def __init__(self, *replies):
        self._replies = list(replies)
        self.prompts: list[str] = []

    def generate(self, prompt, temperature=0.0):
        self.prompts.append(prompt)
        return {"content": self._replies.pop(0), "prompt_tokens": 1, "completion_tokens": 1}


@pytest.fixture
def manager(tmp_path):
    pm = PlaybookManager(storage_path=str(tmp_path / "data" / "playbooks"))
    pm.get_or_create_playbook("pb1")
    return pm


def _curate(pm, content):
    (bullet,) = pm.apply_delta(
        "pb1", [DeltaBullet(section=_STRATEGIES, content=content, tags=[CURATED_TAG])]
    )
    return bullet.id


def _spec(tmp_path, *, existing=None, extra=()):
    (tmp_path / "tests").mkdir(exist_ok=True)
    (tmp_path / "src").mkdir(exist_ok=True)
    test_file = tmp_path / "tests" / "test_add.py"
    test_file.write_text("from add import add\n\ndef test_add():\n    assert add(2, 3) == 5\n")
    impl = tmp_path / "src" / "add.py"
    if existing is not None:
        impl.write_text(existing)
    return PodSpec(
        feature_requirement="add two numbers",
        test_file=test_file,
        implementation_file=impl,
        cycle_number=1,
        extra_target_files=list(extra),
    )


def _pod(tmp_path, client, *, trace=True, pm=None, patch=False):
    worker = WorkerAgent(client, playbook_manager=pm, playbook_id="pb1", cognitive_trace=trace)
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="1 passed")
    return PythonLanguagePod(worker, tmp_path, orchestrator, use_patch_mode=patch), orchestrator


# -- trace off: today's prompts and parsing ------------------------------------


def test_off_keeps_todays_prompt_and_reply(tmp_path):
    client = ScriptedClient(_FENCE)
    pod, orchestrator = _pod(tmp_path, client, trace=False)

    result = pod.run_green(_spec(tmp_path))

    assert result.passed is True
    assert result.cognitive_trace is None
    assert "cognitive_trace" not in client.prompts[0]
    assert client.prompts[0].endswith("Output only valid Python code.")
    assert (tmp_path / "src" / "add.py").read_text() == _CODE + "\n"


# -- trace on: prompts ----------------------------------------------------------


def test_green_prompts_require_the_trace_and_name_the_served_curated_ids(tmp_path, manager):
    first = _curate(manager, "Never branch on a literal copied from a test.")
    second = _curate(manager, "Call the existing helper instead of re-deriving its value.")
    worker = WorkerAgent(
        ScriptedClient(), playbook_manager=manager, playbook_id="pb1", cognitive_trace=True
    )
    spec = _spec(tmp_path)

    bullets = worker._get_bullets(spec.feature_requirement)
    prompts = [
        worker._impl_prompt(spec, "", "", bullets),
        worker._patch_prompt(spec, _EXISTING, "", "", bullets),
        worker._multi_file_patch_prompt(spec, {"add.py": _EXISTING}, "", "", bullets),
    ]

    assert worker.last_curated_ids == [first, second]
    for prompt in prompts:
        assert "COGNITIVE TRACE (required)" in prompt
        assert f"one <rule> each: {first}, {second}." in prompt
        assert "explicitly including every gap and playbook rule you listed" in prompt
        assert "Do not add, omit, or reorder sections" in prompt
        assert "<<<<<<< SEARCH block before the trace is rejected" in prompt
    assert "Output only valid Python code." not in prompts[0]


def test_with_no_curated_rules_the_prompt_says_to_leave_them_empty(tmp_path):
    worker = WorkerAgent(ScriptedClient(), cognitive_trace=True)
    spec = _spec(tmp_path)

    prompt = worker._impl_prompt(spec, "", "", worker._get_bullets(spec.feature_requirement))

    assert worker.last_curated_ids == []
    assert "No curated rules were given: leave <playbook_rules> empty." in prompt


def test_cgr3_curated_ids_are_the_served_bullets_tagged_curated():
    def served(bullet_id, tags):
        return MagicMock(bullet=MagicMock(id=bullet_id, content=f"rule {bullet_id}", tags=tags))

    service = MagicMock()
    service.get_guidance_for_implementation.return_value = MagicMock(
        apply=[served("ctx-1", [CURATED_TAG]), served("ctx-2", []), served("ctx-3", None)]
    )
    worker = WorkerAgent(ScriptedClient(), retrieval_service=service, cognitive_trace=True)

    worker._get_bullets("add two numbers")

    assert worker.last_retrieved_bullet_ids == ["ctx-1", "ctx-2", "ctx-3"]
    assert worker.last_curated_ids == ["ctx-1"]


# -- trace on: run_green ---------------------------------------------------------


def test_an_accepted_trace_is_removed_before_extraction_and_kept_on_the_result(tmp_path):
    trace = _trace()
    pod, orchestrator = _pod(tmp_path, ScriptedClient(f"Plan:\n{trace}\n{_FENCE}"))

    result = pod.run_green(_spec(tmp_path))

    assert result.passed is True
    assert result.cognitive_trace == trace
    assert (tmp_path / "src" / "add.py").read_text() == _CODE + "\n"


def test_a_reply_without_a_trace_is_rejected_before_anything_is_pulsed(tmp_path):
    pod, orchestrator = _pod(tmp_path, ScriptedClient(_FENCE))

    result = pod.run_green(_spec(tmp_path))

    assert result.passed is False
    assert result.error == "TRACE_INVALID: missing <cognitive_trace> block"
    orchestrator.pulse.assert_not_called()
    assert not (tmp_path / "src" / "add.py").exists()


def test_an_unacknowledged_curated_rule_passes_and_is_the_trace_gates_detail(tmp_path, manager):
    curated = _curate(manager, "Never branch on a literal copied from a test.")
    reply = f"{_trace()}\n{_FENCE}"
    pod, orchestrator = _pod(tmp_path, ScriptedClient(reply, reply), pm=manager)

    result = pod.run_green(_spec(tmp_path))

    assert result.passed is True
    trace_gate = next(gate for gate in pod.last_gates if gate["gate"] == "trace")
    assert trace_gate == {
        "gate": "trace", "passed": True, "detail": f"curated rule {curated} not acknowledged",
    }
    orchestrator.pulse.assert_called_once()


def test_all_errors_are_joined_into_the_failure(tmp_path):
    trace = _trace().replace("<returns>an int</returns>", "").replace(
        "<edge_case>negative numbers</edge_case>", ""
    )
    pod, _ = _pod(tmp_path, ScriptedClient(f"{trace}\n{_FENCE}"))

    result = pod.run_green(_spec(tmp_path))

    assert result.error == "TRACE_INVALID: no return shape; no edge cases"


def test_a_patch_reply_is_checked_before_it_is_parsed(tmp_path):
    trace = _trace()
    pod, orchestrator = _pod(
        tmp_path, ScriptedClient(_PATCH, f"{trace}\n{_PATCH}"), patch=True
    )
    spec = _spec(tmp_path, existing=_EXISTING)

    rejected = pod.run_green(spec)
    accepted = pod.run_green(spec)

    assert rejected.error == "TRACE_INVALID: missing <cognitive_trace> block"
    # A trace rejection is not a failed patch: it must not push the file
    # toward whole-file escalation.
    assert pod._patch_failure_counts.get(str(spec.implementation_file), 0) == 0
    assert accepted.passed is True
    assert accepted.cognitive_trace == trace
    assert (tmp_path / "src" / "add.py").read_text() == "def add(a, b):\n    return a + b\n"


def test_code_before_the_trace_is_rejected_in_patch_mode(tmp_path):
    pod, orchestrator = _pod(tmp_path, ScriptedClient(f"{_PATCH}{_trace()}"), patch=True)

    result = pod.run_green(_spec(tmp_path, existing=_EXISTING))

    assert result.error == "TRACE_INVALID: code appears before <cognitive_trace>"
    orchestrator.pulse.assert_not_called()


def test_a_multi_file_reply_is_checked_before_it_is_parsed(tmp_path):
    (tmp_path / "src").mkdir()
    helper = tmp_path / "src" / "helper.py"
    helper.write_text("X = 1\n")
    reply = f"### FILE: add.py\n{_PATCH}"
    pod, orchestrator = _pod(tmp_path, ScriptedClient(reply, f"{_trace()}\n{reply}"), patch=True)
    spec = _spec(tmp_path, existing=_EXISTING, extra=[helper])

    rejected = pod.run_green(spec)
    accepted = pod.run_green(spec)

    assert rejected.error == "TRACE_INVALID: missing <cognitive_trace> block"
    assert accepted.passed is True
    assert accepted.cognitive_trace == _trace()


# -- TDDCycleRunner: IMPLEMENTATION_GENERATED -------------------------------------


class GreenPod:
    def __init__(self, trace):
        self._trace = trace

    def run_red(self, spec):
        return PhaseResult(passed=False, output="test fails: no impl")

    def run_green(self, spec, escalate=False):
        return PhaseResult(passed=True, output="1 passed", cognitive_trace=self._trace)

    def run_refactor(self, spec):
        return PhaseResult(passed=True, output="1 passed")

    def token_usage(self):
        return []


def _implementation_payload(tmp_path, trace):
    audit = MagicMock()
    TDDCycleRunner(GreenPod(trace), audit_client=audit).run(_spec(tmp_path))
    (call,) = [
        c for c in audit.emit_simple.call_args_list
        if c.kwargs["event_type"] == AuditEventType.IMPLEMENTATION_GENERATED
    ]
    return call.kwargs["payload"]


def test_the_accepted_trace_goes_on_the_implementation_payload(tmp_path):
    payload = _implementation_payload(tmp_path, _trace())

    # Other keys (features/file_attribution.feature's "files", "test_id")
    # may join these; these keep their values.
    assert payload["file"] == str(tmp_path / "src" / "add.py")
    assert payload["cycle"] == 1
    assert payload["cognitive_trace"] == _trace()


def test_without_a_trace_the_payload_keeps_todays_shape(tmp_path):
    payload = _implementation_payload(tmp_path, None)

    assert payload["file"] == str(tmp_path / "src" / "add.py")
    assert payload["cycle"] == 1
    assert "cognitive_trace" not in payload


# -- config and factory -------------------------------------------------------------


def _load(tmp_path, yaml_text):
    (tmp_path / ".ace").mkdir()
    (tmp_path / ".ace" / "config.yaml").write_text(yaml_text)
    return ProjectConfig.load(tmp_path)


def test_cognitive_trace_is_off_by_default_and_loads_from_config(tmp_path):
    assert _load(tmp_path, "playbook_id: pb1\n").cognitive_trace is False
    (tmp_path / ".ace" / "config.yaml").write_text("cognitive_trace: true\n")
    assert ProjectConfig.load(tmp_path).cognitive_trace is True


@pytest.mark.parametrize("enabled", [False, True])
def test_build_agent_passes_the_flag_to_the_worker(tmp_path, enabled):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    config = ProjectConfig(
        project_root=tmp_path, test_dir=tmp_path / "tests", src_dir=tmp_path / "src",
        playbook_id="test-project", max_iterations=5, cognitive_trace=enabled,
    )

    assert build_agent(config).runner._pod._worker.cognitive_trace is enabled


def test_the_prompts_template_is_itself_a_well_formed_trace(tmp_path):
    from acezero.utils.cognitive_trace import parse_trace

    worker = WorkerAgent(ScriptedClient(), cognitive_trace=True)
    prompt = worker._impl_prompt(_spec(tmp_path), "", "", [])
    start = prompt.index("<cognitive_trace>")
    end = prompt.index("</cognitive_trace>") + len("</cognitive_trace>")

    assert parse_trace(prompt[start:end])["errors"] == []


# -- features/cognitive_trace_spec_rules.feature part 2: tagged spec rules ------

_RULED_FEATURE = """# Header.
#   [R1] Counts are ints;
#        a bool is not one.
#   [R2] Cost is None when nothing was priced.

Feature: Ruled

  @rule-R2 @rule-R1
  Scenario: Both rules
    Given x
    Then y

  Scenario: No rules
    Given x
    Then y
"""


def _ruled_spec(tmp_path, scenario):
    import dataclasses

    return dataclasses.replace(_spec(tmp_path), gherkin_context=_RULED_FEATURE, scenario_name=scenario)


def _ruled_trace(*rule_ids):
    requirements = "".join(f'<requirement rule="{r}">meets {r}</requirement>' for r in rule_ids)
    return _trace().replace(
        "<requirement>add returns the sum</requirement>",
        "<requirement>add returns the sum</requirement>" + requirements,
    )


def test_scenario_spec_rules_reads_the_tagged_rules_in_tag_order():
    from acezero.utils.rule_coverage import scenario_spec_rules

    assert scenario_spec_rules(_RULED_FEATURE, "Both rules") == [
        {"id": "R2", "text": "Cost is None when nothing was priced."},
        {"id": "R1", "text": "Counts are ints; a bool is not one."},
    ]
    assert scenario_spec_rules(_RULED_FEATURE, "No rules") == []
    assert scenario_spec_rules(_RULED_FEATURE, "Missing") == []
    assert scenario_spec_rules(None, "Both rules") == []
    assert scenario_spec_rules(_RULED_FEATURE, None) == []


def test_green_prompts_list_the_scenarios_spec_rules(tmp_path):
    worker = WorkerAgent(ScriptedClient(), cognitive_trace=True)
    spec = _ruled_spec(tmp_path, "Both rules")

    prompts = [
        worker._impl_prompt(spec, "", "", []),
        worker._patch_prompt(spec, _EXISTING, "", "", []),
        worker._multi_file_patch_prompt(spec, {"add.py": _EXISTING}, "", "", []),
    ]

    for prompt in prompts:
        assert "Spec rules this scenario must meet" in prompt
        assert "[R2] Cost is None when nothing was priced.\n" in prompt
        assert "[R1] Counts are ints; a bool is not one.\n" in prompt
        assert 'with exactly these ids: R2, R1.' in prompt
        assert '<requirement rule="RULE_ID">' in prompt


def test_without_tagged_rules_the_prompt_has_no_spec_rules_section(tmp_path):
    worker = WorkerAgent(ScriptedClient(), cognitive_trace=True)

    for spec in (_spec(tmp_path), _ruled_spec(tmp_path, "No rules")):
        prompt = worker._impl_prompt(spec, "", "", [])
        assert "Spec rules this scenario must meet" not in prompt
        assert 'rule="RULE_ID"' not in prompt


def test_the_template_with_spec_rules_is_still_a_well_formed_trace(tmp_path):
    from acezero.utils.cognitive_trace import parse_trace

    worker = WorkerAgent(ScriptedClient(), cognitive_trace=True)
    prompt = worker._impl_prompt(_ruled_spec(tmp_path, "Both rules"), "", "", [])
    start = prompt.index("<cognitive_trace>")
    end = prompt.index("</cognitive_trace>") + len("</cognitive_trace>")

    assert parse_trace(prompt[start:end])["errors"] == []


def test_a_trace_missing_a_tagged_rule_is_rejected_before_anything_is_pulsed(tmp_path):
    pod, orchestrator = _pod(tmp_path, ScriptedClient(f"{_ruled_trace('R2')}\n{_FENCE}"))

    result = pod.run_green(_ruled_spec(tmp_path, "Both rules"))

    assert result.passed is False
    assert result.error == "TRACE_INVALID: spec rule R1 not stated"
    orchestrator.pulse.assert_not_called()


def test_a_trace_stating_every_tagged_rule_is_accepted(tmp_path):
    pod, orchestrator = _pod(tmp_path, ScriptedClient(f"{_ruled_trace('R1', 'R2')}\n{_FENCE}"))

    result = pod.run_green(_ruled_spec(tmp_path, "Both rules"))

    assert result.passed is True
    assert (tmp_path / "src" / "add.py").read_text() == _CODE + "\n"


def test_an_untagged_scenario_is_checked_as_before(tmp_path):
    pod, _ = _pod(tmp_path, ScriptedClient(f"{_trace()}\n{_FENCE}"))

    assert pod.run_green(_ruled_spec(tmp_path, "No rules")).passed is True


_OUTLINE_FEATURE = """# [R1] Titles name a kind.
# [R2] Plain rule.

Feature: Kinds

  @rule-R1
  Scenario Outline: The title decides the kind
    When kind("<title>") is called
    Then the result is "<kind>"

    Examples:
      | title       | kind   |
      | Birth Index | birth  |
      | Deaths      | death  |

  @rule-R2
  Scenario: Literally named [example 1]
    Given x
"""


def test_an_outline_row_gets_its_outlines_rules():
    from acezero.utils.rule_coverage import scenario_spec_rules

    rule_1 = [{"id": "R1", "text": "Titles name a kind."}]
    assert scenario_spec_rules(_OUTLINE_FEATURE, "The title decides the kind [example 2]") == rule_1
    assert scenario_spec_rules(_OUTLINE_FEATURE, "The title decides the kind") == rule_1
    assert scenario_spec_rules(_OUTLINE_FEATURE, "The title decides the kind [example 2] again") == []
    assert scenario_spec_rules(_OUTLINE_FEATURE, "Literally named [example 1]") == [
        {"id": "R2", "text": "Plain rule."},
    ]


def test_green_prompt_for_an_outline_row_lists_its_rules(tmp_path):
    import dataclasses

    spec = dataclasses.replace(
        _spec(tmp_path), gherkin_context=_OUTLINE_FEATURE,
        scenario_name="The title decides the kind [example 1]",
    )
    prompt = WorkerAgent(ScriptedClient())._impl_prompt(spec, "", "", [])

    assert "Spec rules this scenario must meet" in prompt
    assert "[R1] Titles name a kind.\n" in prompt
