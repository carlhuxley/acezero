# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_cycle_attempts_ignores_satisfied_cycles_and_non_cycle_events():
    import acezero.utils.cycle_routing as cycle_routing

    assert hasattr(cycle_routing, "cycle_attempts"), (
        "acezero.utils.cycle_routing must define cycle_attempts"
    )

    satisfied_cycle = {
        "event_type": "CYCLE_COMPLETED",
        "actor_id": "a/1",
        "payload": {
            "already_satisfied": True,
            "green_attempts": 1,
        },
    }
    pattern_learned = {
        "event_type": "PATTERN_LEARNED",
        "actor_id": "a/1",
        "payload": {},
    }

    assert cycle_routing.cycle_attempts(satisfied_cycle) == []
    assert cycle_routing.cycle_attempts(pattern_learned) == []


def test_cycle_attempts_preserves_attributed_models_and_passes_only_the_last():
    import acezero.utils.cycle_routing as cycle_routing

    assert hasattr(cycle_routing, "cycle_attempts"), (
        "acezero.utils.cycle_routing must define cycle_attempts"
    )

    event = {
        "event_type": "CYCLE_COMPLETED",
        "actor_id": "b/2",
        "payload": {
            "attempt_models": ["a/1", "a/1", "b/2"],
            "green_passed": True,
        },
    }

    assert cycle_routing.cycle_attempts(event) == [
        {"model": "a/1", "passed": False},
        {"model": "a/1", "passed": False},
        {"model": "b/2", "passed": True},
    ]


def test_task_type_for_classifies_new_edit_and_multi_file_cycles():
    import acezero.utils.cycle_routing as cycle_routing

    assert hasattr(cycle_routing, "task_type_for"), (
        "acezero.utils.cycle_routing must define task_type_for"
    )
    task_type_for = cycle_routing.task_type_for

    assert [
        task_type_for(impl_exists=False, edit_files=0),
        task_type_for(impl_exists=True, edit_files=0),
        task_type_for(impl_exists=False, edit_files=2),
        task_type_for(impl_exists=True, edit_files=1),
    ] == [
        "python/new",
        "python/edit",
        "python/new/multi",
        "python/edit/multi",
    ]


def test_validate_ladder_accepts_well_formed_provider_model_refs():
    import acezero.utils.cycle_routing as cycle_routing

    assert hasattr(cycle_routing, "validate_ladder"), (
        "acezero.utils.cycle_routing must define validate_ladder"
    )

    assert cycle_routing.validate_ladder(
        ["openrouter/qwen/qwen3-coder", "claude-cli/opus"]
    ) == []


def test_validate_ladder_reports_empty_invalid_duplicate_and_whitespace_entries():
    import acezero.utils.cycle_routing as cycle_routing

    assert hasattr(cycle_routing, "validate_ladder"), (
        "acezero.utils.cycle_routing must define validate_ladder"
    )

    empty_messages = cycle_routing.validate_ladder([])
    assert len(empty_messages) == 1
    assert "empty" in empty_messages[0].lower()

    messages = cycle_routing.validate_ladder(["opus", "a/b", "a/b", "x/ "])
    assert any("opus" in message for message in messages)
    assert any(
        "a/b" in message and "duplicate" in message.lower()
        for message in messages
    )
    assert any("x/ " in message for message in messages)


def test_cycle_attempts_expands_legacy_failed_green_attempts():
    import acezero.utils.cycle_routing as cycle_routing

    event = {
        "event_type": "CYCLE_COMPLETED",
        "actor_id": "a/1",
        "payload": {
            "green_attempts": 3,
            "success": False,
        },
    }

    assert cycle_routing.cycle_attempts(event) == [
        {"model": "a/1", "passed": False},
        {"model": "a/1", "passed": False},
        {"model": "a/1", "passed": False},
    ]


def test_model_stats_counts_attempts_and_passes_for_one_task_type():
    import acezero.utils.cycle_routing as cycle_routing

    assert hasattr(cycle_routing, "model_stats"), (
        "acezero.utils.cycle_routing must define model_stats"
    )

    events = [
        {
            "event_type": "CYCLE_COMPLETED",
            "actor_id": "b/2",
            "payload": {
                "task_type": "python/edit",
                "attempt_models": ["a/1", "b/2"],
                "green_passed": True,
            },
        },
        {
            "event_type": "CYCLE_COMPLETED",
            "actor_id": "a/1",
            "payload": {
                "task_type": "python/edit",
                "attempt_models": ["a/1"],
                "green_passed": True,
            },
        },
        {
            "event_type": "CYCLE_COMPLETED",
            "actor_id": "a/1",
            "payload": {
                "task_type": "python/new",
                "attempt_models": ["a/1"],
                "green_passed": False,
            },
        },
    ]

    assert cycle_routing.model_stats(events, "python/edit") == {
        "a/1": {"attempts": 2, "passes": 1},
        "b/2": {"attempts": 1, "passes": 1},
    }


def test_choose_start_uses_first_ladder_rung_when_there_is_no_history():
    import acezero.utils.cycle_routing as cycle_routing

    assert hasattr(cycle_routing, "choose_start"), (
        "acezero.utils.cycle_routing must define choose_start"
    )

    assert cycle_routing.choose_start(["a/1", "b/2", "c/3"], {}) == {
        "index": 0,
        "model": "a/1",
        "skipped": [],
        "reason": "no history",
    }


def test_choose_start_keeps_rung_with_too_few_samples():
    import acezero.utils.cycle_routing as cycle_routing

    assert hasattr(cycle_routing, "choose_start"), (
        "acezero.utils.cycle_routing must define choose_start"
    )

    result = cycle_routing.choose_start(
        ["a/1", "b/2"],
        {"a/1": {"attempts": 3, "passes": 0}},
    )

    assert result["model"] == "a/1"
    assert result["reason"] == "too few samples (3)"


def test_choose_start_skips_weak_rung_and_reports_selected_rate():
    import acezero.utils.cycle_routing as cycle_routing

    assert hasattr(cycle_routing, "choose_start"), (
        "acezero.utils.cycle_routing must define choose_start"
    )

    assert cycle_routing.choose_start(
        ["a/1", "b/2", "c/3"],
        {
            "a/1": {"attempts": 8, "passes": 1},
            "b/2": {"attempts": 6, "passes": 5},
        },
    ) == {
        "index": 1,
        "model": "b/2",
        "skipped": ["a/1"],
        "reason": "rate 0.75 over 6 attempts",
    }


def test_choose_start_uses_last_rung_when_every_rung_is_below_threshold():
    import acezero.utils.cycle_routing as cycle_routing

    assert hasattr(cycle_routing, "choose_start"), (
        "acezero.utils.cycle_routing must define choose_start"
    )

    assert cycle_routing.choose_start(
        ["a/1", "b/2"],
        {
            "a/1": {"attempts": 10, "passes": 0},
            "b/2": {"attempts": 10, "passes": 1},
        },
    ) == {
        "index": 1,
        "model": "b/2",
        "skipped": ["a/1", "b/2"],
        "reason": "every rung below threshold",
    }


def test_attempt_plan_repeats_each_rung_and_climbs_from_the_start():
    import acezero.utils.cycle_routing as cycle_routing

    assert hasattr(cycle_routing, "attempt_plan"), (
        "acezero.utils.cycle_routing must define attempt_plan"
    )

    attempt_plan = cycle_routing.attempt_plan
    ladder = ["a/1", "b/2", "c/3"]

    assert attempt_plan(ladder, 0) == ["a/1", "a/1", "b/2", "b/2"]
    assert attempt_plan(ladder, 0, attempts_per_rung=1) == [
        "a/1",
        "b/2",
        "c/3",
    ]
    assert attempt_plan(ladder, 2) == ["c/3", "c/3"]


def test_attempt_plan_rejects_zero_limits_and_out_of_range_start():
    import pytest

    import acezero.utils.cycle_routing as cycle_routing

    assert hasattr(cycle_routing, "attempt_plan"), (
        "acezero.utils.cycle_routing must define attempt_plan"
    )
    attempt_plan = cycle_routing.attempt_plan
    ladder = ["a/1", "b/2", "c/3"]

    with pytest.raises(ValueError):
        attempt_plan(ladder, 0, attempts_per_rung=0)

    with pytest.raises(ValueError):
        attempt_plan(ladder, 0, max_attempts=0)

    with pytest.raises(ValueError):
        attempt_plan(ladder, 3)


def test_attribution_credits_last_attempt_and_handles_no_attempts():
    import acezero.utils.cycle_routing as cycle_routing

    assert hasattr(cycle_routing, "attribution"), (
        "acezero.utils.cycle_routing must define attribution"
    )

    assert cycle_routing.attribution(["a/1", "b/2"], True) == {
        "attempt_models": ["a/1", "b/2"],
        "green_passed": True,
        "model": "b/2",
    }
    assert cycle_routing.attribution([], False)["model"] is None


def test_summarize_models_attributes_cycle_attempts_and_learned_bullets():
    import acezero.utils.cycle_routing as cycle_routing

    assert hasattr(cycle_routing, "summarize_models"), (
        "acezero.utils.cycle_routing must define summarize_models"
    )

    events = [
        {
            "event_type": "CYCLE_COMPLETED",
            "actor_id": "b/2",
            "payload": {
                "attempt_models": ["a/1", "b/2"],
                "green_passed": True,
            },
        },
        {
            "event_type": "PATTERN_LEARNED",
            "actor_id": "b/2",
            "payload": {"model": "b/2"},
        },
        {
            "event_type": "PATTERN_LEARNED",
            "actor_id": "a/1",
            "payload": {},
        },
    ]

    assert cycle_routing.summarize_models(events) == {
        "a/1": {"attempts": 1, "passes": 0, "bullets_learned": 1},
        "b/2": {"attempts": 1, "passes": 1, "bullets_learned": 1},
    }


# Hand-written: spec rules the scenarios above left untested.


def test_choose_start_honours_min_samples_and_threshold():
    from acezero.utils.cycle_routing import choose_start

    stats = {"a/1": {"attempts": 3, "passes": 0}}
    assert choose_start(["a/1", "b/2"], stats, min_samples=3)["skipped"] == ["a/1"]
    strong = {"a/1": {"attempts": 10, "passes": 6}}  # rate 7/12 = 0.58
    assert choose_start(["a/1", "b/2"], strong, threshold=0.6)["model"] == "b/2"


def test_choose_start_reports_no_history_for_an_unseen_rung_amid_other_stats():
    from acezero.utils.cycle_routing import choose_start

    stats = {"b/2": {"attempts": 9, "passes": 9}}
    assert choose_start(["a/1", "b/2"], stats)["reason"] == "no history"


def test_attempt_plan_honours_max_attempts_above_four():
    from acezero.utils.cycle_routing import attempt_plan

    ladder = ["a/1", "b/2", "c/3"]
    assert attempt_plan(ladder, 0, max_attempts=6) == ["a/1", "a/1", "b/2", "b/2", "c/3", "c/3"]
    assert attempt_plan(ladder, 0, max_attempts=10) == ["a/1", "a/1", "b/2", "b/2", "c/3", "c/3"]


def test_cycle_attempts_credits_the_last_attempt_whatever_the_actor_id():
    from acezero.utils.cycle_routing import cycle_attempts

    event = {
        "event_type": "CYCLE_COMPLETED",
        "actor_id": "a/1",
        "payload": {"attempt_models": ["a/1", "b/2"], "green_passed": True},
    }
    assert cycle_attempts(event) == [
        {"model": "a/1", "passed": False},
        {"model": "b/2", "passed": True},
    ]


def test_task_type_for_takes_keywords_only():
    import pytest

    from acezero.utils.cycle_routing import task_type_for

    with pytest.raises(TypeError):
        task_type_for(True, 0)
