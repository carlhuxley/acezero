# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for bullet ID allocation in acezero/playbook/manager.py
(features/playbook_ids.feature).

Each playbook is created by a setup PlaybookManager, then its saved JSON is
edited (metadata key, bullet ID) before the manager under test loads the
directory, as a reload would.
"""

import json

import pytest

from acezero.playbook.manager import PlaybookManager
from acezero.storage.schemas import BulletCreate

SECTION = "strategies_and_hard_rules"
ABSENT = object()


class _StubEmbeddingService:
    def embed_text(self, text):
        return [0.0]


@pytest.fixture(autouse=True)
def stub_embeddings(monkeypatch):
    monkeypatch.setattr("acezero.playbook.manager.get_embedding_service", _StubEmbeddingService)


@pytest.fixture
def storage(tmp_path):
    return tmp_path / "playbooks"


def _add(manager, playbook_id, content="A rule."):
    return manager.add_bullet(playbook_id, BulletCreate(section=SECTION, content=content))


def _saved(storage, playbook_id):
    return json.loads((storage / f"{playbook_id}.json").read_text())


def _write_playbook(storage, playbook_id, highest_issued_id=ABSENT, bullet_id=None):
    """A saved playbook whose metadata has highest_issued_id (no key when
    ABSENT) and, when bullet_id is given, one bullet with that ID."""
    setup = PlaybookManager(storage_path=str(storage))
    setup.get_or_create_playbook(playbook_id)
    if bullet_id is not None:
        _add(setup, playbook_id, f"Existing rule {bullet_id}.")
        setup._save_playbook(playbook_id)
    data = _saved(storage, playbook_id)
    data["metadata"].pop("highest_issued_id", None)
    if highest_issued_id is not ABSENT:
        data["metadata"]["highest_issued_id"] = highest_issued_id
    if bullet_id is not None:
        data["sections"][SECTION][0]["id"] = bullet_id
    (storage / f"{playbook_id}.json").write_text(json.dumps(data))


def test_the_counter_starts_from_the_metadata(storage):
    _write_playbook(storage, "p", highest_issued_id=2866, bullet_id="ctx-02800")

    assert _add(PlaybookManager(storage_path=str(storage)), "p").id == "ctx-02867"


def test_adding_a_bullet_records_the_new_highest_id(storage):
    _write_playbook(storage, "p", highest_issued_id=2866)

    bullet = _add(PlaybookManager(storage_path=str(storage)), "p")

    assert bullet.id == "ctx-02867"
    assert _saved(storage, "p")["metadata"]["highest_issued_id"] == 2867


def test_deprecating_the_newest_bullet_does_not_lower_the_counter(storage):
    _write_playbook(storage, "p", highest_issued_id=2866)
    manager = PlaybookManager(storage_path=str(storage))
    newest = _add(manager, "p", "The newest rule.")
    assert newest.id == "ctx-02867"
    assert manager.deprecate_bullet("p", newest.id, "No longer applicable.")

    bullet = _add(PlaybookManager(storage_path=str(storage)), "p", "A different rule.")

    assert bullet.id == "ctx-02868"
    assert _saved(storage, "p")["metadata"]["highest_issued_id"] == 2868


@pytest.mark.parametrize(
    ("highest_issued_id", "bullet_id", "expected"),
    [
        (ABSENT, "ctx-02866", "ctx-02867"),
        (2800, "ctx-02866", "ctx-02867"),
        (0, None, "ctx-00001"),
    ],
)
def test_a_playbook_saved_before_this_feature_starts_from_its_bullets(
    storage, highest_issued_id, bullet_id, expected
):
    _write_playbook(storage, "p", highest_issued_id=highest_issued_id, bullet_id=bullet_id)

    assert _add(PlaybookManager(storage_path=str(storage)), "p").id == expected


def test_the_counter_is_shared_across_every_playbook_in_the_directory(storage):
    _write_playbook(storage, "a", highest_issued_id=2866)
    _write_playbook(storage, "b", highest_issued_id=100, bullet_id="ctx-00100")

    bullet = _add(PlaybookManager(storage_path=str(storage)), "b")

    assert bullet.id == "ctx-02867"
    assert _saved(storage, "b")["metadata"]["highest_issued_id"] == 2867


# Hand-written: the ID survives even when only another playbook is saved
# after the deprecation, since every save writes the manager's counter.
def test_a_save_of_another_playbook_also_records_the_counter(storage):
    _write_playbook(storage, "a", highest_issued_id=2866)
    _write_playbook(storage, "b", highest_issued_id=0)
    manager = PlaybookManager(storage_path=str(storage))
    newest = _add(manager, "a")
    manager._save_playbook("b")

    assert newest.id == "ctx-02867"
    assert _saved(storage, "b")["metadata"]["highest_issued_id"] == 2867
