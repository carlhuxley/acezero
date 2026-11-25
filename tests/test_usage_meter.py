# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for UsageMeter (features/usage_meter.feature)."""

import pytest

from acezero.agents.usage_meter import UsageMeter
from acezero.analytics.token_efficiency import TokenUsage


def test_wrapped_fake_result_forwards_arguments_and_records_reported_tokens():
    class FakeClient:
        def __init__(self):
            self.calls = []

        def generate(self, *args, **kwargs):
            self.calls.append((args, kwargs))
            return {
                "content": "x",
                "prompt_tokens": 10,
                "completion_tokens": 2,
            }

    fake = FakeClient()
    meter = UsageMeter()
    meter.wrap(fake)

    result = fake.generate("p", temperature=0.1)

    assert result == {
        "content": "x",
        "prompt_tokens": 10,
        "completion_tokens": 2,
    }
    assert fake.calls == [(("p",), {"temperature": 0.1})]

    usage = meter.record(1)
    assert usage.input_tokens == 10
    assert usage.output_tokens == 2
    assert usage.llm_calls == 1


def test_wrapping_same_client_three_times_counts_each_call_once():
    class FakeClient:
        def generate(self, *args, **kwargs):
            return {}

    fake = FakeClient()
    meter = UsageMeter()
    meter.wrap(fake)
    meter.wrap(fake)
    meter.wrap(fake)

    fake.generate("p")
    fake.generate("p")

    assert meter.record(1).llm_calls == 2


def test_separate_meters_count_only_calls_through_their_own_clients():
    class FakeClient:
        def generate(self, *args, **kwargs):
            return {}

    client_1 = FakeClient()
    client_2 = FakeClient()
    meter_a = UsageMeter()
    meter_b = UsageMeter()
    meter_a.wrap(client_1)
    meter_b.wrap(client_2)

    client_1.generate()
    client_2.generate()
    client_2.generate()

    assert meter_a.record(1).llm_calls == 1
    assert meter_b.record(1).llm_calls == 2


def test_token_counts_fall_back_per_result_and_ignore_invalid_values():
    class FakeClient:
        def __init__(self):
            self.results = iter(
                [
                    {"prompt_tokens": 100, "completion_tokens": 20},
                    {"tokens_used": 50},
                    {"prompt_tokens": 0, "tokens_used": 7},
                    {"prompt_tokens": True, "completion_tokens": "3"},
                ]
            )

        def generate(self, *args, **kwargs):
            return next(self.results)

    client = FakeClient()
    meter = UsageMeter()
    meter.wrap(client)

    for _ in range(4):
        client.generate()

    usage = meter.record(1)
    assert usage.input_tokens == 157
    assert usage.output_tokens == 20


def test_cost_pricing_rejects_invalid_values_across_seven_calls():
    class FakeClient:
        def __init__(self):
            self.results = iter(
                [
                    {"cost_usd": 0.001},
                    {"cost_usd": 0.0},
                    {"cost_usd": True},
                    {"cost_usd": -1.0},
                    {"cost_usd": float("nan")},
                    {"cost_usd": "0.5"},
                    None,
                ]
            )

        def generate(self, *args, **kwargs):
            return next(self.results)

    client = FakeClient()
    meter = UsageMeter()
    meter.wrap(client)

    for _ in range(7):
        client.generate()

    usage = meter.record(1)
    assert usage.llm_calls == 7
    assert usage.priced_calls == 2
    assert usage.cost_usd == 0.001


def test_last_model_attribution_keeps_provider_when_omitted():
    class FakeClient:
        def __init__(self):
            self.results = iter(
                [
                    {"actual_model": "a", "provider": "p1"},
                    {"actual_model": "b"},
                ]
            )

        def generate(self, *args, **kwargs):
            return next(self.results)

    client = FakeClient()
    meter = UsageMeter()
    meter.wrap(client)

    client.generate()
    client.generate()

    usage = meter.record(1)
    assert usage.actual_model == "b"
    assert usage.provider == "p1"
    assert usage.requested_model is None


def test_non_dict_result_passes_through_and_records_call_without_usage():
    class FakeClient:
        def generate(self, *args, **kwargs):
            return "just text"

    client = FakeClient()
    meter = UsageMeter()
    meter.wrap(client)

    assert client.generate() == "just text"

    usage = meter.record(1)
    assert usage.llm_calls == 1
    assert usage.input_tokens == 0
    assert usage.cost_usd is None


def test_generate_exception_propagates_unchanged_without_counting_call():
    error = RuntimeError("down")

    class FakeClient:
        def generate(self, *args, **kwargs):
            raise error

    client = FakeClient()
    meter = UsageMeter()
    meter.wrap(client)

    with pytest.raises(RuntimeError, match="^down$") as exc_info:
        client.generate()

    assert exc_info.value is error
    assert meter.record(1).llm_calls == 0


def test_record_rounds_cost_and_resets_usage_while_retaining_model():
    class FakeClient:
        def generate(self, *args, **kwargs):
            return {
                "prompt_tokens": 10,
                "completion_tokens": 2,
                "cost_usd": 0.1234567,
                "actual_model": "a",
            }

    client = FakeClient()
    meter = UsageMeter()
    meter.wrap(client)

    client.generate()
    first = meter.record(1)
    assert first.cost_usd == 0.123457
    assert first.priced_calls == 1

    second = meter.record(2)
    assert second.input_tokens == 0
    assert second.output_tokens == 0
    assert second.llm_calls == 0
    assert second.priced_calls == 0
    assert second.cost_usd is None
    assert second.actual_model == "a"


def test_clearing_first_usage_log_does_not_clear_later_log():
    meter = UsageMeter()
    meter.record(1)
    meter.record(2)

    first_log = meter.log()
    second_log = meter.log()
    first_log.clear()

    assert [usage.cycle_number for usage in second_log] == [1, 2]


def test_records_are_the_shared_token_usage_dataclass():
    """Review: the build's module defined its own TokenUsage; the spec's is
    acezero.analytics.token_efficiency.TokenUsage, which the pods, the cycle
    runner and the build's cost totals use."""
    meter = UsageMeter()
    assert type(meter.record(1)) is TokenUsage
