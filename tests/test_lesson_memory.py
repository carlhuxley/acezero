# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for acezero/utils/lesson_memory.py (features/lesson_memory.feature)."""

import inspect

from acezero.utils.lesson_memory import cosine, rejected_lessons_prompt, tombstone_match


def test_cosine_identical_unit_embeddings_rounds_to_one():
    assert round(cosine(a=[1.0, 0.0], b=[1.0, 0.0]), 3) == 1.0


def test_cosine_orthogonal_unit_embeddings_rounds_to_zero():
    assert round(cosine(a=[1.0, 0.0], b=[0.0, 1.0]), 3) == 0.0


def test_cosine_diagonal_to_axis_embedding_rounds_to_sqrt_half():
    assert round(cosine(a=[1.0, 1.0], b=[1.0, 0.0]), 3) == 0.707


def test_cosine_opposite_unit_embeddings_rounds_to_negative_one():
    assert round(cosine(a=[1.0, 0.0], b=[-1.0, 0.0]), 3) == -1.0


def test_cosine_empty_embeddings_rounds_to_zero():
    assert round(cosine(a=[], b=[]), 3) == 0.0


def test_cosine_zero_vector_against_axis_rounds_to_zero():
    assert round(cosine(a=[0.0, 0.0], b=[1.0, 0.0]), 3) == 0.0


def test_cosine_mismatched_embedding_lengths_rounds_to_zero():
    assert round(cosine(a=[1.0, 0.0], b=[1.0, 0.0, 0.0]), 3) == 0.0


def test_tombstone_match_selects_highest_similarity_in_requested_section():
    tombstones = [
        {"id": "ctx-1", "section": "s", "content": "a", "reason": "r1", "embedding": [1.0, 0.0]},
        {"id": "ctx-2", "section": "s", "content": "b", "reason": "r2", "embedding": [0.8, 0.6]},
        {"id": "ctx-3", "section": "other", "content": "c", "reason": "r3", "embedding": [0.0, 1.0]},
    ]
    assert tombstone_match(
        embedding=[1.0, 0.0],
        section="s",
        tombstones=tombstones,
        threshold=0.75,
    ) == {"id": "ctx-1", "section": "s", "content": "a", "reason": "r1", "embedding": [1.0, 0.0]}


def test_tombstone_match_selects_closest_tombstone_over_earlier_qualifying_match():
    T1 = {"id": "ctx-1", "section": "s", "content": "a", "reason": "r1", "embedding": [1.0, 0.0]}
    T2 = {"id": "ctx-2", "section": "s", "content": "b", "reason": "r2", "embedding": [0.8, 0.6]}
    T3 = {"id": "ctx-3", "section": "other", "content": "c", "reason": "r3", "embedding": [0.0, 1.0]}

    result = tombstone_match(
        embedding=[0.8, 0.6],
        section="s",
        tombstones=[T1, T2, T3],
        threshold=0.75,
    )

    assert result == T2


def test_tombstone_match_selects_t2_for_embedding_pointing_between_candidates():
    T1 = {"id": "ctx-1", "section": "s", "content": "a", "reason": "r1", "embedding": [1.0, 0.0]}
    T2 = {"id": "ctx-2", "section": "s", "content": "b", "reason": "r2", "embedding": [0.8, 0.6]}
    T3 = {"id": "ctx-3", "section": "other", "content": "c", "reason": "r3", "embedding": [0.0, 1.0]}

    assert tombstone_match(
        embedding=[0.6, 0.8],
        section="s",
        tombstones=[T1, T2, T3],
        threshold=0.75,
    ) == T2


def test_tombstone_match_returns_none_when_only_other_section_matches():
    T1 = {"id": "ctx-1", "section": "s", "content": "a", "reason": "r1", "embedding": [1.0, 0.0]}
    T2 = {"id": "ctx-2", "section": "s", "content": "b", "reason": "r2", "embedding": [0.8, 0.6]}
    T3 = {"id": "ctx-3", "section": "other", "content": "c", "reason": "r3", "embedding": [0.0, 1.0]}

    assert tombstone_match(
        embedding=[0.0, 1.0],
        section="s",
        tombstones=[T1, T2, T3],
        threshold=0.75,
    ) is None


def test_tombstone_match_returns_t3_for_matching_other_section():
    T1 = {"id": "ctx-1", "section": "s", "content": "a", "reason": "r1", "embedding": [1.0, 0.0]}
    T2 = {"id": "ctx-2", "section": "s", "content": "b", "reason": "r2", "embedding": [0.8, 0.6]}
    T3 = {"id": "ctx-3", "section": "other", "content": "c", "reason": "r3", "embedding": [0.0, 1.0]}

    assert tombstone_match(
        embedding=[0.0, 1.0],
        section="other",
        tombstones=[T1, T2, T3],
        threshold=0.75,
    ) == T3


def test_tombstone_match_returns_none_when_requested_section_has_no_tombstones():
    T1 = {"id": "ctx-1", "section": "s", "content": "a", "reason": "r1", "embedding": [1.0, 0.0]}
    T2 = {"id": "ctx-2", "section": "s", "content": "b", "reason": "r2", "embedding": [0.8, 0.6]}
    T3 = {"id": "ctx-3", "section": "other", "content": "c", "reason": "r3", "embedding": [0.0, 1.0]}

    assert tombstone_match(
        embedding=[1.0, 0.0],
        section="none",
        tombstones=[T1, T2, T3],
        threshold=0.75,
    ) is None


def test_tombstone_match_returns_none_for_missing_query_embedding():
    assert tombstone_match(
        embedding=None,
        section="s",
        tombstones=[
            {"id": "ctx-1", "section": "s", "content": "a", "reason": "r1", "embedding": [1.0, 0.0]},
            {"id": "ctx-2", "section": "s", "content": "b", "reason": "r2", "embedding": [0.8, 0.6]},
            {"id": "ctx-3", "section": "other", "content": "c", "reason": "r3", "embedding": [0.0, 1.0]},
        ],
        threshold=0.75,
    ) is None


def test_tombstone_match_skips_missing_embedding_and_keeps_earliest_tie():
    A = {"id": "ctx-a", "section": "s", "content": "a", "reason": "r", "embedding": None}
    B = {"id": "ctx-b", "section": "s", "content": "b", "reason": "r", "embedding": [1.0, 0.0]}
    C = {"id": "ctx-c", "section": "s", "content": "c", "reason": "r", "embedding": [2.0, 0.0]}

    assert tombstone_match(
        embedding=[1.0, 0.0],
        section="s",
        tombstones=[A, B, C],
        threshold=0.75,
    ) == B


def test_rejected_lessons_prompt_filters_section_and_lists_newest_first_exactly():
    tombstones = [
        {"id": "ctx-1", "section": "s", "content": "Old lesson.", "reason": "wrong", "embedding": None},
        {"id": "ctx-2", "section": "other", "content": "Elsewhere.", "reason": "x", "embedding": None},
        {"id": "ctx-3", "section": "s", "content": "New lesson.", "reason": "repeats ctx-9", "embedding": None},
    ]

    assert rejected_lessons_prompt(tombstones=tombstones, section="s") == (
        "Lessons a reviewer rejected in s (do not propose these, or variants of them):\n"
        "- New lesson. (rejected: repeats ctx-9)\n"
        "- Old lesson. (rejected: wrong)"
    )


def test_rejected_lessons_prompt_with_117_char_budget_includes_only_newest_lesson():
    tombstones = [
        {"id": "ctx-1", "section": "s", "content": "Old lesson.", "reason": "wrong", "embedding": None},
        {"id": "ctx-2", "section": "other", "content": "Elsewhere.", "reason": "x", "embedding": None},
        {"id": "ctx-3", "section": "s", "content": "New lesson.", "reason": "repeats ctx-9", "embedding": None},
    ]

    assert rejected_lessons_prompt(tombstones=tombstones, section="s", max_chars=117) == (
        "Lessons a reviewer rejected in s (do not propose these, or variants of them):\n"
        "- New lesson. (rejected: repeats ctx-9)"
    )


def test_rejected_lessons_prompt_with_116_char_budget_returns_empty_string():
    tombstones = [
        {"id": "ctx-1", "section": "s", "content": "Old lesson.", "reason": "wrong", "embedding": None},
        {"id": "ctx-2", "section": "other", "content": "Elsewhere.", "reason": "x", "embedding": None},
        {"id": "ctx-3", "section": "s", "content": "New lesson.", "reason": "repeats ctx-9", "embedding": None},
    ]

    assert rejected_lessons_prompt(tombstones=tombstones, section="s", max_chars=116) == ""


def test_rejected_lessons_prompt_with_148_char_budget_includes_only_newest_lesson():
    tombstones = [
        {"id": "ctx-1", "section": "s", "content": "Old lesson.", "reason": "wrong", "embedding": None},
        {"id": "ctx-2", "section": "other", "content": "Elsewhere.", "reason": "x", "embedding": None},
        {"id": "ctx-3", "section": "s", "content": "New lesson.", "reason": "repeats ctx-9", "embedding": None},
    ]

    assert rejected_lessons_prompt(tombstones=tombstones, section="s", max_chars=148) == (
        "Lessons a reviewer rejected in s (do not propose these, or variants of them):\n"
        "- New lesson. (rejected: repeats ctx-9)"
    )


def test_rejected_lessons_prompt_with_149_char_budget_includes_both_lessons():
    tombstones = [
        {"id": "ctx-1", "section": "s", "content": "Old lesson.", "reason": "wrong", "embedding": None},
        {"id": "ctx-2", "section": "other", "content": "Elsewhere.", "reason": "x", "embedding": None},
        {"id": "ctx-3", "section": "s", "content": "New lesson.", "reason": "repeats ctx-9", "embedding": None},
    ]

    assert rejected_lessons_prompt(tombstones=tombstones, section="s", max_chars=149) == (
        "Lessons a reviewer rejected in s (do not propose these, or variants of them):\n"
        "- New lesson. (rejected: repeats ctx-9)\n"
        "- Old lesson. (rejected: wrong)"
    )


def test_rejected_lessons_prompt_with_empty_tombstones_returns_empty_string():
    assert rejected_lessons_prompt(tombstones=[], section="s") == ""


# --- Hand-written: cases outside the spec's examples ---


def test_rejected_lessons_prompt_has_the_specs_signature():
    # ACE gave it tombstones=[], section="s" and max_chars=None defaults.
    assert str(inspect.signature(rejected_lessons_prompt)) == "(tombstones, section, max_chars=2000)"


def test_the_default_budget_is_2000_characters():
    long = {"id": "ctx-1", "section": "s", "content": "x" * 2000, "reason": "r", "embedding": None}
    short = {"id": "ctx-2", "section": "s", "content": "y", "reason": "r", "embedding": None}

    assert rejected_lessons_prompt(tombstones=[long, short], section="s") == (
        "Lessons a reviewer rejected in s (do not propose these, or variants of them):\n"
        "- y (rejected: r)"
    )


def test_one_empty_embedding_has_no_similarity():
    assert cosine(a=[], b=[1.0]) == 0.0
    assert tombstone_match(
        embedding=[1.0], section="s",
        tombstones=[{"id": "ctx-1", "section": "s", "content": "a", "reason": "r", "embedding": []}],
        threshold=0.0,
    ) == {"id": "ctx-1", "section": "s", "content": "a", "reason": "r", "embedding": []}
