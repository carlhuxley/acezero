# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Curated rules: playbook bullets a person approved in a curation directive.

Spec: features/curated_rules.feature. Pure and stdlib only; the retrieval,
eviction and directive wiring that uses it lives outside ACE's sandbox.
"""

CURATED_TAG = "curated"

# The section RED's curated rules come from (curated_test_rules).
TEST_SECTION = "test_assertion_rules"

# The sections curated GREEN guidance draws from, in serving order.
# test_assertion_rules is left out: RED serves its curated rules itself.
GREEN_SECTIONS = (
    "strategies_and_hard_rules",
    "code_snippets",
    "troubleshooting",
    "domain_knowledge",
)


def is_curated(bullet):
    """True when the bullet carries CURATED_TAG."""
    return CURATED_TAG in (bullet.get("tags") or [])


def evictable(bullet):
    """The playbook's eviction rule, never for a curated bullet."""
    if is_curated(bullet):
        return False
    helpful_count = bullet.get("helpful_count", 0) or 0
    harmful_count = bullet.get("harmful_count", 0) or 0
    return helpful_count <= harmful_count


def curated_guidance(bullets, *, max_chars=4000):
    """Curated GREEN bullets in GREEN_SECTIONS order, served until the first
    one that does not fit max_chars; it and every later one overflow."""
    if max_chars < 1:
        raise ValueError("max_chars must be at least 1")
    curated = [
        bullet
        for bullet in bullets
        if is_curated(bullet) and bullet.get("section") in GREEN_SECTIONS
    ]
    # sorted() is stable, so the playbook's own order holds within a section.
    curated = sorted(curated, key=lambda bullet: GREEN_SECTIONS.index(bullet["section"]))

    served = []
    overflow = []
    used_chars = 0
    for bullet in curated:
        content = bullet.get("content")
        content_length = len(content) if isinstance(content, str) else 0
        if overflow or used_chars + content_length > max_chars:
            overflow.append(bullet.get("id"))
            continue
        served.append({"id": bullet.get("id"), "content": content})
        used_chars += content_length

    return {"served": served, "overflow": overflow}


def curated_test_rules(bullets, *, max_chars=4000):
    """Return curated test assertion rules within the character budget."""
    if max_chars < 1:
        raise ValueError("max_chars must be at least 1")
    curated = [
        bullet
        for bullet in bullets
        if is_curated(bullet) and bullet.get("section") == TEST_SECTION
    ]

    served = []
    overflow = []
    used_chars = 0
    for bullet in curated:
        content = bullet.get("content")
        content_length = len(content) if isinstance(content, str) else 0
        if overflow or used_chars + content_length > max_chars:
            overflow.append(bullet.get("id"))
            continue
        served.append({"id": bullet.get("id"), "content": content})
        used_chars += content_length

    return {"served": served, "overflow": overflow}


def merge_guidance(curated, ranked):
    """curated, then each ranked entry whose id is not already present."""
    merged_items = []
    included_ids = set()

    for item in curated:
        merged_items.append(item)
        included_ids.add(item.get("id"))

    for item in ranked:
        guidance_id = item.get("id")
        if guidance_id not in included_ids:
            merged_items.append(item)
            included_ids.add(guidance_id)

    return merged_items


def curated_hashes(events):
    """Content hashes of directive-added lessons, in event order, each once."""
    hashes = []
    seen = set()

    for event in events:
        if not isinstance(event, dict):
            continue
        if event.get("event_type") != "PATTERN_LEARNED":
            continue

        payload = event.get("payload")
        if not isinstance(payload, dict):
            continue
        if payload.get("source") != "curation_directive":
            continue

        content_hash = payload.get("content_hash")
        if content_hash is None or content_hash in seen:
            continue
        seen.add(content_hash)
        hashes.append(content_hash)

    return hashes
