# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Rejected lessons, remembered: the similarity check against tombstones
of deprecated bullets, and the curator's reminder of what was rejected.

Spec: features/lesson_memory.feature. Pure and stdlib only; PlaybookManager
and the curator apply it.
"""

# Tag on bullets a reviewer added by directive: the curator may not
# supersede them (hand-written, with the PlaybookManager glue).
REVIEWED_TAG = "reviewed"


def cosine(a, b):
    """Return zero when either vector has zero magnitude."""
    if len(a) != len(b):
        return 0.0
    if not a and not b:
        return 0.0
    dot_product = sum(x * y for x, y in zip(a, b, strict=True))
    magnitude_a = sum(x * x for x in a) ** 0.5
    magnitude_b = sum(y * y for y in b) ** 0.5
    if magnitude_a == 0 or magnitude_b == 0:
        return 0.0
    return dot_product / (magnitude_a * magnitude_b)


def tombstone_match(embedding, section, tombstones, threshold):
    """Return the most similar matching-section tombstone, if it meets the threshold."""
    if embedding is None:
        return None

    best_tombstone = None
    best_similarity = float("-inf")
    for candidate in tombstones:
        if candidate.get("section") != section:
            continue

        candidate_embedding = candidate.get("embedding")
        if candidate_embedding is None:
            continue

        candidate_similarity = cosine(embedding, candidate_embedding)
        if (
            candidate_similarity >= threshold
            and candidate_similarity > best_similarity
        ):
            best_tombstone = candidate
            best_similarity = candidate_similarity

    return best_tombstone


def rejected_lessons_prompt(tombstones, section, max_chars=2000):
    """The curator's reminder of the lessons a reviewer rejected in section,
    newest first, within max_chars; "" when none, or none fits."""
    lines = [
        f"- {tombstone['content']} (rejected: {tombstone['reason']})"
        for tombstone in reversed(tombstones)
        if tombstone["section"] == section
    ]
    text = f"Lessons a reviewer rejected in {section} (do not propose these, or variants of them):"
    kept = 0
    for line in lines:
        if len(text) + 1 + len(line) > max_chars:
            break
        text += "\n" + line
        kept += 1
    return text if kept else ""
