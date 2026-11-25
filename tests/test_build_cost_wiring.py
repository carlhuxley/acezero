# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from types import SimpleNamespace

from acezero.agents.python_language_pod import PythonLanguagePod
from acezero.analytics.token_efficiency import TokenUsage


def test_token_usage_defaults_cost_metadata_to_unpriced_values():
    usage = TokenUsage(cycle_number=1, input_tokens=10, output_tokens=5)

    assert usage.llm_calls == 0
    assert usage.priced_calls == 0
    assert usage.cost_usd is None


def test_python_pod_records_cost_for_priced_calls_and_all_call_tokens(tmp_path):
    class FakeLLMClient:
        def __init__(self):
            self.results = iter(
                [
                    {"prompt_tokens": 100, "completion_tokens": 20, "cost_usd": 0.001},
                    {"prompt_tokens": 100, "completion_tokens": 20, "cost_usd": 0.002},
                    {"prompt_tokens": 50, "completion_tokens": 10},
                ]
            )

        def generate(self, *args, **kwargs):
            return next(self.results)

    client = FakeLLMClient()
    pod = PythonLanguagePod(
        worker_agent=SimpleNamespace(llm_client=client),
        project_root=tmp_path,
        orchestrator=None,
    )

    for _ in range(3):
        client.generate()
    pod._record_usage(1)

    usage_records = pod.token_usage()
    assert len(usage_records) == 1
    usage = usage_records[0]
    assert usage.input_tokens == 250
    assert usage.output_tokens == 50
    assert usage.llm_calls == 3
    assert usage.priced_calls == 2
    assert usage.cost_usd == 0.003


def test_python_pod_rejects_boolean_and_negative_reported_costs(tmp_path):
    class FakeLLMClient:
        def __init__(self):
            self.results = iter(
                [
                    {"prompt_tokens": 10, "completion_tokens": 2, "cost_usd": True},
                    {"prompt_tokens": 5, "completion_tokens": 1, "cost_usd": -1.0},
                ]
            )

        def generate(self, *args, **kwargs):
            return next(self.results)

    client = FakeLLMClient()
    pod = PythonLanguagePod(
        worker_agent=SimpleNamespace(llm_client=client),
        project_root=tmp_path,
        orchestrator=None,
    )

    client.generate()
    client.generate()
    pod._record_usage(1)

    usage = pod.token_usage()[0]
    assert usage.llm_calls == 2
    assert usage.priced_calls == 0
    assert usage.cost_usd is None


def test_python_pod_starts_next_usage_record_with_zero_cost_metadata(tmp_path):
    class FakeLLMClient:
        def generate(self, *args, **kwargs):
            return {"prompt_tokens": 12, "completion_tokens": 4, "cost_usd": 0.005}

    client = FakeLLMClient()
    pod = PythonLanguagePod(
        worker_agent=SimpleNamespace(llm_client=client),
        project_root=tmp_path,
        orchestrator=None,
    )

    client.generate()
    pod._record_usage(1)
    pod._record_usage(2)

    usage_records = pod.token_usage()
    assert len(usage_records) == 2
    second_usage = usage_records[1]
    assert second_usage.input_tokens == 0
    assert second_usage.output_tokens == 0
    assert second_usage.llm_calls == 0
    assert second_usage.priced_calls == 0
    assert second_usage.cost_usd is None


# Hand-written (MANUAL_CODE_CHANGE): the runner scenario ACE's build failed.


def test_cycle_completed_carries_the_cycles_tokens_and_reported_cost(tmp_path):
    from pathlib import Path

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.tdd_cycle_runner import TDDCycleRunner
    from acezero.audit.schemas import AuditEventType

    class Pod:
        def __init__(self):
            self._usage = [TokenUsage(cycle_number=0, input_tokens=999, output_tokens=999,
                                      llm_calls=9, priced_calls=9, cost_usd=9.0)]

        def run_red(self, spec):
            # Whichever path the cycle then takes, its usage is this entry.
            self._usage.append(TokenUsage(cycle_number=1, input_tokens=100, output_tokens=20,
                                          llm_calls=2, priced_calls=2, cost_usd=0.0012))
            return PhaseResult(passed=False, output="", error="RED_ABORT")

        def token_usage(self):
            return list(self._usage)

    class Audit:
        def __init__(self):
            self.events = []

        def emit_simple(self, *, event_type, actor_id, payload, playbook_id=None):
            self.events.append((event_type, payload))
            return True

    audit = Audit()
    pod = Pod()
    spec = PodSpec(feature_requirement="add", test_file=Path(tmp_path, "test_add.py"),
                   implementation_file=Path(tmp_path, "add.py"), cycle_number=1)
    TDDCycleRunner(pod, audit_client=audit).run(spec)

    (payload,) = [p for t, p in audit.events if t == AuditEventType.CYCLE_COMPLETED]
    # Only this cycle's usage: the earlier entry (cycle 0) is not counted,
    # however many RED attempts the runner made.
    attempts = len(pod.token_usage()) - 1
    assert attempts >= 1
    assert {k: payload[k] for k in
            ("input_tokens", "output_tokens", "llm_calls", "priced_calls", "cost_usd")} == {
        "input_tokens": 100 * attempts, "output_tokens": 20 * attempts,
        "llm_calls": 2 * attempts, "priced_calls": 2 * attempts,
        "cost_usd": round(0.0012 * attempts, 6),
    }


def test_a_cycle_with_no_priced_call_records_an_unknown_cost(tmp_path):
    from pathlib import Path

    from acezero.agents.language_pod import PhaseResult, PodSpec
    from acezero.agents.tdd_cycle_runner import TDDCycleRunner
    from acezero.audit.schemas import AuditEventType

    class Pod:
        usage = []

        def run_red(self, spec):
            self.usage.append(TokenUsage(cycle_number=1, input_tokens=10, output_tokens=5,
                                         llm_calls=1))
            return PhaseResult(passed=False, output="", error="RED_ABORT")

        def token_usage(self):
            return list(self.usage)

    events = []

    class Audit:
        def emit_simple(self, *, event_type, actor_id, payload, playbook_id=None):
            events.append((event_type, payload))
            return True

    spec = PodSpec(feature_requirement="add", test_file=Path(tmp_path, "test_add.py"),
                   implementation_file=Path(tmp_path, "add.py"), cycle_number=1)
    TDDCycleRunner(Pod(), audit_client=Audit()).run(spec)

    (payload,) = [p for t, p in events if t == AuditEventType.CYCLE_COMPLETED]
    assert payload["llm_calls"] >= 1
    assert (payload["priced_calls"], payload["cost_usd"]) == (0, None)
