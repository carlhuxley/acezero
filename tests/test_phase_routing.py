# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import pytest

from acezero.utils import cycle_routing, phase_routing
from acezero.utils.phase_routing import (
    PHASES,
    cap_top_rung,
    refactor_continues,
    refactor_outcome,
    rung_for,
    validate_phase_models,
)


def test_phase_routing_phases_are_red_green_refactor():
    assert PHASES == ("red", "green", "refactor")


def test_validate_phase_models_accepts_valid_red_and_refactor_ladders():
    result = validate_phase_models({"red": ["a/x", "b/y"], "refactor": ["a/x"]})
    assert type(result) is list and result == []


def test_validate_phase_models_rejects_locate_phase():
    assert validate_phase_models({"locate": ["a/x"]}) == [
        "phase_models: 'locate' is not a phase ace tdd runs (red, green, refactor)"
    ]


def test_validate_phase_models_rejects_empty_green_ladder():
    assert validate_phase_models({"green": []}) == [
        "phase_models.green: ladder must not be empty"
    ]


def test_validate_phase_models_rejects_list_input():
    assert validate_phase_models(["a/x"]) == [
        "phase_models must be a mapping of phase to ladder"
    ]


def test_rung_for_steps_up_and_stays_on_the_last_rung():
    assert rung_for(["a/x", "b/y"], 0) == "a/x"
    assert rung_for(["a/x", "b/y"], 1) == "b/y"
    assert rung_for(["a/x", "b/y"], 5) == "b/y"


def test_rung_for_rejects_empty_ladders_and_negative_attempts():
    with pytest.raises(ValueError):
        rung_for([], 0)

    with pytest.raises(ValueError):
        rung_for(["a/x"], -1)


def test_refactor_outcome_classifies_noop_skipped_kept_and_failed_results():
    assert refactor_outcome(True, "REFACTOR: no changes proposed") == "no-op"
    assert refactor_outcome(
        True,
        "REFACTOR skipped (patch did not apply: no match); GREEN code kept",
    ) == "skipped"
    assert refactor_outcome(True, "4 passed") == "kept"
    assert refactor_outcome(False, "1 failed") == "failed"


def test_refactor_continues_only_retries_skipped_or_failed_outcomes():
    assert refactor_continues("skipped") is True
    assert refactor_continues("failed") is True
    assert refactor_continues("kept") is False
    assert refactor_continues("no-op") is False

    with pytest.raises(ValueError):
        refactor_continues("other")


def test_cap_top_rung_preserves_plan_below_cap_and_when_cap_is_zero():
    assert cap_top_rung(
        ["a/x", "a/x", "b/y", "c/z"], ["a/x", "b/y", "c/z"], 3, 4
    ) == ["a/x", "a/x", "b/y", "c/z"]
    assert cap_top_rung(
        ["a/x", "c/z"], ["a/x", "b/y", "c/z"], 9, 0
    ) == ["a/x", "c/z"]


def test_cap_top_rung_drops_top_rung_at_exact_cycle_cap():
    assert cap_top_rung(
        ["a/x", "a/x", "b/y", "c/z"], ["a/x", "b/y", "c/z"], 4, 4
    ) == ["a/x", "a/x", "b/y"]


def test_cap_top_rung_falls_back_below_top_and_preserves_single_rung():
    assert cap_top_rung(["c/z", "c/z"], ["a/x", "b/y", "c/z"], 4, 4) == ["b/y"]
    assert cap_top_rung(["a/x"], ["a/x"], 4, 4) == ["a/x"]


def test_trace_warnings_names_green_rungs_with_low_trace_format_scores():
    assert phase_routing.trace_warnings(
        ["a/x", "b/y", "c/z"],
        [
            {"model": "a/x", "skills": {"trace_format": {"score": 0.0}}},
            {"model": "b/y", "skills": {"trace_format": {"score": 1.0}}},
        ],
        trace=True,
    ) == [
        "a/x: its interview scored 0.00 on trace_format, and cognitive_trace is on"
    ]


def test_trace_warnings_returns_empty_list_when_trace_is_disabled():
    assert phase_routing.trace_warnings(
        ["a/x"],
        [{"model": "a/x", "skills": {"trace_format": {"score": 0.0}}}],
        trace=False,
    ) == []


def test_phase_ladder_validation_matches_cycle_routing():
    assert validate_phase_models({"red": ["nomodel"]}) == [
        "phase_models.red: ladder[0] 'nomodel' must be a provider/model reference"
    ]
    assert validate_phase_models({"refactor": ["a/x", "a/x"]}) == [
        "phase_models.refactor: ladder[1] duplicate provider/model reference 'a/x'"
    ]
    assert phase_routing.validate_ladder is cycle_routing.validate_ladder
