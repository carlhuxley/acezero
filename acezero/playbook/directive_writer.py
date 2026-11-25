# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""The playbook write path behind `ace apply-directive`.

Hand-written prerequisite of features/curation_directive.feature: an adapter
over PlaybookManager and LocalAuditClient, neither of which ACE's sandbox can
import (sentence_transformers/torch, the audit store). The ACE-built
acezero/utils/curation_directive.py only sees this duck-typed surface, via
acezero.cli.main._directive_writer.
"""

from __future__ import annotations

import logging
from pathlib import Path

from acezero.audit.local_client import LocalAuditClient, default_local_audit_url
from acezero.audit.schemas import AuditEventType
from acezero.playbook.manager import PlaybookManager
from acezero.storage.schemas import DeltaBullet
from acezero.utils.curated_rules import CURATED_TAG
from acezero.utils.lesson_memory import REVIEWED_TAG

logger = logging.getLogger(__name__)

ACTOR_ID = "curation-directive"


class DirectiveWriter:
    def __init__(
        self, project_root: Path, *, audit_url: str | None = None, storage_path: Path | None = None,
    ) -> None:
        # features/curation_directive.feature part 3: every project's playbook
        # lives in ACE's own data/playbooks, the store `ace tdd` uses, so
        # project_root no longer chooses the store (it opened
        # <project>/data/playbooks, and sample-backend's directives could
        # only be applied from the acezero checkout). storage_path is
        # for tests.
        self.manager = PlaybookManager(storage_path=str(storage_path) if storage_path else None)
        self.audit_client = LocalAuditClient(audit_url or default_local_audit_url())
        # A lesson that evicts unproven bullets to fit its section's budget
        # records each eviction under the directive's actor.
        self.manager.audit_client = self.audit_client
        self.manager.eviction_actor_id = ACTOR_ID

    def has_playbook(self, playbook_id: str) -> bool:
        return self.manager.get_playbook(playbook_id) is not None

    def bullet_content(self, playbook_id: str, bullet_id: str) -> str | None:
        """The live bullet's content; None when the bullet or playbook is gone."""
        if not self.has_playbook(playbook_id):
            return None
        for bullet in self.manager.get_all_bullets(playbook_id):
            if bullet.id == bullet_id:
                return bullet.content
        return None

    def deprecate(self, playbook_id: str, bullet_id: str, reason: str) -> bool:
        """Remove the bullet; emits PLAYBOOK_BULLET_DEPRECATED. False when it
        was already gone."""
        return self.manager.deprecate_bullet(
            playbook_id, bullet_id, reason,
            audit_client=self.audit_client, actor_id=ACTOR_ID,
        )

    def add(
        self, playbook_id: str, section: str, content: str, reason: str, *, curated: bool = True,
    ) -> str | None:
        """Add a bullet through apply_delta (so redundancy checking and section
        budgets apply as for learned bullets). Curated (the default), it is
        tagged CURATED_TAG: a person approved it, so GREEN serves it on every
        cycle and eviction never removes it (features/curated_rules.feature).
        With curated=False it is untagged, served only when retrieved, like
        a learned bullet. Returns its id, or None when dropped as redundant.
        Emits PATTERN_LEARNED with source "curation_directive" and curated
        for an added bullet."""
        # features/lesson_memory.feature: a reviewer's bullet is tagged
        # REVIEWED_TAG (the curator may not supersede it) and may re-add a
        # deprecated text (un-curating is a deprecate plus a re-add).
        delta = DeltaBullet(
            section=section, content=content,
            tags=[REVIEWED_TAG, CURATED_TAG] if curated else [REVIEWED_TAG],
        )
        added = self.manager.apply_delta(playbook_id, [delta], honour_tombstones=False)
        if not added:
            return None
        try:
            self.audit_client.emit_simple(
                event_type=AuditEventType.PATTERN_LEARNED,
                actor_id=ACTOR_ID,
                payload={
                    "section": delta.section,
                    "content_hash": delta.content_hash,
                    "source": "curation_directive",
                    "reason": reason,
                    "curated": curated,
                },
                playbook_id=playbook_id,
            )
        except Exception as exc:  # noqa: BLE001 -- audit is best-effort, as in deprecate_bullet
            logger.warning(f"DirectiveWriter: failed to emit PATTERN_LEARNED: {exc}")
        return added[0].id
