# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for acezero/cli/progress.py (features/cycle_progress.feature)."""

import pytest

from acezero.cli.progress import cycle_finished, cycle_started, format_cost, format_duration


def test_cycle_started_formats_known_and_unknown_totals_with_trimmed_name():
    assert cycle_started(1, 2, "Lowercases and joins words with hyphens") == (
        "  [1/2] Lowercases and joins words with hyphens"
    )
    assert cycle_started(3, None, " Strips punctuation ") == "  [3] Strips punctuation"


def test_format_duration_rounds_boundaries_and_clamps_negative_values():
    assert [format_duration(seconds) for seconds in (0.4, 26.6, 59.5, 72, 3599.4, 3725, -3)] == [
        "0s",
        "27s",
        "1m 00s",
        "1m 12s",
        "59m 59s",
        "1h 02m",
        "0s",
    ]


def test_format_cost_handles_unknown_partial_and_zero_call_costs():
    assert [
        format_cost(cost, priced_calls, llm_calls)
        for cost, priced_calls, llm_calls in (
            (0.00214, 4, 4),
            (None, 0, 4),
            (0.0101, 3, 4),
            (0.0, 2, 2),
            (None, 0, 0),
        )
    ] == [
        "$0.0021",
        "cost unknown",
        "$0.0101 (1 of 4 calls unpriced)",
        "$0.0000",
        None,
    ]


def test_cycle_finished_omits_zero_attempts_and_unavailable_cost():
    assert (
        cycle_finished(
            "already satisfied",
            seconds=9.2,
            green_attempts=0,
            cost_usd=0.0008,
            priced_calls=2,
            llm_calls=2,
        )
        == "        already satisfied in 9s · $0.0008"
    )
    assert (
        cycle_finished(
            "failed",
            seconds=72,
            green_attempts=3,
            cost_usd=None,
            priced_calls=0,
            llm_calls=0,
        )
        == "        failed in 1m 12s · 3 GREEN attempts"
    )


def test_cycle_finished_skips_time_and_rejects_unknown_outcomes():
    assert cycle_finished("skipped", seconds=0) == "        skipped"

    with pytest.raises(ValueError) as exc_info:
        cycle_finished("done", seconds=0)
    assert "done" in str(exc_info.value)


def test_cycle_finished_includes_unknown_cost_and_first_nonblank_failure_detail():
    assert cycle_finished(
        "failed",
        seconds=72,
        green_attempts=3,
        cost_usd=None,
        priced_calls=0,
        llm_calls=12,
        detail="\n  TEST_FAILED: assert 'hi-there!' == 'hi-there'  \nE  more output",
    ) == (
        "        failed in 1m 12s · 3 GREEN attempts · cost unknown — "
        "TEST_FAILED: assert 'hi-there!' == 'hi-there'"
    )


def test_cycle_finished_truncates_long_detail_and_omits_whitespace_only_detail():
    assert cycle_finished("skipped", seconds=0, detail="x" * 130) == (
        "        skipped — " + "x" * 119 + "…"
    )
    assert cycle_finished("skipped", seconds=0, detail="  \n ") == "        skipped"


def test_cycle_finished_formats_passed_cycle_with_time_attempt_and_cost():
    """[R4], added by hand: the build's cycle for this scenario failed."""
    line = cycle_finished(
        "passed", seconds=26.6, green_attempts=1, cost_usd=0.00214, priced_calls=4, llm_calls=4
    )
    assert line == "        passed in 27s · 1 GREEN attempt · $0.0021"
