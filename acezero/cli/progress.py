# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""The lines `ace tdd` prints as each scenario's cycle starts and ends.

Pure formatting; IterativeTDDRunner's progress hook decides when they are
printed. See features/cycle_progress.feature.
"""

from __future__ import annotations

_OUTCOMES = ("passed", "already satisfied", "failed", "skipped")
_DETAIL_LIMIT = 120


def cycle_started(position: int, total: int | None, name: str) -> str:
    """'  [1/2] <name>', or '  [3] <name>' when the count is not known."""
    total_text = f"/{total}" if total is not None else ""
    return f"  [{position}{total_text}] {name.strip()}"


def format_duration(seconds: float) -> str:
    """'27s', '1m 12s' or '1h 02m', to the nearest second, halves up."""
    rounded_seconds = int(max(0, seconds) + 0.5)
    if rounded_seconds < 60:
        return f"{rounded_seconds}s"
    if rounded_seconds < 3600:
        minutes, remaining_seconds = divmod(rounded_seconds, 60)
        return f"{minutes}m {remaining_seconds:02d}s"
    hours, seconds_after_hours = divmod(rounded_seconds, 3600)
    return f"{hours}h {seconds_after_hours // 60:02d}m"


def format_cost(cost_usd: float | None, priced_calls: int, llm_calls: int) -> str | None:
    """The cycle's reported cost; None when no model was called."""
    if llm_calls == 0:
        return None
    if cost_usd is None:
        return "cost unknown"
    formatted_cost = f"${cost_usd:.4f}"
    unpriced_call_count = llm_calls - priced_calls
    if unpriced_call_count > 0:
        return f"{formatted_cost} ({unpriced_call_count} of {llm_calls} calls unpriced)"
    return formatted_cost


def cycle_finished(
    outcome: str,
    *,
    seconds: float,
    green_attempts: int = 0,
    cost_usd: float | None = None,
    priced_calls: int = 0,
    llm_calls: int = 0,
    detail: str | None = None,
) -> str:
    """How a cycle ended: outcome and time, GREEN attempts, cost, reason."""
    if outcome not in _OUTCOMES:
        raise ValueError(f"unknown cycle outcome {outcome!r}; expected one of {_OUTCOMES}")

    parts = [outcome if outcome == "skipped" else f"{outcome} in {format_duration(seconds)}"]
    if green_attempts > 0:
        attempt = "attempt" if green_attempts == 1 else "attempts"
        parts.append(f"{green_attempts} GREEN {attempt}")
    cost = format_cost(cost_usd, priced_calls, llm_calls)
    if cost is not None:
        parts.append(cost)
    message = "        " + " · ".join(parts)

    detail_line = next((line.strip() for line in (detail or "").splitlines() if line.strip()), None)
    if detail_line is not None:
        if len(detail_line) > _DETAIL_LIMIT:
            detail_line = detail_line[: _DETAIL_LIMIT - 1] + "…"
        message += " — " + detail_line
    return message
