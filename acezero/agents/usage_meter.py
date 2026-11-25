# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""One meter for every language pod's LLM usage.

A pod wraps each LLM client it uses with its UsageMeter; every call through
a wrapper adds the result's tokens, the call, its reported cost and its
model attribution. record(cycle_number) closes a cycle as a TokenUsage and
starts the counts again. See features/usage_meter.feature.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from acezero.analytics.token_efficiency import TokenUsage

_ATTRIBUTION = ("actual_model", "requested_model", "provider")


def _count(value: Any, *, minimum: int) -> int | None:
    """value when it is an int (not a bool) of at least minimum, else None."""
    return value if type(value) is int and value >= minimum else None


def _cost(value: Any) -> Decimal | None:
    """A reported cost: a finite int or float (not a bool) of 0 or more."""
    if type(value) not in (int, float):
        return None
    cost = Decimal(str(value))
    return cost if cost.is_finite() and cost >= 0 else None


class UsageMeter:
    """Counts tokens, calls, cost and model for the clients it wraps."""

    def __init__(self) -> None:
        self._wrapped: list[Any] = []
        self._records: list[TokenUsage] = []
        self._actual_model: str | None = None
        self._requested_model: str | None = None
        self._provider: str | None = None
        self._reset_counts()

    def _reset_counts(self) -> None:
        self._input_tokens = 0
        self._output_tokens = 0
        self._llm_calls = 0
        self._priced_calls = 0
        self._cost_usd = Decimal(0)

    def wrap(self, client: Any) -> None:
        """Count every call through client.generate; a no-op if already wrapped."""
        if any(wrapped is client for wrapped in self._wrapped):
            return
        original = client.generate

        def generate(*args: Any, **kwargs: Any) -> Any:
            result = original(*args, **kwargs)
            self._count_call(result)
            return result

        client.generate = generate
        self._wrapped.append(client)

    def _count_call(self, result: Any) -> None:
        self._llm_calls += 1
        if not isinstance(result, dict):
            return
        prompt = _count(result.get("prompt_tokens"), minimum=1)
        if prompt is None:
            prompt = _count(result.get("tokens_used"), minimum=0)
        self._input_tokens += prompt or 0
        self._output_tokens += _count(result.get("completion_tokens"), minimum=0) or 0
        cost = _cost(result.get("cost_usd"))
        if cost is not None:
            self._priced_calls += 1
            self._cost_usd += cost
        for key in _ATTRIBUTION:
            if key in result:
                setattr(self, f"_{key}", result[key])

    def record(self, cycle_number: int) -> TokenUsage:
        """Close a cycle: append and return its usage, then count from 0.
        The model attribution is kept for the next cycle."""
        usage = TokenUsage(
            cycle_number=cycle_number,
            input_tokens=self._input_tokens,
            output_tokens=self._output_tokens,
            actual_model=self._actual_model,
            requested_model=self._requested_model,
            provider=self._provider,
            llm_calls=self._llm_calls,
            priced_calls=self._priced_calls,
            cost_usd=(
                float(self._cost_usd.quantize(Decimal("0.000001")))
                if self._priced_calls
                else None
            ),
        )
        self._records.append(usage)
        self._reset_counts()
        return usage

    def log(self) -> list[TokenUsage]:
        """Every recorded cycle, in order, as a new list."""
        return list(self._records)
