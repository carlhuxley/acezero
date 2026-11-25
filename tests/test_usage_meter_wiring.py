# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""features/usage_meter.feature, part 2: every language pod counts its LLM
usage with one UsageMeter, so each records calls, tokens (completion tokens
included) and reported cost per cycle. Before, only the Python pod counted
calls and cost, and the Go and simulation pods recorded output_tokens 0."""

from unittest.mock import MagicMock

from acezero.agents.go_language_pod import GoLanguagePod
from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod
from acezero.agents.simulation_pod import SimulationPod
from acezero.agents.typescript_language_pod import TypeScriptLanguagePod

REPLY = {
    "content": "x",
    "prompt_tokens": 120,
    "completion_tokens": 30,
    "tokens_used": 150,
    "cost_usd": 0.0025,
    "actual_model": "m-actual",
    "provider": "p",
}


def _client():
    client = MagicMock()
    client.generate.return_value = dict(REPLY)
    return client


def _spec(tmp_path, name, suffix):
    return PodSpec(
        feature_requirement="r",
        test_file=tmp_path / f"test_{name}{suffix}",
        implementation_file=tmp_path / f"{name}{suffix}",
        cycle_number=3,
    )


def _orchestrator():
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=False, output="1 failed", error=None)
    return orchestrator


def _assert_one_priced_call(usage):
    assert len(usage) == 1
    (cycle,) = usage
    assert cycle.cycle_number == 3
    assert (cycle.input_tokens, cycle.output_tokens) == (120, 30)
    assert (cycle.llm_calls, cycle.priced_calls, cycle.cost_usd) == (1, 1, 0.0025)
    assert (cycle.actual_model, cycle.provider) == ("m-actual", "p")


def _worker_calling_its_client():
    """A worker whose RED generation makes one call through its client, as
    the real WorkerAgent does."""
    worker = MagicMock()
    worker.llm_client = _client()
    worker.last_retrieved_bullet_ids = []

    def generate_test(*args, **kwargs):
        worker.llm_client.generate("write a test")
        return "def test_x():\n    assert False\n"

    worker.generate_test.side_effect = generate_test
    return worker


def test_python_pod(tmp_path):
    pod = PythonLanguagePod(_worker_calling_its_client(), tmp_path, _orchestrator())
    pod.run_red(_spec(tmp_path, "m", ".py"))
    _assert_one_priced_call(pod.token_usage())


def test_typescript_pod(tmp_path):
    pod = TypeScriptLanguagePod(_worker_calling_its_client(), tmp_path, _orchestrator())
    pod.run_red(_spec(tmp_path, "m", ".ts"))
    _assert_one_priced_call(pod.token_usage())


def test_go_pod(tmp_path):
    pod = GoLanguagePod(llm_client=_client(), project_root=tmp_path, orchestrator=_orchestrator())
    pod.run_red(_spec(tmp_path, "m", ".go"))
    _assert_one_priced_call(pod.token_usage())


def test_simulation_pod(tmp_path):
    from tests.test_simulation_pod import make_scenario, make_telemetry

    oracle = MagicMock()
    oracle.run.return_value = make_telemetry(success=False)
    client = _client()
    client.generate.return_value["content"] = (
        "def compute_action(observation):\n    return {'vx': 0.0, 'vy': 0.0, 'vz': -0.01}\n"
    )
    pod = SimulationPod(llm_client=client, project_root=tmp_path, scenario=make_scenario(), oracle=oracle)
    pod.run_green(_spec(tmp_path, "policy", ".py"))
    _assert_one_priced_call(pod.token_usage())
