# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0


from unittest.mock import MagicMock

from acezero.audit.schemas import AuditEventType
from acezero.playbook.manager import PlaybookManager
from acezero.storage.schemas import BulletCreate, DeltaBullet
from acezero.utils.curated_rules import CURATED_TAG


def test_apply_delta_evicts_least_proven_bullet_when_all_are_helpful(
    tmp_path, monkeypatch
):
    class StubEmbeddingService:
        def embed_text(self, text):
            return [0.0]

    monkeypatch.setattr(
        "acezero.playbook.manager.get_embedding_service",
        lambda: StubEmbeddingService(),
    )
    manager = PlaybookManager(storage_path=str(tmp_path / "playbooks"))
    manager.token_budget_per_section = 10
    manager.get_or_create_playbook("pb1")

    a_bullet = manager.add_bullet(
        "pb1",
        BulletCreate(section="troubleshooting", content="a" * 20),
    )
    b_bullet = manager.add_bullet(
        "pb1",
        BulletCreate(section="troubleshooting", content="b" * 20),
    )

    for _ in range(3):
        manager.update_bullet_feedback("pb1", a_bullet.id, "helpful")
    manager.update_bullet_feedback("pb1", b_bullet.id, "helpful")

    added = manager.apply_delta(
        "pb1",
        [DeltaBullet(section="troubleshooting", content="c" * 20)],
    )

    assert len(added) == 1
    assert added[0].content == "c" * 20
    assert [
        bullet.content
        for bullet in manager.get_section_bullets("pb1", "troubleshooting")
    ] == ["a" * 20, "c" * 20]


def test_apply_delta_evicts_unproven_bullet_before_proven_bullet(tmp_path, monkeypatch):
    class StubEmbeddingService:
        def embed_text(self, text):
            return [0.0]

    monkeypatch.setattr(
        "acezero.playbook.manager.get_embedding_service",
        lambda: StubEmbeddingService(),
    )
    manager = PlaybookManager(storage_path=str(tmp_path / "playbooks"))
    manager.token_budget_per_section = 10
    manager.get_or_create_playbook("pb1")

    manager.add_bullet(
        "pb1",
        BulletCreate(section="troubleshooting", content="a" * 20),
    )
    b_bullet = manager.add_bullet(
        "pb1",
        BulletCreate(section="troubleshooting", content="b" * 20),
    )
    manager.update_bullet_feedback("pb1", b_bullet.id, "helpful")

    added = manager.apply_delta(
        "pb1",
        [DeltaBullet(section="troubleshooting", content="c" * 20)],
    )

    assert len(added) == 1
    assert [
        bullet.content
        for bullet in manager.get_section_bullets("pb1", "troubleshooting")
    ] == ["b" * 20, "c" * 20]


def test_apply_delta_preserves_curated_bullet_when_evicting_twice_helpful_bullet(
    tmp_path, monkeypatch
):
    class StubEmbeddingService:
        def embed_text(self, text):
            return [0.0]

    monkeypatch.setattr(
        "acezero.playbook.manager.get_embedding_service",
        lambda: StubEmbeddingService(),
    )
    manager = PlaybookManager(storage_path=str(tmp_path / "playbooks"))
    manager.token_budget_per_section = 10
    manager.get_or_create_playbook("pb1")

    manager.add_bullet(
        "pb1",
        BulletCreate(
            section="troubleshooting",
            content="a" * 20,
            tags=[CURATED_TAG],
        ),
    )
    b_bullet = manager.add_bullet(
        "pb1",
        BulletCreate(section="troubleshooting", content="b" * 20),
    )
    for _ in range(2):
        manager.update_bullet_feedback("pb1", b_bullet.id, "helpful")

    manager.apply_delta(
        "pb1",
        [DeltaBullet(section="troubleshooting", content="c" * 20)],
    )

    assert [
        bullet.content
        for bullet in manager.get_section_bullets("pb1", "troubleshooting")
    ] == ["a" * 20, "c" * 20]


def test_apply_delta_skips_new_bullet_when_section_contains_only_curated_bullets(
    tmp_path, monkeypatch, caplog
):
    class StubEmbeddingService:
        def embed_text(self, text):
            return [0.0]

    monkeypatch.setattr(
        "acezero.playbook.manager.get_embedding_service",
        lambda: StubEmbeddingService(),
    )
    manager = PlaybookManager(storage_path=str(tmp_path / "playbooks"))
    manager.token_budget_per_section = 10
    manager.get_or_create_playbook("pb1")

    manager.add_bullet(
        "pb1",
        BulletCreate(
            section="troubleshooting",
            content="a" * 20,
            tags=[CURATED_TAG],
        ),
    )
    manager.add_bullet(
        "pb1",
        BulletCreate(
            section="troubleshooting",
            content="b" * 20,
            tags=[CURATED_TAG],
        ),
    )

    caplog.set_level(30, logger="acezero.playbook.manager")
    added = manager.apply_delta(
        "pb1",
        [DeltaBullet(section="troubleshooting", content="c" * 20)],
    )

    assert added == []
    assert [
        bullet.content
        for bullet in manager.get_section_bullets("pb1", "troubleshooting")
    ] == ["a" * 20, "b" * 20]
    assert (
        "No room in section 'troubleshooting' (token budget 10) even after "
        "evicting every uncurated bullet; skipping new bullet"
        in [record.getMessage() for record in caplog.records]
    )


def test_apply_delta_audits_eviction_of_least_proven_bullet(tmp_path, monkeypatch):
    class StubEmbeddingService:
        def embed_text(self, text):
            return [0.0]

    monkeypatch.setattr(
        "acezero.playbook.manager.get_embedding_service",
        lambda: StubEmbeddingService(),
    )
    manager = PlaybookManager(storage_path=str(tmp_path / "playbooks"))
    manager.token_budget_per_section = 10
    manager.get_or_create_playbook("pb1")

    a_bullet = manager.add_bullet(
        "pb1",
        BulletCreate(section="troubleshooting", content="a" * 20),
    )
    b_bullet = manager.add_bullet(
        "pb1",
        BulletCreate(section="troubleshooting", content="b" * 20),
    )

    for _ in range(3):
        manager.update_bullet_feedback("pb1", a_bullet.id, "helpful")
    for _ in range(2):
        manager.update_bullet_feedback("pb1", b_bullet.id, "helpful")

    manager.audit_client = MagicMock()
    manager.apply_delta(
        "pb1",
        [DeltaBullet(section="troubleshooting", content="c" * 20)],
    )

    manager.audit_client.emit_simple.assert_called_once()
    call = manager.audit_client.emit_simple.call_args
    assert call.kwargs["event_type"] == AuditEventType.PLAYBOOK_BULLET_EVICTED
    assert {
        "bullet_id": b_bullet.id,
        "helpful_count": 2,
        "harmful_count": 0,
        "reason": "section token budget",
    }.items() <= call.kwargs["payload"].items()
