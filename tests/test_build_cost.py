# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_cycle_cost_sums_usage_entries_with_reported_prices():
    from types import SimpleNamespace

    from acezero.utils.build_cost import cycle_cost

    usage = [
        SimpleNamespace(
            input_tokens=100,
            output_tokens=20,
            llm_calls=2,
            priced_calls=2,
            cost_usd=0.0012,
        ),
        SimpleNamespace(
            input_tokens=50,
            output_tokens=10,
            llm_calls=1,
            priced_calls=1,
            cost_usd=0.0003,
        ),
    ]

    assert cycle_cost(usage) == {
        "input_tokens": 150,
        "output_tokens": 30,
        "llm_calls": 3,
        "priced_calls": 3,
        "cost_usd": 0.0015,
    }


def test_cycle_cost_keeps_unreported_cost_unknown():
    from types import SimpleNamespace

    from acezero.utils.build_cost import cycle_cost

    result = cycle_cost(
        [
            SimpleNamespace(
                input_tokens=100,
                output_tokens=20,
                llm_calls=2,
                priced_calls=0,
                cost_usd=None,
            )
        ]
    )

    assert result["priced_calls"] == 0
    assert result["cost_usd"] is None


def test_cycle_cost_preserves_reported_zero_price():
    from types import SimpleNamespace

    from acezero.utils.build_cost import cycle_cost

    result = cycle_cost(
        [
            SimpleNamespace(
                input_tokens=100,
                output_tokens=20,
                llm_calls=1,
                priced_calls=1,
                cost_usd=0.0,
            )
        ]
    )

    assert result["cost_usd"] == 0.0


def test_cycle_cost_defaults_missing_call_counts_for_older_usage():
    from types import SimpleNamespace

    from acezero.utils.build_cost import cycle_cost

    usage = [SimpleNamespace(input_tokens=10, output_tokens=5)]

    assert cycle_cost(usage) == {
        "input_tokens": 10,
        "output_tokens": 5,
        "llm_calls": 0,
        "priced_calls": 0,
        "cost_usd": None,
    }


def test_build_totals_aggregates_four_cycle_outcomes_and_costs():
    from acezero.utils.build_cost import build_totals

    cycles = [
        {
            "success": True,
            "already_satisfied": False,
            "green_attempts": 1,
            "input_tokens": 1000,
            "output_tokens": 200,
            "llm_calls": 2,
            "priced_calls": 2,
            "cost_usd": 0.01,
            "elapsed_seconds": 30,
        },
        {
            "success": True,
            "already_satisfied": False,
            "green_attempts": 3,
            "input_tokens": 3000,
            "output_tokens": 600,
            "llm_calls": 4,
            "priced_calls": 4,
            "cost_usd": 0.03,
            "elapsed_seconds": 90.5,
        },
        {
            "success": False,
            "already_satisfied": False,
            "green_attempts": 4,
            "input_tokens": 2000,
            "output_tokens": 100,
            "llm_calls": 4,
            "priced_calls": 4,
            "cost_usd": 0.02,
            "elapsed_seconds": 60,
        },
        {
            "success": True,
            "already_satisfied": True,
            "green_attempts": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "llm_calls": 0,
            "priced_calls": 0,
            "cost_usd": None,
            "elapsed_seconds": 2,
        },
    ]

    assert build_totals(cycles) == {
        "cycles": 4,
        "passed": 2,
        "already_satisfied": 1,
        "failed": 1,
        "green_attempts": 8,
        "first_pass": 1,
        "input_tokens": 6000,
        "output_tokens": 900,
        "llm_calls": 10,
        "priced_calls": 10,
        "unrecorded_cycles": 0,
        "cost_usd": 0.06,
        "cost_complete": True,
        "elapsed_seconds": 182.5,
        "cost_per_passed_cycle": 0.03,
    }


def test_build_totals_reports_partial_cost_when_some_calls_are_unpriced():
    from acezero.utils.build_cost import build_totals

    totals = build_totals(
        [
            {
                "success": True,
                "already_satisfied": False,
                "llm_calls": 2,
                "priced_calls": 2,
                "cost_usd": 0.01,
            },
            {
                "success": True,
                "already_satisfied": False,
                "llm_calls": 3,
                "priced_calls": 1,
                "cost_usd": 0.002,
            },
        ]
    )

    assert totals["cost_usd"] == 0.012
    assert totals["cost_complete"] is False


def test_build_totals_counts_unrecorded_cycle_alongside_recorded_cost():
    from acezero.utils.build_cost import build_totals

    totals = build_totals(
        [
            {
                "success": True,
                "already_satisfied": False,
                "green_attempts": 1,
            },
            {
                "success": True,
                "already_satisfied": False,
                "green_attempts": 1,
                "llm_calls": 2,
                "priced_calls": 2,
                "cost_usd": 0.01,
            },
        ]
    )

    assert totals["unrecorded_cycles"] == 1
    assert totals["cost_usd"] == 0.01
    assert totals["cost_complete"] is False
    assert totals["cost_per_passed_cycle"] == 0.005


def test_build_totals_keeps_cost_unknown_when_all_calls_are_unpriced():
    from acezero.utils.build_cost import build_totals

    totals = build_totals(
        [
            {
                "success": True,
                "already_satisfied": False,
                "llm_calls": 3,
                "priced_calls": 0,
            }
        ]
    )

    assert totals["cost_usd"] is None
    assert totals["cost_per_passed_cycle"] is None


def test_format_totals_formats_four_cycle_build_cost_summary():
    from acezero.utils.build_cost import build_totals, format_totals

    cycles = [
        {
            "success": True,
            "already_satisfied": False,
            "green_attempts": 1,
            "input_tokens": 1000,
            "output_tokens": 200,
            "llm_calls": 2,
            "priced_calls": 2,
            "cost_usd": 0.01,
            "elapsed_seconds": 30,
        },
        {
            "success": True,
            "already_satisfied": False,
            "green_attempts": 3,
            "input_tokens": 3000,
            "output_tokens": 600,
            "llm_calls": 4,
            "priced_calls": 4,
            "cost_usd": 0.03,
            "elapsed_seconds": 90.5,
        },
        {
            "success": False,
            "already_satisfied": False,
            "green_attempts": 4,
            "input_tokens": 2000,
            "output_tokens": 100,
            "llm_calls": 4,
            "priced_calls": 4,
            "cost_usd": 0.02,
            "elapsed_seconds": 60,
        },
        {
            "success": True,
            "already_satisfied": True,
            "green_attempts": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "llm_calls": 0,
            "priced_calls": 0,
            "cost_usd": None,
            "elapsed_seconds": 2,
        },
    ]

    assert format_totals(build_totals(cycles)) == (
        "4 cycles (2 passed, 1 already satisfied, 1 failed), "
        "8 GREEN attempts, 6900 tokens, $0.0600"
    )


def test_format_totals_names_unpriced_calls_with_token_and_attempt_totals():
    from acezero.utils.build_cost import build_totals, format_totals

    cycles = [
        {
            "success": True,
            "already_satisfied": False,
            "green_attempts": 1,
            "input_tokens": 1000,
            "output_tokens": 200,
            "llm_calls": 2,
            "priced_calls": 2,
            "cost_usd": 0.01,
        },
        {
            "success": True,
            "already_satisfied": False,
            "green_attempts": 1,
            "input_tokens": 500,
            "output_tokens": 100,
            "llm_calls": 3,
            "priced_calls": 1,
            "cost_usd": 0.002,
        },
    ]

    assert format_totals(build_totals(cycles)) == (
        "2 cycles (2 passed, 0 already satisfied, 0 failed), "
        "2 GREEN attempts, 1800 tokens, $0.0120 (2 of 5 calls unpriced)"
    )


def test_format_totals_names_single_cycle_that_predates_cost_recording():
    from acezero.utils.build_cost import build_totals, format_totals

    cycles = [
        {
            "success": True,
            "already_satisfied": False,
            "green_attempts": 1,
        }
    ]

    assert format_totals(build_totals(cycles)) == (
        "1 cycle (1 passed, 0 already satisfied, 0 failed), "
        "1 GREEN attempt, 0 tokens, cost unknown; "
        "1 cycle predates cost recording"
    )


def test_survival_ignores_spdx_and_counts_only_matching_generated_lines():
    from acezero.utils.build_cost import survival

    assert survival(
        "def f():\n    return 1\n\n# SPDX-License-Identifier: Apache-2.0\n",
        "# header\ndef f():\n    return 2\n",
    ) == {"generated_lines": 2, "surviving_lines": 1}


def test_survival_counts_each_duplicate_generated_line():
    from acezero.utils.build_cost import survival

    assert survival("pass\npass\n", "pass\n") == {
        "generated_lines": 2,
        "surviving_lines": 2,
    }


def test_feature_report_counts_surviving_generated_lines_and_cost_per_line():
    from datetime import datetime

    from acezero.utils.build_cost import feature_report

    snapshot = {
        "feature": "features/x.feature",
        "model": "m/1",
        "success": True,
        "started_at": "2026-11-01 10:00:00.000000",
        "finished_at": "2026-11-01 10:30:00.000000",
        "files": {
            "acezero/x.py": {
                "before": "",
                "after": "a = 1\nb = 2\nc = 3\nd = 4\n",
            },
            "tests/test_x.py": {
                "before": "",
                "after": "t = 1\n",
            },
            "acezero/old.py": {
                "before": "",
                "after": "",
            },
        },
    }
    cycles = [
        {
            "success": True,
            "already_satisfied": False,
            "green_attempts": 1,
            "input_tokens": 1000,
            "output_tokens": 200,
            "llm_calls": 2,
            "priced_calls": 2,
            "cost_usd": 0.01,
        }
    ]
    current_files = {
        "acezero/x.py": "a = 1\nb = 2\nc = 30\n",
        "tests/test_x.py": "t = 1\n",
    }

    report = feature_report(
        snapshot,
        cycles,
        current_files,
        now=datetime(2026, 11, 8, 9, 0, 0),
    )

    assert report["age_days"] == 6
    assert report["files"] == {
        "acezero/x.py": {"generated_lines": 4, "surviving_lines": 2},
        "tests/test_x.py": {"generated_lines": 1, "surviving_lines": 1},
    }
    assert report["generated_lines"] == 5
    assert report["surviving_lines"] == 3
    assert report["survival"] == 0.6
    assert report["cost_per_surviving_line"] == 0.003333


def test_feature_report_prefers_snapshot_totals_without_cycles_for_line_cost():
    from datetime import datetime

    from acezero.utils.build_cost import feature_report

    snapshot = {
        "feature": "features/x.feature",
        "model": "m/1",
        "success": True,
        "started_at": "2026-11-01 10:00:00.000000",
        "finished_at": "2026-11-01 10:30:00.000000",
        "totals": {"cost_usd": 0.5, "passed": 1},
        "files": {
            "acezero/x.py": {
                "before": "",
                "after": "a = 1\nb = 2\nc = 3\n",
            }
        },
    }

    report = feature_report(
        snapshot,
        [],
        {"acezero/x.py": "a = 1\nb = 2\nc = 3\n"},
        now=datetime(2026, 11, 8, 9, 0, 0),
    )

    assert report["totals"] == {"cost_usd": 0.5, "passed": 1}
    assert report["surviving_lines"] == 3
    assert report["cost_per_surviving_line"] == 0.166667


def test_feature_report_with_no_cycles_or_current_files_has_no_surviving_line_cost():
    from datetime import datetime

    from acezero.utils.build_cost import feature_report

    snapshot = {
        "feature": "features/empty.feature",
        "model": "m/1",
        "success": True,
        "started_at": "2026-11-01 10:00:00",
        "finished_at": "2026-11-01 10:30:00",
        "files": {"src/generated.py": {"before": "", "after": "value = 1\n"}},
    }

    report = feature_report(
        snapshot,
        [],
        {},
        now=datetime(2026, 11, 8, 9, 0, 0),
    )

    assert report["surviving_lines"] == 0
    assert report["survival"] == 0.0
    assert report["cost_per_surviving_line"] is None


def test_format_report_renders_feature_cost_and_survival_snapshot():
    from datetime import datetime

    import acezero.utils.build_cost as build_cost

    assert hasattr(build_cost, "format_report")

    snapshot = {
        "feature": "features/x.feature",
        "model": "m/1",
        "success": True,
        "started_at": "2026-11-01 10:00:00.000000",
        "finished_at": "2026-11-01 10:30:00.000000",
        "files": {
            "acezero/x.py": {
                "before": "",
                "after": "a = 1\nb = 2\nc = 3\nd = 4\n",
            },
            "tests/test_x.py": {"before": "", "after": "t = 1\n"},
            "acezero/old.py": {"before": "", "after": ""},
        },
    }
    cycles = [
        {
            "success": True,
            "already_satisfied": False,
            "green_attempts": 1,
            "input_tokens": 1000,
            "output_tokens": 200,
            "llm_calls": 2,
            "priced_calls": 2,
            "cost_usd": 0.01,
        }
    ]
    report = build_cost.feature_report(
        snapshot,
        cycles,
        {
            "acezero/x.py": "a = 1\nb = 2\nc = 30\n",
            "tests/test_x.py": "t = 1\n",
        },
        now=datetime(2026, 11, 8, 9, 0, 0),
    )

    assert build_cost.format_report(report) == (
        "features/x.feature  m/1  built 2026-11-01 (6 days ago)  passed\n"
        "  1 cycle (1 passed, 0 already satisfied, 0 failed), 1 GREEN attempt, "
        "1200 tokens, $0.0100\n"
        "  acezero/x.py: 2/4 lines survive (50%)\n"
        "  tests/test_x.py: 1/1 lines survive (100%)\n"
        "  overall: 3/5 lines survive (60%), $0.003333 per surviving line"
    )


def test_format_report_shows_one_day_age_and_no_generated_lines_without_model():
    from datetime import datetime

    from acezero.utils.build_cost import feature_report, format_report

    snapshot = {
        "feature": "features/empty.feature",
        "model": None,
        "success": True,
        "started_at": "2026-11-07 11:00:00",
        "finished_at": "2026-11-07 12:00:00",
        "files": {"src/empty.py": {"before": "", "after": ""}},
    }
    report = feature_report(
        snapshot,
        [],
        {},
        now=datetime(2026, 11, 8, 12, 0),
    )

    lines = format_report(report).splitlines()
    assert "  -  " in lines[0] and "(1 day ago)" in lines[0]
    assert lines[-1] == "  overall: no generated lines"


def test_survival_counts_no_lines_when_current_file_is_deleted():
    from acezero.utils.build_cost import survival

    assert survival("a = 1\nb = 2\n", None) == {
        "generated_lines": 2,
        "surviving_lines": 0,
    }


def test_cycle_cost_ignores_unusable_values_without_affecting_valid_usage():
    from types import SimpleNamespace

    from acezero.utils.build_cost import cycle_cost

    usage = [
        SimpleNamespace(
            input_tokens=True,
            output_tokens="5",
            llm_calls=1.5,
            priced_calls=None,
            cost_usd=True,
        ),
        SimpleNamespace(
            input_tokens=10,
            output_tokens=2,
            llm_calls=1,
            priced_calls=1,
            cost_usd=0.5,
        ),
    ]

    assert cycle_cost(usage) == {
        "input_tokens": 10,
        "output_tokens": 2,
        "llm_calls": 1,
        "priced_calls": 1,
        "cost_usd": 0.5,
    }


def test_cycle_cost_rounds_sum_of_reported_costs_to_six_places():
    from types import SimpleNamespace

    from acezero.utils.build_cost import cycle_cost

    usage = [
        SimpleNamespace(llm_calls=1, priced_calls=1, cost_usd=0.1234567),
        SimpleNamespace(llm_calls=1, priced_calls=1, cost_usd=0.0000001),
    ]

    assert cycle_cost(usage)["cost_usd"] == 0.123457


def test_build_totals_ignores_unusable_payload_values_without_raising():
    from acezero.utils.build_cost import build_totals

    totals = build_totals(
        [
            {
                "success": True,
                "green_attempts": True,
                "input_tokens": None,
                "llm_calls": "2",
                "cost_usd": True,
                "elapsed_seconds": None,
            }
        ]
    )

    assert totals["passed"] == 1
    assert totals["first_pass"] == 0
    assert totals["green_attempts"] == 0
    assert totals["input_tokens"] == 0
    assert totals["llm_calls"] == 0
    assert totals["cost_usd"] is None
    assert totals["elapsed_seconds"] == 0.0


def test_build_totals_counts_failed_and_already_satisfied_unrecorded_cycles():
    from acezero.utils.build_cost import build_totals

    totals = build_totals(
        [
            {"success": False, "green_attempts": 0},
            {
                "success": True,
                "already_satisfied": True,
                "green_attempts": 0,
            },
            {
                "success": True,
                "green_attempts": 1,
                "llm_calls": 2,
                "priced_calls": 0,
                "cost_usd": None,
            },
        ]
    )

    assert totals["unrecorded_cycles"] == 2
    assert totals["cost_usd"] is None


def test_build_totals_marks_empty_and_zero_call_costs_incomplete():
    from acezero.utils.build_cost import build_totals

    assert build_totals([])["cost_complete"] is False
    assert (
        build_totals([{"success": True, "llm_calls": 0, "priced_calls": 0}])[
            "cost_complete"
        ]
        is False
    )


def test_survival_counts_kept_comment_lines_but_ignores_spdx_lines():
    from acezero.utils.build_cost import survival

    assert survival(
        "# a comment\n# SPDX-FileCopyrightText: 2025 X\nx = 1\n",
        "# a comment\n",
    ) == {"generated_lines": 2, "surviving_lines": 1}


def test_cycle_cost_rounds_after_summing_unrounded_reported_costs():
    from types import SimpleNamespace

    from acezero.utils.build_cost import cycle_cost

    usage = [
        SimpleNamespace(llm_calls=1, priced_calls=1, cost_usd=0.1234564),
        SimpleNamespace(llm_calls=1, priced_calls=1, cost_usd=0.0000004),
    ]

    assert cycle_cost(usage)["cost_usd"] == 0.123457


def test_feature_report_requires_now_as_a_keyword_argument():
    from datetime import datetime

    import pytest

    from acezero.utils.build_cost import feature_report

    snapshot = {
        "feature": "features/x.feature",
        "model": "m/1",
        "success": True,
        "started_at": "2026-11-01 10:00:00.000000",
        "finished_at": "2026-11-01 10:30:00.000000",
        "files": {
            "acezero/x.py": {
                "before": "",
                "after": "a = 1\nb = 2\nc = 3\nd = 4\n",
            },
            "tests/test_x.py": {"before": "", "after": "t = 1\n"},
            "acezero/old.py": {"before": "", "after": ""},
        },
    }

    with pytest.raises(TypeError):
        feature_report(snapshot, [], {})

    with pytest.raises(TypeError):
        feature_report(snapshot, [], {}, datetime(2026, 11, 8, 9, 0, 0))


def test_feature_report_rounds_survival_ratio_to_two_decimal_places():
    from datetime import datetime

    from acezero.utils.build_cost import feature_report

    snapshot = {
        "feature": "features/rounding.feature",
        "success": True,
        "started_at": "2026-11-01 10:00:00",
        "finished_at": "2026-11-01 10:30:00",
        "files": {
            "src/example.py": {
                "before": "",
                "after": "x = 1\ny = 2\nz = 3\n",
            }
        },
    }

    report = feature_report(
        snapshot,
        [],
        {"src/example.py": "x = 1\n"},
        now=datetime(2026, 11, 8, 9, 0, 0),
    )

    assert report["survival"] == 0.33


def test_format_report_sorts_files_without_unknown_per_line_cost():
    from acezero.utils.build_cost import build_totals, format_report

    report = {
        "feature": "features/x.feature",
        "model": "m/1",
        "finished_at": "2026-11-01 10:30:00",
        "age_days": 6,
        "success": True,
        "totals": build_totals([]),
        "files": {
            "b.py": {"generated_lines": 1, "surviving_lines": 1},
            "a.py": {"generated_lines": 1, "surviving_lines": 0},
        },
        "generated_lines": 2,
        "surviving_lines": 1,
        "survival": 0.5,
        "cost_per_surviving_line": None,
    }

    lines = format_report(report).splitlines()
    assert lines.index("  a.py: 0/1 lines survive (0%)") < lines.index(
        "  b.py: 1/1 lines survive (100%)"
    )
    assert lines[-1] == "  overall: 1/2 lines survive (50%)"


def test_build_totals_rounds_float_sums_and_passed_cycle_cost():
    from acezero.utils.build_cost import build_totals

    cycles = [
        {
            "success": True,
            "green_attempts": 1,
            "llm_calls": 1,
            "priced_calls": 1,
            "cost_usd": 0.1,
            "elapsed_seconds": 0.1,
        }
        for _ in range(3)
    ]

    totals = build_totals(cycles)
    assert totals["cost_usd"] == 0.3
    assert totals["elapsed_seconds"] == 0.3
    assert totals["cost_per_passed_cycle"] == 0.1

    low_cost_totals = build_totals(
        [
            {
                "success": True,
                "green_attempts": 1,
                "llm_calls": 1,
                "priced_calls": 1,
                "cost_usd": cost,
            }
            for cost in (0.01, 0.0, 0.0)
        ]
    )
    assert low_cost_totals["cost_per_passed_cycle"] == 0.003333


def test_format_totals_unknown_cost_with_recorded_unpriced_calls():
    from acezero.utils.build_cost import build_totals, format_totals

    cycle = {
        "success": True,
        "already_satisfied": False,
        "green_attempts": 1,
        "input_tokens": 10,
        "output_tokens": 5,
        "llm_calls": 3,
        "priced_calls": 0,
        "cost_usd": None,
    }

    assert format_totals(build_totals([cycle])) == (
        "1 cycle (1 passed, 0 already satisfied, 0 failed), "
        "1 GREEN attempt, 15 tokens, cost unknown"
    )


def test_already_satisfied_cycle_without_llm_call_count_is_unrecorded():
    from acezero.utils.build_cost import build_totals

    totals = build_totals(
        [
            {
                "success": True,
                "already_satisfied": True,
                "green_attempts": 0,
            }
        ]
    )

    assert totals["unrecorded_cycles"] == 1


def test_recorded_unpriced_cycle_is_not_unrecorded_and_has_incomplete_unknown_cost():
    from acezero.utils.build_cost import build_totals

    totals = build_totals(
        [
            {
                "success": True,
                "green_attempts": 1,
                "llm_calls": 2,
                "priced_calls": 0,
                "cost_usd": None,
            }
        ]
    )

    assert totals["unrecorded_cycles"] == 0
    assert totals["cost_usd"] is None
    assert totals["cost_complete"] is False


def test_unpriced_reported_cost_is_unknown_for_usage_and_build_totals():
    from types import SimpleNamespace

    from acezero.utils.build_cost import build_totals, cycle_cost

    usage = [
        SimpleNamespace(
            llm_calls=1,
            priced_calls=0,
            cost_usd=0.5,
        )
    ]
    cycle = {
        "success": True,
        "already_satisfied": False,
        "llm_calls": 1,
        "priced_calls": 0,
        "cost_usd": 0.5,
    }

    assert cycle_cost(usage)["cost_usd"] is None
    assert build_totals([cycle])["cost_usd"] is None


def test_build_totals_zero_call_reported_zero_cost_is_incomplete():
    from acezero.utils.build_cost import build_totals

    totals = build_totals(
        [
            {
                "success": True,
                "green_attempts": 1,
                "llm_calls": 0,
                "priced_calls": 0,
                "cost_usd": 0.0,
            }
        ]
    )

    assert totals["cost_complete"] is False


# Hand-written after the build (MANUAL_CODE_CHANGE): rules the generated
# scenarios' examples did not pin down.


def test_build_totals_rounds_its_cost_to_six_and_elapsed_to_one_place():
    from acezero.utils.build_cost import build_totals

    totals = build_totals([
        {"success": True, "green_attempts": 1, "llm_calls": 1, "priced_calls": 1,
         "cost_usd": 0.1234567, "elapsed_seconds": 30.123},
    ])

    assert totals["cost_usd"] == 0.123457
    assert totals["elapsed_seconds"] == 30.1


def test_only_a_true_success_counts_as_passed():
    from acezero.utils.build_cost import build_totals

    totals = build_totals([
        {"success": "false", "green_attempts": 1, "llm_calls": 0},
        {"success": True, "already_satisfied": "no", "green_attempts": 1, "llm_calls": 0},
    ])

    assert totals["passed"] == 1
    assert totals["failed"] == 1
    assert totals["already_satisfied"] == 0


def test_feature_report_has_no_clock_of_its_own_and_keeps_a_missing_model_none():
    from datetime import datetime

    import pytest

    from acezero.utils.build_cost import feature_report

    snapshot = {"feature": "features/x.feature", "success": True,
                "finished_at": "2026-11-01 10:00:00", "files": {}}

    with pytest.raises(TypeError):
        feature_report(snapshot, [], {}, now=None)
    assert feature_report(snapshot, [], {}, now=datetime(2026, 11, 2, 10))["model"] is None


def test_changed_survival_counts_only_added_or_changed_lines():
    import acezero.utils.build_cost as build_cost

    assert hasattr(build_cost, "changed_survival")
    assert build_cost.changed_survival(
        "a = 1\nb = 2\n",
        "a = 1\nb = 3\nc = 4\n",
        "a = 1\nb = 3\n",
    ) == {"generated_lines": 2, "surviving_lines": 1}


def test_changed_survival_does_not_keep_a_generated_copy_of_an_existing_line():
    from acezero.utils.build_cost import changed_survival

    assert changed_survival("pass\n", "pass\npass\n", "pass\n") == {
        "generated_lines": 1,
        "surviving_lines": 0,
    }


def test_changed_survival_counts_non_spdx_lines_in_a_new_file():
    from acezero.utils.build_cost import changed_survival

    assert changed_survival(
        None,
        "x = 1\ny = 2\n# SPDX-License-Identifier: Apache-2.0\n",
        None,
    ) == {"generated_lines": 2, "surviving_lines": 0}


def test_feature_report_does_not_count_removed_build_lines_as_surviving():
    from datetime import datetime

    from acezero.utils.build_cost import feature_report

    snapshot = {
        "feature": "features/x.feature",
        "model": "m/1",
        "success": True,
        "started_at": "2026-11-08 09:00:00",
        "finished_at": "2026-11-08 09:00:00",
        "files": {
            "acezero/m.py": {
                "before": "a = 1\nb = 2\nc = 3\n",
                "after": "a = 1\nb = 2\nc = 3\nd = 4\ne = 5\n",
            }
        },
    }

    report = feature_report(
        snapshot,
        [],
        {"acezero/m.py": "a = 1\nb = 2\nc = 3\n"},
        now=datetime(2026, 11, 8),
    )

    assert report["files"] == {
        "acezero/m.py": {"generated_lines": 2, "surviving_lines": 0}
    }
    assert report["survival"] == 0.0


def test_feature_report_omits_unchanged_file_and_counts_new_file():
    from datetime import datetime

    from acezero.utils.build_cost import feature_report

    snapshot = {
        "feature": "features/x.feature",
        "success": True,
        "started_at": "2026-11-01 10:00:00",
        "finished_at": "2026-11-01 10:30:00",
        "files": {
            "acezero/same.py": {
                "before": "a = 1\n",
                "after": "a = 1\n",
            },
            "acezero/new.py": {
                "before": None,
                "after": "b = 1\n",
            },
        },
    }
    current_files = {
        "acezero/same.py": "a = 1\n",
        "acezero/new.py": "b = 1\n",
    }

    report = feature_report(
        snapshot,
        [],
        current_files,
        now=datetime(2026, 11, 8, 9, 0, 0),
    )

    assert report["files"] == {
        "acezero/new.py": {"generated_lines": 1, "surviving_lines": 1}
    }


def test_changed_survival_matches_each_surviving_copy_once():
    """Hand-written (MANUAL_CODE_CHANGE): [R14]'s min(), which no generated
    scenario pinned. Two generated copies with one left survive once."""
    from acezero.utils.build_cost import changed_survival

    assert changed_survival("", "x = 1\nx = 1\n", "x = 1\n") == {
        "generated_lines": 2, "surviving_lines": 1,
    }
    assert changed_survival("x = 1\n", "x = 1\nx = 1\nx = 1\n", "x = 1\nx = 1\n") == {
        "generated_lines": 2, "surviving_lines": 1,
    }
