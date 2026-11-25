# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""lesson_memory glue (features/lesson_memory.feature, "Hand-written after
the build"): tombstones on deprecation, suppression in apply_delta, audited
and guarded supersedes, DirectiveWriter's bypass and tag, and the curator's
reminder. A real PlaybookManager in tmp_path; embeddings come from a fake
service keyed by text, so similarities are exact."""

import json
from unittest.mock import MagicMock

import pytest

from acezero.audit.schemas import AuditEventType
from acezero.core.curator.module import Curator
from acezero.playbook.directive_writer import DirectiveWriter
from acezero.playbook.manager import PlaybookManager
from acezero.storage.schemas import DeltaBullet

S = "strategies_and_hard_rules"
VECTORS = {
    "Reply only with SEARCH/REPLACE blocks.": [1.0, 0.0, 0.0],
    "Answer in SEARCH/REPLACE format only.": [0.8, 0.6, 0.0],  # cosine 0.8 with the first
    "Name tests after the scenario.": [0.0, 1.0, 0.0],
}


class _Embeddings:
    def embed_text(self, text):
        return VECTORS.get(text, [0.0, 0.0, 1.0])


@pytest.fixture
def manager(tmp_path, monkeypatch):
    monkeypatch.setattr("acezero.playbook.manager.get_embedding_service", _Embeddings)
    pm = PlaybookManager(storage_path=str(tmp_path / "data" / "playbooks"))
    pm.get_or_create_playbook("pb")
    pm.audit_client = MagicMock()
    return pm


def _add(pm, content, **kw):
    (bullet,) = pm.apply_delta("pb", [DeltaBullet(section=S, content=content, **kw)])
    return bullet


def _events(pm, event_type):
    return [c.kwargs["payload"] for c in pm.audit_client.emit_simple.call_args_list
            if c.kwargs["event_type"] == event_type]


def _contents(pm):
    return [b.content for b in pm.get_playbook("pb").sections[S]]


def test_deprecation_keeps_a_tombstone_that_survives_a_reload(manager, tmp_path):
    bullet = _add(manager, "Reply only with SEARCH/REPLACE blocks.")

    assert manager.deprecate_bullet("pb", bullet.id, "repeats ctx-02858")

    saved = json.loads((tmp_path / "data" / "playbooks" / "pb.json").read_text())
    assert saved["tombstones"] == [{
        "id": bullet.id, "section": S, "content": "Reply only with SEARCH/REPLACE blocks.",
        "reason": "repeats ctx-02858", "embedding": [1.0, 0.0, 0.0],
    }]
    reloaded = PlaybookManager(storage_path=str(tmp_path / "data" / "playbooks"))
    assert reloaded.get_playbook("pb").tombstones == saved["tombstones"]


def test_a_lesson_close_to_a_rejected_one_is_suppressed_and_audited(manager):
    old = _add(manager, "Reply only with SEARCH/REPLACE blocks.")
    manager.deprecate_bullet("pb", old.id, "repeats ctx-02858")

    added = manager.apply_delta("pb", [DeltaBullet(section=S, content="Answer in SEARCH/REPLACE format only.")])

    assert added == []
    assert _contents(manager) == []
    (event,) = _events(manager, AuditEventType.PATTERN_SUPPRESSED)
    assert event == {
        "section": S,
        "content_hash": DeltaBullet(section=S, content="Answer in SEARCH/REPLACE format only.").content_hash,
        "tombstone_id": old.id,
        "similarity": 0.8,
    }


def test_an_unrelated_lesson_and_other_sections_are_not_suppressed(manager):
    old = _add(manager, "Reply only with SEARCH/REPLACE blocks.")
    manager.deprecate_bullet("pb", old.id, "repeats ctx-02858")

    _add(manager, "Name tests after the scenario.")
    (other,) = manager.apply_delta(
        "pb", [DeltaBullet(section="code_snippets", content="Reply only with SEARCH/REPLACE blocks.")]
    )

    assert _contents(manager) == ["Name tests after the scenario."]
    assert other.section == "code_snippets"
    assert _events(manager, AuditEventType.PATTERN_SUPPRESSED) == []


def test_honour_tombstones_false_lets_a_rejected_text_back(manager):
    old = _add(manager, "Reply only with SEARCH/REPLACE blocks.")
    manager.deprecate_bullet("pb", old.id, "un-curate")

    added = manager.apply_delta(
        "pb", [DeltaBullet(section=S, content="Reply only with SEARCH/REPLACE blocks.")],
        honour_tombstones=False,
    )

    assert [b.content for b in added] == ["Reply only with SEARCH/REPLACE blocks."]


def test_a_directive_re_adds_a_deprecated_text_tagged_reviewed(tmp_path, monkeypatch):
    monkeypatch.setattr("acezero.playbook.manager.get_embedding_service", _Embeddings)
    store = tmp_path / "data" / "playbooks"
    pm = PlaybookManager(storage_path=str(store))
    pm.get_or_create_playbook("pb")
    (old,) = pm.apply_delta("pb", [DeltaBullet(section=S, content="Reply only with SEARCH/REPLACE blocks.")])
    pm.deprecate_bullet("pb", old.id, "un-curate")

    writer = DirectiveWriter(tmp_path, storage_path=store)
    new_id = writer.add("pb", S, "Reply only with SEARCH/REPLACE blocks.", "re-added uncurated", curated=False)

    (bullet,) = [b for b in writer.manager.get_all_bullets("pb") if b.id == new_id]
    assert bullet.tags == ["reviewed"]


def test_a_supersede_is_audited(manager):
    old = _add(manager, "Name tests after the scenario.")

    new = _add(manager, "Reply only with SEARCH/REPLACE blocks.", supersedes=[old.id])

    assert _contents(manager) == ["Reply only with SEARCH/REPLACE blocks."]
    assert _events(manager, AuditEventType.PLAYBOOK_BULLET_SUPERSEDED) == [
        {"bullet_id": old.id, "superseded_by": new.id}
    ]


def test_a_reviewed_bullet_is_never_superseded(manager):
    reviewed = _add(manager, "Name tests after the scenario.", tags=["reviewed"])

    _add(manager, "Reply only with SEARCH/REPLACE blocks.", supersedes=[reviewed.id])

    assert _contents(manager) == ["Name tests after the scenario.", "Reply only with SEARCH/REPLACE blocks."]
    assert _events(manager, AuditEventType.PLAYBOOK_BULLET_SUPERSEDED) == []


def test_the_curator_prompt_shows_what_a_reviewer_rejected(manager):
    _add(manager, "Name tests after the scenario.")
    old = _add(manager, "Reply only with SEARCH/REPLACE blocks.")
    manager.deprecate_bullet("pb", old.id, "repeats ctx-02858")

    block = Curator(playbook_manager=manager, llm_client=MagicMock())._existing_bullets_block(
        manager.get_playbook("pb")
    )

    assert (
        f"Lessons a reviewer rejected in {S} (do not propose these, or variants of them):\n"
        "- Reply only with SEARCH/REPLACE blocks. (rejected: repeats ctx-02858)"
    ) in block
