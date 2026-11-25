# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for SimulationPod (LanguagePod implementation backed by a PyBullet
test oracle instead of a CLI test runner).

The scenario and oracle are faked here so these tests run fast and without
pybullet installed -- see tests/test_simulation_oracle.py for real-physics
coverage against the concrete PegInHoleScenario/TrajectoryFollowingScenario.
"""
from unittest.mock import MagicMock

from acezero.agents.language_pod import LanguagePod, PodSpec
from acezero.agents.simulation_invariants import MetricBound
from acezero.agents.simulation_oracle import SimulationEnvironmentError
from acezero.agents.simulation_pod import SimulationPod, _environment_error_message, _sanitize_error
from acezero.agents.simulation_runner import SimulationTelemetry


def make_telemetry(success=True, **overrides):
    fields = {
        "success": success,
        "steps_taken": 120,
        "violated": False,
        "violated_metric": None,
        "stalled": not success,
        "phase": "converged" if success else "stalled",
        "peak_metrics": {"force": 1.0},
        "final_metrics": {"error": 0.0001},
        "metric_traces": {"force": [0.0, 1.0], "error": [1.0, 0.0001]},
        "failure_reason": None if success else "stalled: exhausted steps",
    }
    fields.update(overrides)
    return SimulationTelemetry(**fields)


def make_scenario():
    scenario = MagicMock()
    scenario.null_action_source.return_value = "def compute_action(observation):\n    return {}\n"
    scenario.default_invariants.return_value = [MetricBound("error", "<=", 0.001, "final", within_steps=500)]
    scenario.controller_contract.return_value = "Write compute_action(observation) -> dict."
    return scenario


def make_llm_client(content="def compute_action(observation):\n    return {'vx': 0.0, 'vy': 0.0, 'vz': -0.01}\n", tokens_used=80):
    client = MagicMock()
    client.generate.return_value = {
        "content": content,
        "tokens_used": tokens_used,
        "latency_ms": 10,
        "model": "gpt-4o",
    }
    return client


def make_pod(tmp_path, oracle=None, llm_client=None, scenario=None, playbook_manager=None, retrieval_service=None,
             team_id=None, project_id=None):
    return SimulationPod(
        llm_client=llm_client or make_llm_client(),
        project_root=tmp_path,
        scenario=scenario or make_scenario(),
        oracle=oracle or MagicMock(),
        playbook_manager=playbook_manager,
        retrieval_service=retrieval_service,
        team_id=team_id,
        project_id=project_id,
    )


def spec(tmp_path, cycle=1, gherkin_context=None, error_output=""):
    return PodSpec(
        feature_requirement="Track a target without violating limits",
        test_file=tmp_path / "scenario.json",
        implementation_file=tmp_path / "controller.py",
        cycle_number=cycle,
        gherkin_context=gherkin_context,
        error_output=error_output,
    )


# ---------------------------------------------------------------------------
# Protocol conformance
# ---------------------------------------------------------------------------

class TestProtocolConformance:
    def test_isinstance_language_pod(self, tmp_path):
        pod = make_pod(tmp_path)
        assert isinstance(pod, LanguagePod)

    def test_has_all_required_methods(self, tmp_path):
        pod = make_pod(tmp_path)
        assert callable(pod.run_red)
        assert callable(pod.run_green)
        assert callable(pod.run_refactor)
        assert callable(pod.token_usage)


# ---------------------------------------------------------------------------
# run_red
# ---------------------------------------------------------------------------

class TestRunRed:
    def test_red_fails_against_null_controller(self, tmp_path):
        scenario = make_scenario()
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=False)
        pod = make_pod(tmp_path, oracle=oracle, scenario=scenario)

        result = pod.run_red(spec(tmp_path))

        assert result.passed is False
        assert oracle.run.call_args.args[0] == scenario.null_action_source.return_value

    def test_red_writes_invariants_to_test_file(self, tmp_path):
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=False)
        pod = make_pod(tmp_path, oracle=oracle)

        s = spec(tmp_path)
        pod.run_red(s)

        assert s.test_file.exists()
        assert '"metric"' in s.test_file.read_text()

    def test_red_flags_unexpected_success_as_error(self, tmp_path):
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=True)
        pod = make_pod(tmp_path, oracle=oracle)

        result = pod.run_red(spec(tmp_path))

        assert result.passed is True
        assert result.error is not None

    def test_red_surfaces_environment_error(self, tmp_path):
        oracle = MagicMock()
        oracle.run.side_effect = SimulationEnvironmentError("pybullet not installed")
        pod = make_pod(tmp_path, oracle=oracle)

        result = pod.run_red(spec(tmp_path))

        assert result.passed is False
        assert "SimulationEnvironment" in result.error

    def test_red_uses_extracted_invariants_when_gherkin_declares_them(self, tmp_path):
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=False)
        pod = make_pod(tmp_path, oracle=oracle)

        gherkin = "Then the peak force must never exceed 9.0"
        pod.run_red(spec(tmp_path, gherkin_context=gherkin))

        used_invariants = oracle.run.call_args.args[1]
        assert used_invariants == [MetricBound("peak_force", "<=", 9.0, "instantaneous")]

    def test_red_falls_back_to_scenario_defaults_when_gherkin_declares_nothing(self, tmp_path):
        scenario = make_scenario()
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=False)
        pod = make_pod(tmp_path, oracle=oracle, scenario=scenario)

        pod.run_red(spec(tmp_path, gherkin_context="no thresholds here"))

        used_invariants = oracle.run.call_args.args[1]
        assert used_invariants == scenario.default_invariants.return_value


# ---------------------------------------------------------------------------
# run_green
# ---------------------------------------------------------------------------

class TestRunGreen:
    def test_green_passes_and_commits_controller(self, tmp_path):
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=True)
        pod = make_pod(tmp_path, oracle=oracle)

        s = spec(tmp_path)
        result = pod.run_green(s)

        assert result.passed is True
        assert s.implementation_file.exists()
        assert "compute_action" in s.implementation_file.read_text()

    def test_green_failure_does_not_commit(self, tmp_path):
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=False)
        pod = make_pod(tmp_path, oracle=oracle)

        s = spec(tmp_path)
        result = pod.run_green(s)

        assert result.passed is False
        assert not s.implementation_file.exists()
        assert result.error == "stalled: exhausted steps"

    def test_green_rejects_forbidden_imports(self, tmp_path):
        llm_client = make_llm_client(content="import os\ndef compute_action(observation):\n    os.system('x')\n    return {'vx':0,'vy':0,'vz':0}\n")
        oracle = MagicMock()
        pod = make_pod(tmp_path, oracle=oracle, llm_client=llm_client)

        result = pod.run_green(spec(tmp_path))

        assert result.passed is False
        assert "ForbiddenImport" in result.error
        oracle.run.assert_not_called()

    def test_green_extracts_code_from_markdown_fence(self, tmp_path):
        fenced = "Here is the controller:\n```python\ndef compute_action(observation):\n    return {'vx': 0.0, 'vy': 0.0, 'vz': -0.01}\n```"
        llm_client = make_llm_client(content=fenced)
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=True)
        pod = make_pod(tmp_path, oracle=oracle, llm_client=llm_client)

        s = spec(tmp_path)
        pod.run_green(s)

        committed = s.implementation_file.read_text()
        assert "```" not in committed
        assert "def compute_action" in committed

    def test_green_surfaces_environment_error(self, tmp_path):
        oracle = MagicMock()
        oracle.run.side_effect = SimulationEnvironmentError("timed out")
        pod = make_pod(tmp_path, oracle=oracle)

        result = pod.run_green(spec(tmp_path))

        assert result.passed is False
        assert "SimulationEnvironment" in result.error

    def test_green_passes_previous_error_feedback_into_prompt(self, tmp_path):
        llm_client = make_llm_client()
        original_generate = llm_client.generate  # the pod's UsageMeter replaces llm_client.generate itself
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=True)
        pod = make_pod(tmp_path, oracle=oracle, llm_client=llm_client)

        pod.run_green(spec(tmp_path, error_output="violated:force peak too high"))

        prompt = original_generate.call_args.args[0]
        assert "violated:force peak too high" in prompt

    def test_green_prompt_includes_scenarios_controller_contract(self, tmp_path):
        llm_client = make_llm_client()
        original_generate = llm_client.generate
        scenario = make_scenario()
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=True)
        pod = make_pod(tmp_path, oracle=oracle, llm_client=llm_client, scenario=scenario)

        pod.run_green(spec(tmp_path))

        prompt = original_generate.call_args.args[0]
        assert scenario.controller_contract.return_value in prompt


# ---------------------------------------------------------------------------
# Playbook bullet injection -- mirrors GoLanguagePod's _get_go_bullets():
# without this, a Curator-written bullet from a previous cycle's learning
# has no way back into synthesis.
# ---------------------------------------------------------------------------

class TestPlaybookBullets:
    def test_no_playbook_manager_means_no_bullets_section(self, tmp_path):
        llm_client = make_llm_client()
        original_generate = llm_client.generate
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=True)
        pod = make_pod(tmp_path, oracle=oracle, llm_client=llm_client, playbook_manager=None)

        pod.run_green(spec(tmp_path))

        prompt = original_generate.call_args.args[0]
        assert "Learned guidance" not in prompt

    def test_bullets_from_relevant_sections_are_included(self, tmp_path):
        playbook_manager = MagicMock()
        playbook_manager.get_bullets_with_ids.side_effect = lambda section: {
            "strategies_and_hard_rules": [("b1", "retreat fully before repositioning")],
            "domain_knowledge": [("b2", "static friction clamps sub-threshold velocity commands")],
            "troubleshooting": [],
        }[section]
        llm_client = make_llm_client()
        original_generate = llm_client.generate
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=True)
        pod = make_pod(tmp_path, oracle=oracle, llm_client=llm_client, playbook_manager=playbook_manager)

        pod.run_green(spec(tmp_path))

        prompt = original_generate.call_args.args[0]
        assert "Learned guidance from previous cycles:" in prompt
        assert "retreat fully before repositioning" in prompt
        assert "static friction clamps sub-threshold velocity commands" in prompt

    def test_playbook_lookup_failure_does_not_break_synthesis(self, tmp_path):
        playbook_manager = MagicMock()
        playbook_manager.get_bullets_with_ids.side_effect = RuntimeError("playbook unavailable")
        llm_client = make_llm_client()
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=True)
        pod = make_pod(tmp_path, oracle=oracle, llm_client=llm_client, playbook_manager=playbook_manager)

        result = pod.run_green(spec(tmp_path))

        assert result.passed is True

    def test_attaches_retrieved_bullet_ids_to_result(self, tmp_path):
        playbook_manager = MagicMock()
        playbook_manager.get_bullets_with_ids.side_effect = lambda section: {
            "strategies_and_hard_rules": [("b1", "retreat fully before repositioning")],
            "domain_knowledge": [],
            "troubleshooting": [],
        }[section]
        llm_client = make_llm_client()
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=True)
        pod = make_pod(tmp_path, oracle=oracle, llm_client=llm_client, playbook_manager=playbook_manager)

        result = pod.run_green(spec(tmp_path))

        assert result.retrieved_bullet_ids == ["b1"]

    def test_retrieved_bullet_ids_empty_when_no_playbook(self, tmp_path):
        llm_client = make_llm_client()
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=True)
        pod = make_pod(tmp_path, oracle=oracle, llm_client=llm_client, playbook_manager=None)

        result = pod.run_green(spec(tmp_path))

        assert result.retrieved_bullet_ids == []

    def test_refactor_prompt_also_includes_bullets(self, tmp_path):
        playbook_manager = MagicMock()
        playbook_manager.get_bullets_with_ids.side_effect = lambda section: (
            [("b1", "keep search speed above the friction threshold")] if section == "domain_knowledge" else []
        )
        llm_client = make_llm_client(content="def compute_action(observation):\n    return {'vx': 0.0, 'vy': 0.0, 'vz': -0.01}\n")
        original_generate = llm_client.generate
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=True)
        pod = make_pod(tmp_path, oracle=oracle, llm_client=llm_client, playbook_manager=playbook_manager)

        s = spec(tmp_path)
        s.implementation_file.write_text("def compute_action(observation):\n    return {'vx': 0.0, 'vy': 0.0, 'vz': 0.0}\n")
        pod.run_refactor(s)

        prompt = original_generate.call_args.args[0]
        assert "keep search speed above the friction threshold" in prompt

    def test_retrieval_service_present_uses_its_apply_list_not_the_full_playbook(self, tmp_path):
        # acezero#66: a configured retrieval_service (CGR3) takes
        # priority over the unconditional multi-section dump, even when a
        # playbook_manager is ALSO set.
        from acezero.retrieval.schemas import KnowledgeResponse, RankedBullet
        from acezero.storage.schemas import Bullet

        applied_bullet = Bullet(
            id="ctx-001", section="domain_knowledge", content="keep search speed above the friction threshold",
            created_at="2026-01-01T00:00:00", tags=[],
        )
        response = KnowledgeResponse(
            apply=[RankedBullet(bullet=applied_bullet, semantic_score=0.9, context_score=0.8, combined_score=0.85)],
        )
        service = MagicMock()
        service.get_guidance_for_implementation.return_value = response
        playbook_manager = MagicMock()
        playbook_manager.get_bullets_with_ids.return_value = [("ctx-999", "irrelevant bullet from the full dump")]
        llm_client = make_llm_client()
        original_generate = llm_client.generate
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=True)
        pod = make_pod(tmp_path, oracle=oracle, llm_client=llm_client, playbook_manager=playbook_manager, retrieval_service=service)

        result = pod.run_green(spec(tmp_path))

        assert result.retrieved_bullet_ids == ["ctx-001"]
        prompt = original_generate.call_args.args[0]
        assert "keep search speed above the friction threshold" in prompt
        assert "irrelevant bullet from the full dump" not in prompt
        playbook_manager.get_bullets_with_ids.assert_not_called()

    def test_retrieval_service_passes_the_feature_requirement_as_the_query(self, tmp_path):
        from acezero.retrieval.schemas import KnowledgeResponse

        service = MagicMock()
        service.get_guidance_for_implementation.return_value = KnowledgeResponse()
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=True)
        pod = make_pod(tmp_path, oracle=oracle, retrieval_service=service)

        pod.run_green(spec(tmp_path))

        service.get_guidance_for_implementation.assert_called_once()
        args, kwargs = service.get_guidance_for_implementation.call_args
        assert args[0] == "Track a target without violating limits"

    def test_retrieval_service_receives_a_populated_retrieval_context(self, tmp_path):
        # acezero#66 gap 2: context=None meant CGR3's team/tech_stack/
        # project scoring dimensions never had anything real to score against.
        from acezero.retrieval.schemas import KnowledgeResponse, RetrievalContext

        service = MagicMock()
        service.get_guidance_for_implementation.return_value = KnowledgeResponse()
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=True)
        pod = make_pod(tmp_path, oracle=oracle, retrieval_service=service, team_id="robotics", project_id="peg-insert")

        pod.run_green(spec(tmp_path))

        _, kwargs = service.get_guidance_for_implementation.call_args
        context = kwargs["context"]
        assert isinstance(context, RetrievalContext)
        assert context.team_id == "robotics"
        assert context.project_id == "peg-insert"
        assert context.project_path == str(tmp_path)
        assert context.tech_stack == {"language": "python", "testing": "pybullet-oracle"}

    def test_retrieval_service_empty_apply_is_a_real_answer_not_a_fallback_trigger(self, tmp_path):
        # Unlike Go/TypeScript there's no universal-defaults fallback for
        # SimulationPod (none existed before this change either), so an
        # empty CGR3 result stays empty.
        from acezero.retrieval.schemas import KnowledgeResponse

        service = MagicMock()
        service.get_guidance_for_implementation.return_value = KnowledgeResponse(apply=[])
        playbook_manager = MagicMock()
        playbook_manager.get_bullets_with_ids.return_value = [("ctx-999", "should not be used")]
        llm_client = make_llm_client()
        original_generate = llm_client.generate
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=True)
        pod = make_pod(tmp_path, oracle=oracle, llm_client=llm_client, playbook_manager=playbook_manager, retrieval_service=service)

        result = pod.run_green(spec(tmp_path))

        assert result.retrieved_bullet_ids == []
        prompt = original_generate.call_args.args[0]
        assert "should not be used" not in prompt
        playbook_manager.get_bullets_with_ids.assert_not_called()

    def test_retrieval_service_failure_falls_back_to_the_full_playbook_dump(self, tmp_path):
        service = MagicMock()
        service.get_guidance_for_implementation.side_effect = RuntimeError("embedding service down")
        playbook_manager = MagicMock()
        playbook_manager.get_bullets_with_ids.side_effect = lambda section: (
            [("ctx-1", "fallback bullet")] if section == "strategies_and_hard_rules" else []
        )
        llm_client = make_llm_client()
        original_generate = llm_client.generate
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=True)
        pod = make_pod(tmp_path, oracle=oracle, llm_client=llm_client, playbook_manager=playbook_manager, retrieval_service=service)

        result = pod.run_green(spec(tmp_path))

        assert result.retrieved_bullet_ids == ["ctx-1"]
        prompt = original_generate.call_args.args[0]
        assert "fallback bullet" in prompt

    def test_no_retrieval_service_configured_uses_the_full_playbook_dump_unchanged(self, tmp_path):
        playbook_manager = MagicMock()
        playbook_manager.get_bullets_with_ids.side_effect = lambda section: (
            [("ctx-1", "the old behavior")] if section == "strategies_and_hard_rules" else []
        )
        llm_client = make_llm_client()
        original_generate = llm_client.generate
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=True)
        pod = make_pod(tmp_path, oracle=oracle, llm_client=llm_client, playbook_manager=playbook_manager)

        pod.run_green(spec(tmp_path))

        prompt = original_generate.call_args.args[0]
        assert "the old behavior" in prompt


# ---------------------------------------------------------------------------
# run_refactor
# ---------------------------------------------------------------------------

class TestRunRefactor:
    def test_refactor_commits_when_still_passing(self, tmp_path):
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=True)
        llm_client = make_llm_client(content="def compute_action(observation):\n    return {'vx': 0.0, 'vy': 0.0, 'vz': -0.02}\n")
        pod = make_pod(tmp_path, oracle=oracle, llm_client=llm_client)

        s = spec(tmp_path)
        s.implementation_file.write_text("def compute_action(observation):\n    return {'vx': 0.0, 'vy': 0.0, 'vz': -0.01}\n")

        result = pod.run_refactor(s)

        assert result.passed is True
        assert "-0.02" in s.implementation_file.read_text()

    def test_refactor_does_not_clobber_working_controller_on_failure(self, tmp_path):
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=False)
        llm_client = make_llm_client(content="def compute_action(observation):\n    return {'vx': 0.0, 'vy': 0.0, 'vz': -0.02}\n")
        pod = make_pod(tmp_path, oracle=oracle, llm_client=llm_client)

        s = spec(tmp_path)
        original = "def compute_action(observation):\n    return {'vx': 0.0, 'vy': 0.0, 'vz': -0.01}\n"
        s.implementation_file.write_text(original)

        result = pod.run_refactor(s)

        assert result.passed is False
        assert s.implementation_file.read_text() == original


# ---------------------------------------------------------------------------
# token_usage
# ---------------------------------------------------------------------------

class TestTokenUsage:
    def test_records_usage_per_cycle(self, tmp_path):
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=False)
        llm_client = make_llm_client(tokens_used=250)
        pod = make_pod(tmp_path, oracle=oracle, llm_client=llm_client)

        pod.run_green(spec(tmp_path, cycle=1))
        pod.run_green(spec(tmp_path, cycle=2))

        usage = pod.token_usage()
        assert [u.cycle_number for u in usage] == [1, 2]
        assert usage[0].input_tokens == 250

    def test_run_red_does_not_consume_llm_tokens(self, tmp_path):
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=False)
        llm_client = make_llm_client(tokens_used=250)
        original_generate = llm_client.generate  # the pod's UsageMeter replaces llm_client.generate itself
        pod = make_pod(tmp_path, oracle=oracle, llm_client=llm_client)

        pod.run_red(spec(tmp_path))

        assert pod.token_usage()[0].input_tokens == 0
        original_generate.assert_not_called()


# ---------------------------------------------------------------------------
# Attempt archiving -- a failed attempt's code must not be lost, since
# commit_to_disk only ever writes the winning controller.
# ---------------------------------------------------------------------------

class TestAttemptArchiving:
    def test_failed_green_attempt_is_archived(self, tmp_path):
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=False)
        llm_client = make_llm_client(content="def compute_action(observation):\n    return {'vx': 0.0, 'vy': 0.0, 'vz': -0.02}\n")
        pod = make_pod(tmp_path, oracle=oracle, llm_client=llm_client)

        s = spec(tmp_path)
        pod.run_green(s)

        attempts_dir = s.implementation_file.parent / "attempts"
        archived = list(attempts_dir.glob("*.py"))
        assert len(archived) == 1
        assert "def compute_action" in archived[0].read_text()
        assert not s.implementation_file.exists()  # failed attempts never overwrite the winner slot

    def test_successive_attempts_get_distinct_archive_files(self, tmp_path):
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=False)
        pod = make_pod(tmp_path, oracle=oracle)

        s = spec(tmp_path)
        pod.run_green(s)
        pod.run_green(s)

        attempts_dir = s.implementation_file.parent / "attempts"
        assert len(list(attempts_dir.glob("*.py"))) == 2

    def test_forbidden_import_is_still_archived(self, tmp_path):
        llm_client = make_llm_client(content="import os\ndef compute_action(observation):\n    os.system('x')\n    return {'vx':0,'vy':0,'vz':0}\n")
        oracle = MagicMock()
        pod = make_pod(tmp_path, oracle=oracle, llm_client=llm_client)

        s = spec(tmp_path)
        pod.run_green(s)

        attempts_dir = s.implementation_file.parent / "attempts"
        archived = list(attempts_dir.glob("*.py"))
        assert len(archived) == 1
        assert "import os" in archived[0].read_text()


# ---------------------------------------------------------------------------
# Telemetry persistence -- a sibling .json next to each archived .py, so a
# past attempt's outcome can be inspected after the fact (`ace view`).
# ---------------------------------------------------------------------------

class TestTelemetryArchiving:
    def test_passing_attempt_writes_a_sibling_telemetry_json(self, tmp_path):
        import json

        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=True)
        pod = make_pod(tmp_path, oracle=oracle)

        s = spec(tmp_path)
        pod.run_green(s)

        attempts_dir = s.implementation_file.parent / "attempts"
        py_files = list(attempts_dir.glob("*.py"))
        json_files = list(attempts_dir.glob("*.json"))
        assert len(json_files) == 1
        assert py_files[0].stem == json_files[0].stem

        payload = json.loads(json_files[0].read_text())
        assert payload["telemetry"]["success"] is True
        assert payload["invariants"] == [
            {"metric": "error", "operator": "<=", "threshold": 0.001, "scope": "final", "within_steps": 500}
        ]

    def test_failing_attempt_also_writes_telemetry_json(self, tmp_path):
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=False)
        pod = make_pod(tmp_path, oracle=oracle)

        pod.run_green(spec(tmp_path))

        attempts_dir = tmp_path / "attempts"
        assert len(list(attempts_dir.glob("*.json"))) == 1

    def test_forbidden_import_writes_no_telemetry_json(self, tmp_path):
        llm_client = make_llm_client(content="import os\ndef compute_action(observation):\n    os.system('x')\n    return {}\n")
        pod = make_pod(tmp_path, oracle=MagicMock(), llm_client=llm_client)

        pod.run_green(spec(tmp_path))

        attempts_dir = tmp_path / "attempts"
        assert list(attempts_dir.glob("*.json")) == []

    def test_environment_error_writes_no_telemetry_json(self, tmp_path):
        oracle = MagicMock()
        oracle.run.side_effect = SimulationEnvironmentError("boom")
        pod = make_pod(tmp_path, oracle=oracle)

        pod.run_green(spec(tmp_path))

        attempts_dir = tmp_path / "attempts"
        assert list(attempts_dir.glob("*.json")) == []

    def test_telemetry_summary_round_trips_through_summarize_telemetry(self, tmp_path):
        from acezero.agents.simulation_runner import summarize_telemetry

        oracle = MagicMock()
        telemetry = make_telemetry(success=True)
        oracle.run.return_value = telemetry
        pod = make_pod(tmp_path, oracle=oracle)

        s = spec(tmp_path)
        result = pod.run_green(s)

        invariants = make_scenario().default_invariants()
        assert result.output == summarize_telemetry(telemetry, invariants)


# ---------------------------------------------------------------------------
# Stagnation escalation -- breaks a temperature-0 retry loop stuck
# reproducing the identical diagnosis (and therefore identical code) forever.
# ---------------------------------------------------------------------------

class TestStagnationNote:
    def test_no_note_on_first_failure(self, tmp_path):
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=False)
        pod = make_pod(tmp_path, oracle=oracle)

        result = pod.run_green(spec(tmp_path, cycle=1))

        assert "exact outcome also occurred" not in result.output

    def test_note_appears_when_same_cycle_repeats_identical_failure(self, tmp_path):
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=False)
        pod = make_pod(tmp_path, oracle=oracle)

        first = pod.run_green(spec(tmp_path, cycle=1))
        second = pod.run_green(spec(tmp_path, cycle=1))

        assert "exact outcome also occurred" not in first.output
        assert "exact outcome also occurred" in second.output

    def test_no_note_when_failure_changes(self, tmp_path):
        oracle = MagicMock()
        pod = make_pod(tmp_path, oracle=oracle)

        oracle.run.return_value = make_telemetry(success=False, final_metrics={"error": 0.5})
        pod.run_green(spec(tmp_path, cycle=1))

        oracle.run.return_value = make_telemetry(success=False, final_metrics={"error": 0.05})
        second = pod.run_green(spec(tmp_path, cycle=1))

        assert "exact outcome also occurred" not in second.output

    def test_different_cycles_do_not_share_stagnation_state(self, tmp_path):
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=False)
        pod = make_pod(tmp_path, oracle=oracle)

        pod.run_green(spec(tmp_path, cycle=1))
        result = pod.run_green(spec(tmp_path, cycle=2))

        assert "exact outcome also occurred" not in result.output

    def test_no_note_on_success(self, tmp_path):
        oracle = MagicMock()
        oracle.run.return_value = make_telemetry(success=True)
        pod = make_pod(tmp_path, oracle=oracle)

        result = pod.run_green(spec(tmp_path, cycle=1))

        assert "exact outcome also occurred" not in result.output


# ---------------------------------------------------------------------------
# _sanitize_error -- caps what a raw llm_client exception contributes to
# PhaseResult.error, so a timeout's verbose message (which can itself embed
# an entire previous prompt) can't compound across GREEN retries.
# ---------------------------------------------------------------------------

class TestSanitizeError:
    def test_short_message_passes_through_unchanged(self):
        assert _sanitize_error(RuntimeError("boom")) == "boom"

    def test_long_message_is_truncated_to_its_tail(self):
        long_message = "x" * 1000 + "timed out after 300 seconds"
        result = _sanitize_error(RuntimeError(long_message))
        assert len(result) <= 310
        assert result.endswith("timed out after 300 seconds")

    def test_generic_exception_does_not_compound_across_retries(self, tmp_path):
        """A raised exception's error must not blow past _MAX_ERROR_LEN even
        when the message itself embeds an entire previous prompt (the actual
        failure mode this guards against)."""
        huge_prompt = "Learned guidance from previous cycles:\n" + ("- bullet\n" * 500)
        llm_client = make_llm_client()
        llm_client.generate.side_effect = RuntimeError(f"Command [...] {huge_prompt} timed out after 300 seconds")
        oracle = MagicMock()
        pod = make_pod(tmp_path, oracle=oracle, llm_client=llm_client)

        result = pod.run_green(spec(tmp_path))

        assert result.passed is False
        assert len(result.error) <= 310
        assert result.error.endswith("timed out after 300 seconds")


# ---------------------------------------------------------------------------
# _environment_error_message -- a bandit "Security gate:" finding must reach
# TDDCycleRunner's _is_abort() prefix check unprefixed by the ordinary
# "SimulationEnvironment: " wrap every other environment failure gets.
# ---------------------------------------------------------------------------

class TestEnvironmentErrorMessage:
    def test_ordinary_environment_error_gets_prefixed(self):
        result = _environment_error_message(SimulationEnvironmentError("pybullet not installed"))
        assert result == "SimulationEnvironment: pybullet not installed"

    def test_security_gate_error_is_not_double_prefixed(self):
        exc = SimulationEnvironmentError("Security gate: HIGH=1 MEDIUM=0 LOW=0")
        result = _environment_error_message(exc)
        assert result == "Security gate: HIGH=1 MEDIUM=0 LOW=0"
        assert not result.startswith("SimulationEnvironment:")

    def test_run_green_propagates_security_gate_prefix_for_abort_detection(self, tmp_path):
        """This is what actually matters end-to-end: TDDCycleRunner's
        _is_abort() checks result.error.startswith("Security gate:") to
        decide whether to abort without retrying -- a double-prefixed
        message would silently defeat that and waste retries on a security
        finding that will never pass."""
        oracle = MagicMock()
        oracle.run.side_effect = SimulationEnvironmentError("Security gate: HIGH=1 MEDIUM=0 LOW=0")
        pod = make_pod(tmp_path, oracle=oracle)

        result = pod.run_green(spec(tmp_path))

        assert result.error.startswith("Security gate:")
