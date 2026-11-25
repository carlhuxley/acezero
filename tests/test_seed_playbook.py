# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""features/seed_playbook.feature: a new playbook starts from the seed."""

import json

import pytest

from acezero.playbook.manager import PlaybookManager
from acezero.playbook.seed import SEED_SCHEMA, load_seed, open_playbook
from acezero.storage.schemas import DeltaBullet
from acezero.utils.curated_rules import CURATED_TAG
from acezero.utils.lesson_memory import REVIEWED_TAG


@pytest.fixture
def manager(tmp_path):
    pm = PlaybookManager(storage_path=str(tmp_path / "playbooks"))
    pm.enable_redundancy_checking = False
    return pm


def _seed(tmp_path, bullets, schema=SEED_SCHEMA):
    path = tmp_path / "seed.json"
    path.write_text(json.dumps({"schema": schema, "bullets": bullets}))
    return path


TWO = [
    {"id": "seed-001", "section": "strategies_and_hard_rules", "content": "Copy spec names literally.",
     "tags": ["curated"]},
    {"id": "seed-002", "section": "domain_knowledge", "content": "Only the last definition is live.",
     "tags": ["curated"]},
]


def test_no_seed_file_means_an_empty_playbook(tmp_path, manager):
    result = open_playbook(manager, "pb", tmp_path / "missing.json")

    assert result == 0
    assert manager.get_playbook("pb") is not None
    assert manager.get_all_bullets("pb") == []


def test_a_new_playbook_gets_the_seeds_bullets(tmp_path, manager):
    result = open_playbook(manager, "pb", _seed(tmp_path, TWO))

    bullets = manager.get_all_bullets("pb")
    assert result == 2
    assert sorted(b.content for b in bullets) == sorted(b["content"] for b in TWO)
    assert all(REVIEWED_TAG in b.tags and CURATED_TAG in b.tags for b in bullets)


def test_an_existing_playbook_is_never_seeded(tmp_path, manager):
    manager.get_or_create_playbook("pb")
    manager.apply_delta("pb", [DeltaBullet(section="strategies_and_hard_rules", content="Mine.")])

    result = open_playbook(manager, "pb", _seed(tmp_path, TWO))

    assert result == 0
    assert [b.content for b in manager.get_all_bullets("pb")] == ["Mine."]


def test_a_malformed_seed_file_is_refused(tmp_path):
    path = _seed(tmp_path, TWO, schema="x/1")

    with pytest.raises(ValueError, match=f"^{path}: schema must be 'ace.seed_playbook/1', got 'x/1'$"):
        load_seed(path)


@pytest.mark.parametrize("bad", [
    {"section": "", "content": "x"},
    {"section": "domain_knowledge", "content": "  "},
    {"section": "domain_knowledge"},
])
def test_a_seed_bullet_without_section_or_content_is_refused(tmp_path, bad):
    with pytest.raises(ValueError, match="bullet 0: (section|content) must be a non-empty string"):
        load_seed(_seed(tmp_path, [bad]))


def test_load_seed_without_a_file_returns_nothing(tmp_path):
    assert load_seed(tmp_path / "missing.json") == []


def test_the_default_seed_path_is_read_at_call_time(tmp_path, manager, monkeypatch):
    monkeypatch.setattr("acezero.playbook.seed.SEED_PATH", _seed(tmp_path, TWO))

    assert open_playbook(manager, "pb") == 2
