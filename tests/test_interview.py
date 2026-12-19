# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_interview_role_skill_catalog_matches_fixed_contract():
    from acezero.utils.interview import ROLE_SKILLS, SKILLS

    assert SKILLS == (
        "red_exact",
        "red_self_contained",
        "green_new",
        "green_patch",
        "green_retry",
        "locate",
        "refactor_scope",
        "long_reply",
        "trace_format",
        "rule_following",
    )
    assert ROLE_SKILLS["refactor"] == (
        "refactor_scope",
        "green_patch",
        "long_reply",
    )
    assert ROLE_SKILLS["locate"] == ("locate",)
    assert all(skill in SKILLS for skills in ROLE_SKILLS.values() for skill in skills)


def test_task_result_averages_mixed_patch_checks():
    from acezero.utils.interview import task_result

    task = {
        "id": "patch-1",
        "skill": "green_patch",
        "checks": ["applied", "in_scope", "tests_pass"],
    }

    assert task_result(
        task,
        {"applied": True, "in_scope": False, "tests_pass": 0.5},
        cost_usd=0.01,
        seconds=12.0,
    ) == {
        "id": "patch-1",
        "skill": "green_patch",
        "score": 0.5,
        "passed": False,
        "missing": [],
        "failed": ["in_scope", "tests_pass"],
        "cost_usd": 0.01,
        "seconds": 12.0,
    }


def test_task_result_lists_missing_in_scope_check_and_ignores_extra_check():
    from acezero.utils.interview import task_result

    task = {
        "id": "patch-1",
        "skill": "green_patch",
        "checks": ["applied", "in_scope", "tests_pass"],
    }

    result = task_result(
        task,
        {"tests_pass": True, "applied": 1, "extra": False},
        cost_usd=0.0,
        seconds=1.0,
    )

    assert result["score"] == 0.667
    assert result["missing"] == ["in_scope"]
    assert result["passed"] is False


def test_task_result_requires_perfect_clamped_checks_to_pass():
    from acezero.utils.interview import task_result

    task = {
        "id": "patch-1",
        "skill": "green_patch",
        "checks": ["applied", "in_scope", "tests_pass"],
    }

    assert task_result(
        task,
        {"applied": True, "in_scope": 1.0, "tests_pass": True},
        cost_usd=0.0,
        seconds=0.0,
    )["passed"] is True
    assert task_result(
        task,
        {"applied": True, "in_scope": 1.5, "tests_pass": -2},
        cost_usd=0.0,
        seconds=0.0,
    )["score"] == 0.667


def test_task_result_rejects_unknown_skill_and_empty_checks():
    import pytest

    from acezero.utils.interview import task_result

    with pytest.raises(ValueError):
        task_result(
            {"id": "x", "skill": "juggling", "checks": ["ok"]},
            {"ok": True},
            cost_usd=0.0,
            seconds=0.0,
        )

    with pytest.raises(ValueError):
        task_result(
            {"id": "x", "skill": "locate", "checks": []},
            {},
            cost_usd=0.0,
            seconds=0.0,
        )


def test_model_profile_averages_small_version_one_skill_results():
    from acezero.utils.interview import model_profile, task_result

    results = [
        task_result(
            {"id": "p1", "skill": "green_patch", "checks": ["ok"]},
            {"ok": 1},
            cost_usd=0.010,
            seconds=20,
        ),
        task_result(
            {"id": "p2", "skill": "green_patch", "checks": ["ok"]},
            {"ok": 0.5},
            cost_usd=0.020,
            seconds=30,
        ),
        task_result(
            {"id": "r1", "skill": "refactor_scope", "checks": ["ok"]},
            {"ok": 0.25},
            cost_usd=0.005,
            seconds=10,
        ),
        task_result(
            {"id": "l1", "skill": "locate", "checks": ["ok"]},
            {"ok": 0.9},
            cost_usd=0.001,
            seconds=5,
        ),
    ]

    profile = model_profile("small", 1, results)

    assert profile["skills"]["green_patch"] == {
        "score": 0.75,
        "tasks": 2,
        "passed": 1,
        "cost_usd": 0.03,
        "seconds": 50.0,
        "failed_checks": {"ok": 1},
    }
    assert profile["score"] == 0.633
    assert profile["cost_usd"] == 0.036
    assert profile["seconds"] == 65.0
    assert profile["strengths"] == ["locate"]
    assert profile["weaknesses"] == ["refactor_scope"]
    assert "red_exact" not in profile["skills"]


def test_model_profile_rejects_empty_results_for_version_one():
    import pytest

    from acezero.utils.interview import model_profile

    with pytest.raises(ValueError):
        model_profile("m", 1, [])


def test_pick_model_chooses_cheapest_qualifying_version_two_refactor_profile():
    from acezero.utils.interview import model_profile, pick_model, task_result

    def build_profile(model, skill_scores, cost):
        results = [
            task_result(
                {"id": f"{model}-{skill}", "skill": skill, "checks": ["ok"]},
                {"ok": score},
                cost_usd=cost,
                seconds=1,
            )
            for skill, score in skill_scores.items()
        ]
        return model_profile(model, 2, results)

    big = build_profile(
        "big",
        {
            "refactor_scope": 1,
            "green_patch": 1,
            "long_reply": 1,
        },
        0.05,
    )
    small = build_profile(
        "small",
        {
            "refactor_scope": 0.9,
            "green_patch": 0.8,
            "long_reply": 1,
            "locate": 0.2,
        },
        0.01,
    )

    assert pick_model([big, small], "refactor") == "small"
    assert pick_model([big, small], "refactor", min_score=0.85) == "big"
    assert pick_model([big, small], "locate") is None


def test_pick_model_requires_extra_trace_skill_when_requested():
    from acezero.utils.interview import model_profile, pick_model, task_result

    def build_profile(model, rows):
        results = [
            task_result(
                {"id": task_id, "skill": skill, "checks": ["ok"]},
                {"ok": score},
                cost_usd=cost,
                seconds=seconds,
            )
            for task_id, skill, score, cost, seconds in rows
        ]
        return model_profile(model, 1, results)

    small = build_profile("small", [("a", "locate", 1, 0.01, 1)])
    traced = build_profile(
        "traced",
        [
            ("a", "locate", 1, 0.02, 1),
            ("b", "trace_format", 1, 0.02, 1),
        ],
    )

    assert pick_model([small, traced], "locate") == "small"
    assert pick_model(
        [small, traced], "locate", require=("trace_format",)
    ) == "traced"


def test_pick_model_ignores_stale_cheap_profile_and_breaks_ties_by_name():
    from acezero.utils.interview import model_profile, pick_model, task_result

    def build_profile(model, version, cost):
        result = task_result(
            {"id": f"{model}-locate", "skill": "locate", "checks": ["ok"]},
            {"ok": 1},
            cost_usd=cost,
            seconds=1,
        )
        return model_profile(model, version, [result])

    old = build_profile("old", 1, 0.001)
    beta = build_profile("beta", 2, 0.01)
    alpha = build_profile("alpha", 2, 0.01)

    assert pick_model([old, beta, alpha], "locate") == "alpha"


def test_pick_model_rejects_unknown_juggler_role_without_profiles():
    import pytest

    from acezero.utils.interview import pick_model

    with pytest.raises(ValueError):
        pick_model([], "juggler")


def test_within_budget_respects_total_and_custom_cap():
    from acezero.utils.interview import within_budget

    assert within_budget(0.90, 0.10) is True
    assert within_budget(0.95, 0.10) is False
    assert within_budget(0.0, 0.5, cap=0.25) is False


def test_compare_table_formats_luna_and_ministral_v1_profiles():
    from acezero.utils.interview import compare_table, model_profile, task_result

    luna = model_profile(
        "luna",
        1,
        [
            task_result(
                {"id": "luna-green-patch", "skill": "green_patch", "checks": ["ok"]},
                {"ok": 1},
                cost_usd=0.20,
                seconds=1,
            ),
            task_result(
                {"id": "luna-locate", "skill": "locate", "checks": ["ok"]},
                {"ok": 0.75},
                cost_usd=0.10,
                seconds=1,
            ),
        ],
    )
    ministral = model_profile(
        "ministral-8b",
        1,
        [
            task_result(
                {
                    "id": "ministral-green-patch",
                    "skill": "green_patch",
                    "checks": ["ok"],
                },
                {"ok": 0.5},
                cost_usd=0.02,
                seconds=1,
            ),
        ],
    )

    assert compare_table([luna, ministral]) == (
        "             luna    ministral-8b\n"
        "green_patch  1.00    0.50\n"
        "locate       0.75    -\n"
        "score        0.88    0.50\n"
        "cost         $0.30   $0.02\n"
    )


def test_interview_module_source_contains_no_import_statements():
    import ast
    import inspect

    import acezero.utils.interview

    source = inspect.getsource(acezero.utils.interview)
    tree = ast.parse(source)

    assert not any(
        isinstance(node, (ast.Import, ast.ImportFrom))
        for node in ast.walk(tree)
    )


def test_compare_table_marks_claude_refactor_scope_runs_below_plan():
    from acezero.utils.interview import compare_table, model_profile, task_result

    claude = model_profile(
        "claude",
        1,
        [
            task_result(
                {"id": "claude-refactor-1", "skill": "refactor_scope", "checks": ["ok"]},
                {"ok": 0.5},
                cost_usd=0.04,
                seconds=1,
            ),
            task_result(
                {"id": "claude-refactor-2", "skill": "refactor_scope", "checks": ["ok"]},
                {"ok": 0.5},
                cost_usd=0.04,
                seconds=1,
            ),
            task_result(
                {"id": "claude-locate", "skill": "locate", "checks": ["ok"]},
                {"ok": 1},
                cost_usd=0.01,
                seconds=1,
            ),
        ],
    )
    claude["planned"] = {"refactor_scope": 3, "locate": 1}

    luna = model_profile(
        "luna",
        1,
        [
            task_result(
                {"id": "luna-locate", "skill": "locate", "checks": ["ok"]},
                {"ok": 1},
                cost_usd=0.01,
                seconds=1,
            ),
        ],
    )

    assert compare_table([claude, luna]) == (
        "                claude      luna\n"
        "locate          1.00        1.00\n"
        "refactor_scope  0.50 (2/3)  -\n"
        "score           0.75        1.00\n"
        "cost            $0.09       $0.01\n"
    )


def test_pick_model_excludes_refactor_profile_with_any_failed_in_scope_check():
    from acezero.utils.interview import (
        ROLE_MUST_PASS,
        model_profile,
        pick_model,
        task_result,
    )

    refactor_task = {
        "id": "s2",
        "skill": "refactor_scope",
        "checks": ["tests_pass", "in_scope", "changed", "dedup"],
    }
    passing_refactor = {"tests_pass": True, "in_scope": True, "changed": True, "dedup": True}

    drifty = model_profile(
        "drifty",
        1,
        [
            task_result(
                refactor_task,
                passing_refactor,
                cost_usd=0.001,
                seconds=1.0,
            ),
            task_result(
                refactor_task,
                passing_refactor,
                cost_usd=0.001,
                seconds=1.0,
            ),
            task_result(
                refactor_task,
                {"tests_pass": True, "in_scope": False, "changed": True, "dedup": True},
                cost_usd=0.001,
                seconds=1.0,
            ),
            task_result(
                {"id": "p", "skill": "green_patch", "checks": ["tests_pass"]},
                {"tests_pass": True},
                cost_usd=0.001,
                seconds=1.0,
            ),
            task_result(
                {"id": "l", "skill": "long_reply", "checks": ["tests_pass"]},
                {"tests_pass": True},
                cost_usd=0.001,
                seconds=1.0,
            ),
        ],
    )
    steady = model_profile(
        "steady",
        1,
        [
            task_result(
                refactor_task,
                passing_refactor,
                cost_usd=0.01,
                seconds=1.0,
            ),
            task_result(
                {"id": "p", "skill": "green_patch", "checks": ["tests_pass"]},
                {"tests_pass": True},
                cost_usd=0.01,
                seconds=1.0,
            ),
            task_result(
                {"id": "l", "skill": "long_reply", "checks": ["tests_pass"]},
                {"tests_pass": True},
                cost_usd=0.01,
                seconds=1.0,
            ),
        ],
    )

    assert drifty["skills"]["refactor_scope"]["score"] == 0.917
    assert drifty["skills"]["refactor_scope"]["failed_checks"] == {"in_scope": 1}
    assert pick_model([drifty, steady], "refactor") == "steady"
    assert pick_model([drifty, steady], "refactor", must_pass=()) == "drifty"
    assert ROLE_MUST_PASS == {"red": ("passes_reference",), "refactor": ("in_scope",)}


def test_pick_model_accepts_legacy_refactor_profile_without_failed_checks():
    from acezero.utils.interview import pick_model

    old = {
        "model": "old",
        "version": 1,
        "skills": {
            "refactor_scope": {"score": 1.0, "cost_usd": 0.001},
            "green_patch": {"score": 1.0, "cost_usd": 0.001},
            "long_reply": {"score": 1.0, "cost_usd": 0.001},
        },
    }

    assert pick_model([old], "refactor") == "old"
