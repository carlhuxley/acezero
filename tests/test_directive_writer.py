# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""DirectiveWriter (acezero/playbook/directive_writer.py) against a real
PlaybookManager in tmp_path and the per-test audit DB from conftest.

Hand-written: ACE's sandbox cannot import PlaybookManager or the audit
store, so features/curation_directive.feature tests only a fake writer.
"""
import hashlib
import json
import sqlite3

import pytest

from acezero.playbook.directive_writer import DirectiveWriter
from acezero.playbook.manager import PlaybookManager
from acezero.storage.schemas import DeltaBullet
from acezero.utils.curation_directive import content_hash


@pytest.fixture
def project(tmp_path):
    manager = PlaybookManager(storage_path=str(tmp_path / "data" / "playbooks"))
    manager.get_or_create_playbook("pb")
    (bullet,) = manager.apply_delta(
        "pb", [DeltaBullet(section="strategies_and_hard_rules",
                           content="Wire behaviour through an import-time hook.")]
    )
    return tmp_path, bullet.id


def _events(tmp_path):
    with sqlite3.connect(tmp_path / "audit.db") as conn:
        rows = conn.execute(
            "SELECT event_type, actor_id, playbook_id, payload FROM audit_events ORDER BY id"
        ).fetchall()
    return [(t, a, p, json.loads(payload)) for t, a, p, payload in rows]


def test_reads_playbooks_and_bullets(project):
    root, bullet_id = project
    writer = DirectiveWriter(root, storage_path=root / "data" / "playbooks")

    assert writer.has_playbook("pb")
    assert not writer.has_playbook("nope")
    assert writer.bullet_content("pb", bullet_id) == "Wire behaviour through an import-time hook."
    assert writer.bullet_content("pb", "ctx-99999") is None
    assert writer.bullet_content("nope", bullet_id) is None


def test_deprecate_removes_the_bullet_and_logs_it(project):
    root, bullet_id = project
    writer = DirectiveWriter(root, storage_path=root / "data" / "playbooks")

    assert writer.deprecate("pb", bullet_id, "learned from reverted code") is True
    assert writer.deprecate("pb", bullet_id, "again") is False

    assert DirectiveWriter(root, storage_path=root / "data" / "playbooks").bullet_content("pb", bullet_id) is None
    deprecations = [e for e in _events(root) if e[3].get("bullet_id") == bullet_id]
    assert len(deprecations) == 1
    _, actor, playbook_id, payload = deprecations[0]
    assert (actor, playbook_id) == ("curation-directive", "pb")
    assert payload == {"bullet_id": bullet_id, "reason": "learned from reverted code"}


def test_add_persists_the_bullet_and_logs_its_hash(project):
    root, _ = project
    writer = DirectiveWriter(root, storage_path=root / "data" / "playbooks")
    text = "Edit the file the spec names; never monkeypatch builtins."

    new_id = writer.add("pb", "strategies_and_hard_rules", text, "hand fix 1", curated=True)

    assert new_id is not None
    assert DirectiveWriter(root, storage_path=root / "data" / "playbooks").bullet_content("pb", new_id) == text
    learned = [e for e in _events(root) if e[3].get("source") == "curation_directive"]
    assert len(learned) == 1
    _, actor, playbook_id, payload = learned[0]
    assert (actor, playbook_id) == ("curation-directive", "pb")
    assert payload == {
        "section": "strategies_and_hard_rules",
        "content_hash": hashlib.sha256(text.encode()).hexdigest()[:16],
        "source": "curation_directive",
        "reason": "hand fix 1",
        "curated": True,
    }
    assert payload["content_hash"] == content_hash(text)
    (bullet,) = [b for b in writer.manager.get_all_bullets("pb") if b.id == new_id]
    assert bullet.tags == ["reviewed", "curated"]


def test_an_uncurated_add_is_untagged_and_logged_as_such(project):
    root, _ = project
    writer = DirectiveWriter(root, storage_path=root / "data" / "playbooks")
    text = "Keep commit_delta.py pure and stdlib-only."

    new_id = writer.add("pb", "code_snippets", text, "un-curate", curated=False)

    (bullet,) = [b for b in writer.manager.get_all_bullets("pb") if b.id == new_id]
    assert bullet.tags == ["reviewed"]
    (learned,) = [e for e in _events(root) if e[3].get("source") == "curation_directive"]
    assert learned[3]["curated"] is False


def test_add_of_an_existing_bullet_is_redundant(project):
    root, _ = project
    writer = DirectiveWriter(root, storage_path=root / "data" / "playbooks")

    assert writer.add("pb", "strategies_and_hard_rules",
                      "Wire behaviour through an import-time hook.", "dup") is None
    assert not [e for e in _events(root) if e[3].get("source") == "curation_directive"]


def test_add_that_evicts_logs_the_eviction(project):
    root, bullet_id = project
    writer = DirectiveWriter(root, storage_path=root / "data" / "playbooks")
    writer.manager.token_budget_per_section = 15  # 60 chars: room for one bullet
    text = "Keep every return path in the documented shape."

    new_id = writer.add("pb", "strategies_and_hard_rules", text, "hand fix 2")

    assert new_id is not None
    assert writer.bullet_content("pb", bullet_id) is None
    evictions = [e for e in _events(root) if e[0] == "PLAYBOOK_BULLET_EVICTED"]
    assert len(evictions) == 1
    _, actor, playbook_id, payload = evictions[0]
    assert (actor, playbook_id) == ("curation-directive", "pb")
    assert payload["bullet_id"] == bullet_id
    assert payload["content_hash"] == content_hash("Wire behaviour through an import-time hook.")
    assert payload["admitted_content_hash"] == content_hash(text)


def test_the_store_is_aces_own_whatever_the_project(tmp_path):
    from acezero.playbook.manager import default_storage_path

    writer = DirectiveWriter(tmp_path / "sample-backend")

    assert writer.manager.storage_path == default_storage_path()
    assert not (tmp_path / "sample-backend" / "data").exists()
