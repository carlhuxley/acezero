# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Curated-rules glue (features/curated_rules.feature, "Hand-written after
the build"): DirectiveWriter tags the lessons it adds, eviction spares them,
GREEN guidance serves them first, and a one-off script tags lessons
applied before the feature.

Hand-written: ACE's sandbox cannot import PlaybookManager, the retrieval
service, WorkerAgent or the audit store. Real PlaybookManager in tmp_path;
no live LLM or podman.
"""
import logging
from unittest.mock import MagicMock

import pytest

from acezero.agents.worker_agent import WorkerAgent
from acezero.playbook.content_safety import NEEDS_REVIEW_TAG
from acezero.playbook.directive_writer import DirectiveWriter
from acezero.playbook.manager import PlaybookManager
from acezero.playbook.retrieval import BulletRetriever
from acezero.retrieval.cgr3_retriever import ContextGraphRetriever
from acezero.retrieval.service import GREEN_TOP_K, InstitutionalKnowledgeService
from acezero.storage.schemas import DeltaBullet
from acezero.utils.curated_rules import CURATED_TAG

_STRATEGIES = "strategies_and_hard_rules"


@pytest.fixture
def manager(tmp_path):
    pm = PlaybookManager(storage_path=str(tmp_path / "data" / "playbooks"))
    pm.get_or_create_playbook("pb1")
    return pm


def _add(pm, content, *, section=_STRATEGIES, tags=(), playbook_id="pb1"):
    (bullet,) = pm.apply_delta(playbook_id, [DeltaBullet(section=section, content=content, tags=list(tags))])
    return bullet


def _service(pm, playbook_id="pb1"):
    return InstitutionalKnowledgeService(
        playbook_manager=pm,
        default_playbook_id=playbook_id,
        retriever=ContextGraphRetriever(base_retriever=BulletRetriever(similarity_threshold=0.0)),
    )


def _served_ids(response):
    return [rb.bullet.id for rb in response.apply]


# -- DirectiveWriter --------------------------------------------------------


def test_directive_lessons_marked_curated_are_added_curated(tmp_path, manager):
    writer = DirectiveWriter(tmp_path, storage_path=tmp_path / "data" / "playbooks")

    new_id = writer.add(
        "pb1", _STRATEGIES, "End every file with one trailing newline.", "hand fix", curated=True,
    )

    bullet = next(b for b in writer.manager.get_all_bullets("pb1") if b.id == new_id)
    assert CURATED_TAG in bullet.tags


# -- PlaybookManager --------------------------------------------------------


def test_mark_curated_tags_once_and_persists(tmp_path, manager):
    bullet = _add(manager, "Keep diffs to the lines the change needs.")

    assert manager.mark_curated("pb1", bullet.id) is True
    assert manager.mark_curated("pb1", bullet.id) is False

    reloaded = PlaybookManager(storage_path=str(tmp_path / "data" / "playbooks"))
    (stored,) = reloaded.get_all_bullets("pb1")
    assert stored.tags.count(CURATED_TAG) == 1


def test_mark_curated_refuses_unknown_bullets(manager):
    with pytest.raises(ValueError):
        manager.mark_curated("pb1", "ctx-99999")
    with pytest.raises(ValueError):
        manager.mark_curated("nope", "ctx-1")


def test_a_full_section_evicts_around_curated_bullets(manager):
    manager.token_budget_per_section = 10  # 40 chars: two 20-char bullets
    curated = _add(manager, "a" * 20, tags=[CURATED_TAG])
    uncurated = _add(manager, "b" * 20)

    (added,) = manager.apply_delta("pb1", [DeltaBullet(section=_STRATEGIES, content="c" * 20)])

    ids = [b.id for b in manager.get_section_bullets("pb1", _STRATEGIES)]
    assert ids == [curated.id, added.id]
    assert uncurated.id not in ids


def test_a_section_of_only_curated_bullets_admits_nothing(manager):
    manager.token_budget_per_section = 10
    kept = [_add(manager, c * 20, tags=[CURATED_TAG]) for c in "ab"]

    assert manager.apply_delta("pb1", [DeltaBullet(section=_STRATEGIES, content="c" * 20)]) == []
    assert [b.id for b in manager.get_section_bullets("pb1", _STRATEGIES)] == [b.id for b in kept]


# -- GREEN guidance (InstitutionalKnowledgeService) -------------------------


def test_curated_rules_are_served_first_whatever_the_query(manager):
    probationary = _add(manager, "Check arithmetic operators match intent.")
    curated = _add(manager, "End every file with one trailing newline.", tags=[CURATED_TAG])
    snippet = _add(manager, "Prefer pathlib over os.path.", section="code_snippets", tags=[CURATED_TAG])

    response = _service(manager).get_guidance_for_implementation("arithmetic operators")

    served = _served_ids(response)
    assert served[:2] == [curated.id, snippet.id]
    assert probationary.id in served
    assert served.count(curated.id) == 1


def test_curated_rules_take_no_ranked_or_probation_slot(manager):
    curated = _add(manager, "Do not move existing functions.", tags=[CURATED_TAG])
    topics = [
        "Parse dates with an explicit format string.",
        "Reject negative quantities before pricing an order.",
        "Close database cursors in a finally block.",
        "Escape user text before rendering HTML.",
        "Retry HTTP calls only on idempotent methods.",
        "Sort dictionary keys when serialising JSON for hashing.",
        "Use Decimal for currency arithmetic.",
        "Compare floats with a tolerance.",
    ]
    assert len(topics) == GREEN_TOP_K
    probationary = [_add(manager, topic) for topic in topics]

    served = _served_ids(_service(manager).get_guidance_for_implementation("order handling"))

    assert served[0] == curated.id
    assert sorted(served[1:]) == sorted(b.id for b in probationary)


def test_flagged_curated_rules_are_still_served(manager):
    flagged = _add(manager, "Validate inputs at the boundary.", tags=[CURATED_TAG, NEEDS_REVIEW_TAG])

    assert _served_ids(_service(manager).get_guidance_for_implementation("anything"))[0] == flagged.id


def test_curated_test_assertion_rules_are_left_to_red(manager):
    test_rule = _add(manager, "Assert exact dicts.", section="test_assertion_rules", tags=[CURATED_TAG])

    assert test_rule.id not in _served_ids(_service(manager).get_guidance_for_implementation("dicts"))


def test_overflowing_curated_rules_are_logged_not_served(manager, caplog):
    manager.token_budget_per_section = 2000  # room in the section for all three
    first = _add(manager, ("Name helpers after what they return. " * 60)[:1900], tags=[CURATED_TAG])
    second = _add(manager, ("Close every file you open in a with block. " * 50)[:1900], tags=[CURATED_TAG])
    over = _add(manager, ("Log every retry with its attempt number. " * 10)[:300], tags=[CURATED_TAG])

    with caplog.at_level(logging.WARNING, logger="acezero.retrieval.service"):
        served = _served_ids(_service(manager).get_guidance_for_implementation("anything"))

    assert served[:2] == [first.id, second.id]
    assert over.id not in served
    assert over.id in caplog.text


def test_other_playbooks_curated_rules_are_not_served(manager):
    manager.get_or_create_playbook("pb2")
    other = _add(manager, "A rule for another project.", tags=[CURATED_TAG], playbook_id="pb2")

    assert other.id not in _served_ids(_service(manager).get_guidance_for_implementation("project rule"))


# -- WorkerAgent ------------------------------------------------------------


def test_cgr3_guidance_records_curated_ids_as_retrieved(manager):
    curated = _add(manager, "End every file with one trailing newline.", tags=[CURATED_TAG])
    worker = WorkerAgent(MagicMock(), playbook_manager=manager, playbook_id="pb1",
                         retrieval_service=_service(manager))

    contents = worker._get_bullets("anything")

    assert contents[0] == curated.content
    assert worker.last_retrieved_bullet_ids[0] == curated.id


def test_the_strategies_dump_puts_curated_rules_from_every_green_section_first(manager):
    plain = _add(manager, "Use type hints.")
    curated = _add(manager, "Prefer pathlib over os.path.", section="code_snippets", tags=[CURATED_TAG])
    test_rule = _add(manager, "Assert exact dicts.", section="test_assertion_rules", tags=[CURATED_TAG])
    worker = WorkerAgent(MagicMock(), playbook_manager=manager, playbook_id="pb1")

    contents = worker._get_bullets("anything")

    assert contents == [curated.content, plain.content]
    assert worker.last_retrieved_bullet_ids == [curated.id, plain.id]
    assert test_rule.id not in worker.last_retrieved_bullet_ids
