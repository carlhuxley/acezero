# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for acezero/utils/curated_rules.py (features/curated_rules.feature).

Stdlib only: nothing here may import acezero.playbook.*, acezero.retrieval.*,
acezero.agents.* or acezero.audit.*, which ACE's sandbox cannot import.
"""
import pytest

import acezero.utils.curated_rules as curated_rules


def test_is_curated_matches_tag_membership_with_missing_or_none_tags():
    bullets = [
        {"tags": ["curated"]},
        {"tags": ["needs-review", "curated"]},
        {"tags": []},
        {"tags": None},
        {},
    ]

    assert [curated_rules.is_curated(bullet) for bullet in bullets] == [
        True,
        True,
        False,
        False,
        False,
    ]


def test_curated_guidance_orders_curated_bullets_by_green_section():
    bullets = [
        {
            "id": "b1",
            "section": "code_snippets",
            "content": "content b1",
            "tags": ["curated"],
            "helpful_count": 0,
            "harmful_count": 0,
        },
        {
            "id": "b2",
            "section": "strategies_and_hard_rules",
            "content": "content b2",
            "tags": [],
            "helpful_count": 0,
            "harmful_count": 0,
        },
        {
            "id": "b3",
            "section": "strategies_and_hard_rules",
            "content": "content b3",
            "tags": ["curated"],
            "helpful_count": 0,
            "harmful_count": 0,
        },
        {
            "id": "b4",
            "section": "domain_knowledge",
            "content": "content b4",
            "tags": ["curated"],
            "helpful_count": 0,
            "harmful_count": 0,
        },
        {
            "id": "b5",
            "section": "strategies_and_hard_rules",
            "content": "content b5",
            "tags": ["curated"],
            "helpful_count": 0,
            "harmful_count": 0,
        },
    ]

    assert curated_rules.curated_guidance(bullets) == {
        "served": [
            {"id": "b3", "content": "content b3"},
            {"id": "b5", "content": "content b5"},
            {"id": "b1", "content": "content b1"},
            {"id": "b4", "content": "content b4"},
        ],
        "overflow": [],
    }


def test_curated_guidance_excludes_test_assertion_rules_but_serves_strategies():
    bullets = [
        {
            "id": "t1",
            "section": "test_assertion_rules",
            "content": "t1",
            "tags": ["curated"],
            "helpful_count": 0,
            "harmful_count": 0,
        },
        {
            "id": "s1",
            "section": "strategies_and_hard_rules",
            "content": "s1",
            "tags": ["curated"],
            "helpful_count": 0,
            "harmful_count": 0,
        },
    ]

    assert curated_rules.curated_guidance(bullets) == {
        "served": [{"id": "s1", "content": "s1"}],
        "overflow": [],
    }


def test_curated_guidance_budget_overflow_does_not_skip_later_short_bullets():
    bullets = [
        {
            "id": "a",
            "section": "strategies_and_hard_rules",
            "content": "a" * 30,
            "tags": ["curated"],
            "helpful_count": 0,
            "harmful_count": 0,
        },
        {
            "id": "b",
            "section": "strategies_and_hard_rules",
            "content": "b" * 30,
            "tags": ["curated"],
            "helpful_count": 0,
            "harmful_count": 0,
        },
        {
            "id": "c",
            "section": "strategies_and_hard_rules",
            "content": "c" * 5,
            "tags": ["curated"],
            "helpful_count": 0,
            "harmful_count": 0,
        },
    ]

    assert curated_rules.curated_guidance(bullets, max_chars=40) == {
        "served": [{"id": "a", "content": "a" * 30}],
        "overflow": ["b", "c"],
    }


def test_curated_guidance_rejects_zero_character_budget():
    with pytest.raises(ValueError):
        curated_rules.curated_guidance([], max_chars=0)


def test_merge_guidance_deduplicates_ranked_ids_without_mutating_inputs():
    curated = [
        {"id": "c1", "content": "C1"},
        {"id": "c2", "content": "C2"},
    ]
    ranked = [
        {"id": "r1", "content": "R1"},
        {"id": "c2", "content": "C2"},
        {"id": "r2", "content": "R2"},
    ]

    merged = curated_rules.merge_guidance(curated, ranked)

    assert [item["id"] for item in merged] == ["c1", "c2", "r1", "r2"]
    assert curated == [
        {"id": "c1", "content": "C1"},
        {"id": "c2", "content": "C2"},
    ]
    assert ranked == [
        {"id": "r1", "content": "R1"},
        {"id": "c2", "content": "C2"},
        {"id": "r2", "content": "R2"},
    ]


def test_evictable_preserves_curated_rules_and_applies_feedback_counts():
    bullets = [
        {
            "tags": ["curated"],
            "helpful_count": 0,
            "harmful_count": 3,
        },
        {
            "tags": [],
            "helpful_count": 0,
            "harmful_count": 0,
        },
        {
            "tags": [],
            "helpful_count": 2,
            "harmful_count": 1,
        },
        {
            "tags": [],
        },
    ]

    assert [curated_rules.evictable(bullet) for bullet in bullets] == [
        False,
        True,
        False,
        True,
    ]


def test_curated_hashes_include_unique_directive_learnings_only():
    events = [
        {
            "event_type": "PATTERN_LEARNED",
            "payload": {
                "source": "curation_directive",
                "content_hash": "h1",
            },
        },
        {
            "event_type": "PATTERN_LEARNED",
            "payload": {"content_hash": "h2"},
        },
        {
            "event_type": "PLAYBOOK_BULLET_DEPRECATED",
            "payload": {"content_hash": "h3"},
        },
        {
            "event_type": "PATTERN_LEARNED",
            "payload": {
                "source": "curation_directive",
                "content_hash": "h4",
            },
        },
        {
            "event_type": "PATTERN_LEARNED",
            "payload": {
                "source": "curation_directive",
                "content_hash": "h1",
            },
        },
    ]

    assert curated_rules.curated_hashes(events) == ["h1", "h4"]


# Hand-written: the two scenarios whose cycles were "already satisfied"
# kept no test, and spec rules the scenarios above left untested.


def _curated(bullet_id, section, content, tags=("curated",)):
    return {"id": bullet_id, "section": section, "content": content, "tags": list(tags)}


def test_curated_guidance_serves_a_bullet_that_fits_the_budget_exactly():
    bullets = [
        _curated("a", "strategies_and_hard_rules", "a" * 20),
        _curated("b", "strategies_and_hard_rules", "b" * 20),
    ]
    assert curated_rules.curated_guidance(bullets, max_chars=40) == {
        "served": [{"id": "a", "content": "a" * 20}, {"id": "b", "content": "b" * 20}],
        "overflow": [],
    }


def test_curated_guidance_with_no_curated_bullets_gives_empty_lists():
    uncurated = [_curated("s1", "strategies_and_hard_rules", "s1", tags=())]
    assert curated_rules.curated_guidance([]) == {"served": [], "overflow": []}
    assert curated_rules.curated_guidance(uncurated) == {"served": [], "overflow": []}


def test_constants_name_the_tag_and_every_green_section_in_order():
    assert curated_rules.CURATED_TAG == "curated"
    assert curated_rules.GREEN_SECTIONS == (
        "strategies_and_hard_rules",
        "code_snippets",
        "troubleshooting",
        "domain_knowledge",
    )


def test_curated_troubleshooting_bullets_are_served_in_section_order():
    bullets = [
        _curated("d1", "domain_knowledge", "d1"),
        _curated("t1", "troubleshooting", "t1"),
        _curated("c1", "code_snippets", "c1"),
    ]
    served = curated_rules.curated_guidance(bullets)["served"]
    assert [entry["id"] for entry in served] == ["c1", "t1", "d1"]


def test_default_budget_is_4000_characters():
    bullets = [
        _curated("a", "strategies_and_hard_rules", "a" * 4000),
        _curated("b", "strategies_and_hard_rules", "b"),
    ]
    assert curated_rules.curated_guidance(bullets) == {
        "served": [{"id": "a", "content": "a" * 4000}],
        "overflow": ["b"],
    }


def test_max_chars_is_keyword_only():
    with pytest.raises(TypeError):
        curated_rules.curated_guidance([], 40)


def test_is_curated_requires_exact_tag_membership():
    bullets = [
        {"tags": ["curated-extra"]},
        {"tags": ["needs-curated-review"]},
        {"tags": ["curated", "curated-extra"]},
    ]

    assert [curated_rules.is_curated(bullet) for bullet in bullets] == [
        False,
        False,
        True,
    ]


def test_curated_test_rules_stop_at_budget_without_skipping_later_bullets():
    assert hasattr(curated_rules, "curated_test_rules")
    bullets = [
        _curated("a", "test_assertion_rules", "a" * 30),
        _curated("b", "test_assertion_rules", "b" * 30),
        _curated("c", "test_assertion_rules", "c" * 5),
    ]

    assert curated_rules.curated_test_rules(bullets, max_chars=40) == {
        "served": [{"id": "a", "content": "a" * 30}],
        "overflow": ["b", "c"],
    }


def test_curated_test_rules_serves_curated_test_assertions_in_playbook_order():
    bullets = [
        _curated("t1", "test_assertion_rules", "first"),
        _curated("s1", "strategies_and_hard_rules", "green rule"),
        _curated("t2", "test_assertion_rules", "uncurated", tags=()),
        _curated("t3", "test_assertion_rules", "last"),
    ]

    assert curated_rules.curated_test_rules(bullets) == {
        "served": [
            {"id": "t1", "content": "first"},
            {"id": "t3", "content": "last"},
        ],
        "overflow": [],
    }


def test_curated_guidance_overflow_from_first_bullet_does_not_serve_later_bullets():
    bullets = [
        _curated("oversized", "strategies_and_hard_rules", "x" * 41),
        _curated("short", "strategies_and_hard_rules", "y"),
    ]

    assert curated_rules.curated_guidance(bullets, max_chars=40) == {
        "served": [],
        "overflow": ["oversized", "short"],
    }


def test_curated_test_rules_serves_bullets_that_fit_the_budget_exactly():
    bullets = [
        _curated("a", "test_assertion_rules", "a" * 20),
        _curated("b", "test_assertion_rules", "b" * 20),
    ]

    assert curated_rules.curated_test_rules(bullets, max_chars=40) == {
        "served": [{"id": "a", "content": "a" * 20}, {"id": "b", "content": "b" * 20}],
        "overflow": [],
    }


def test_curated_test_rules_rejects_zero_character_budget():
    with pytest.raises(ValueError):
        curated_rules.curated_test_rules([], max_chars=0)


def test_curated_guidance_rejects_negative_character_budget():
    with pytest.raises(ValueError):
        curated_rules.curated_guidance([], max_chars=-1)


def test_curated_test_rules_ignores_other_sections_and_returns_empty_results():
    uncurated_test = [_curated("t1", "test_assertion_rules", "plain rule", tags=())]
    curated_green = [_curated("s1", "strategies_and_hard_rules", "green rule")]

    assert curated_rules.curated_test_rules([]) == {"served": [], "overflow": []}
    assert curated_rules.curated_test_rules(uncurated_test) == {
        "served": [],
        "overflow": [],
    }
    assert curated_rules.curated_test_rules(curated_green) == {
        "served": [],
        "overflow": [],
    }


def test_curated_bullet_without_feedback_counts_is_not_evictable():
    bullet = _curated("reviewed", "strategies_and_hard_rules", "keep this rule")

    assert curated_rules.evictable(bullet) is False


def test_curated_hashes_ignore_directive_sources_on_non_learning_events():
    events = [
        {
            "event_type": "PLAYBOOK_BULLET_DEPRECATED",
            "payload": {
                "source": "curation_directive",
                "content_hash": "deprecated-hash",
            },
        },
        {
            "event_type": "PATTERN_LEARNED",
            "payload": {
                "source": "curation_directive",
                "content_hash": "learned-hash",
            },
        },
    ]

    assert curated_rules.curated_hashes(events) == ["learned-hash"]


def test_curated_test_rules_preserves_bullets_and_tags_when_serving():
    bullets = [
        _curated("t1", "test_assertion_rules", "reviewed rule"),
        _curated("s1", "strategies_and_hard_rules", "green rule"),
    ]
    original = [
        {"id": "t1", "section": "test_assertion_rules", "content": "reviewed rule", "tags": ["curated"]},
        {"id": "s1", "section": "strategies_and_hard_rules", "content": "green rule", "tags": ["curated"]},
    ]

    result = curated_rules.curated_test_rules(bullets)

    assert result == {
        "served": [{"id": "t1", "content": "reviewed rule"}],
        "overflow": [],
    }
    assert bullets == original


def test_curated_test_rules_counts_unicode_characters_not_encoded_bytes():
    bullets = [_curated("unicode", "test_assertion_rules", "🙂" * 12)]

    assert curated_rules.curated_test_rules(bullets, max_chars=12) == {
        "served": [{"id": "unicode", "content": "🙂" * 12}],
        "overflow": [],
    }


def test_curated_test_rules_rejects_negative_character_budget():
    with pytest.raises(ValueError):
        curated_rules.curated_test_rules([], max_chars=-1)


def test_curated_test_rules_ignores_bullets_with_missing_or_none_tags():
    bullets = [
        {
            "id": "missing-tags",
            "section": "test_assertion_rules",
            "content": "not curated",
        },
        {
            "id": "none-tags",
            "section": "test_assertion_rules",
            "content": "also not curated",
            "tags": None,
        },
        _curated("reviewed", "test_assertion_rules", "curated rule"),
    ]

    assert curated_rules.curated_test_rules(bullets) == {
        "served": [{"id": "reviewed", "content": "curated rule"}],
        "overflow": [],
    }


def test_curated_test_rules_rejects_fractional_budget_below_one():
    with pytest.raises(ValueError):
        curated_rules.curated_test_rules([], max_chars=0.5)


def test_curated_guidance_serves_code_snippets_and_excludes_test_section():
    bullets = [
        _curated("t1", "test_assertion_rules", "test rule"),
        _curated("c1", "code_snippets", "code rule"),
    ]

    result = curated_rules.curated_guidance(bullets)

    assert result == {"served": [{"id": "c1", "content": "code rule"}], "overflow": []}
    assert curated_rules.TEST_SECTION == "test_assertion_rules"
    assert curated_rules.TEST_SECTION not in curated_rules.GREEN_SECTIONS
