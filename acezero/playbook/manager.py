# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""
Playbook Manager - Core playbook operations.
Based on PRD Section 4: Core Features
"""
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from acezero.audit.schemas import AuditEventType
from acezero.config.settings import settings
from acezero.playbook.content_safety import (
    NEEDS_REVIEW_TAG,
    ContentRejectedError,
    Verdict,
    screen_bullet_content,
)
from acezero.playbook.deduplication import BulletDeduplicator
from acezero.storage.schemas import (
    Bullet,
    BulletCreate,
    DeltaBullet,
    Playbook,
    PlaybookCreate,
    PlaybookMetadata,
)
from acezero.utils.curated_rules import CURATED_TAG, evictable
from acezero.utils.embedding import get_embedding_service
from acezero.utils.id_generator import generate_bullet_id, generate_playbook_id
from acezero.utils.lesson_memory import REVIEWED_TAG, cosine, tombstone_match

logger = logging.getLogger(__name__)

def default_storage_path() -> Path:
    """<ACE home>/data/playbooks (acezero/config/paths.py): the checkout in a
    source tree, ~/.acezero when installed, or ACE_HOME."""
    from acezero.config.paths import ace_home

    return ace_home() / "data" / "playbooks"


def rule_view(bullet: Bullet) -> dict:
    """The plain-dict view of a bullet that acezero.utils.curated_rules reads."""
    return {
        "id": bullet.id,
        "section": bullet.section,
        "content": bullet.content,
        "tags": list(bullet.tags or []),
        "helpful_count": bullet.helpful_count,
        "harmful_count": bullet.harmful_count,
    }


class PlaybookManager:
    """
    Manages playbook operations: creation, updates, merging, and retrieval.

    Features (PRD Section 4.1-4.3):
    - Incremental delta updates
    - Semantic de-duplication
    - Fine-grained retrieval
    - Token budget management
    """

    def __init__(self, storage_path: str | None = None) -> None:
        self.token_budget_per_section = settings.token_budget_per_section
        self.enable_redundancy_checking = settings.enable_redundancy_checking
        # #98: eviction ranks by feedback, which only CGR3 runs record. A run
        # without CGR3 sets this False so a full section keeps its bullets
        # instead of evicting oldest-first on no evidence.
        self.evict_when_full = True
        # When set, every eviction appends PLAYBOOK_BULLET_EVICTED to the
        # audit log as eviction_actor_id; without it an eviction leaves
        # only a log line, so the playbook can't be rebuilt from the audit
        # trail. Callers that own an audit client wire it in.
        self.audit_client: Any = None
        self.eviction_actor_id = "playbook-budget"
        self.dedup_threshold = settings.deduplication_similarity_threshold

        # In-memory playbook storage
        self._playbooks: dict[str, Playbook] = {}
        self._bullet_counter: int = 0

        # File-based persistence
        # Default anchored to the ACE checkout, like the audit DB
        # (default_local_audit_url), not the CWD -- otherwise running `ace`
        # from another directory silently starts an empty playbook (#88).
        self.storage_path = Path(storage_path) if storage_path else default_storage_path()
        self.storage_path.mkdir(parents=True, exist_ok=True)

        # Load existing playbooks from disk
        self._load_all_playbooks()

    def get_or_create_playbook(self, playbook_id: str, domain: str = "general") -> Playbook:
        """Return an existing playbook or create one with the exact ID supplied."""
        existing = self.get_playbook(playbook_id)
        if existing is not None:
            return existing

        now = datetime.now(UTC).replace(tzinfo=None)
        playbook = Playbook(
            playbook_id=playbook_id,
            version="0.1.0",
            metadata=PlaybookMetadata(domain=domain, base_model="", total_tokens=0, total_bullets=0),
            sections={
                "strategies_and_hard_rules": [],
                "test_assertion_rules": [],
                "code_snippets": [],
                "troubleshooting": [],
                "domain_knowledge": [],
                "session-wins": [],
                "global-go-bullets": [],
            },
            created_at=now,
            updated_at=now,
        )
        self._playbooks[playbook_id] = playbook
        self._save_playbook(playbook_id)
        logger.info(f"Created playbook '{playbook_id}' for domain '{domain}'")
        return playbook

    def create_playbook(self, create_data: PlaybookCreate) -> Playbook:
        """
        Create a new empty playbook.

        Args:
            create_data: Playbook creation parameters

        Returns:
            Newly created playbook
        """
        playbook_id = generate_playbook_id()
        now = datetime.now(UTC).replace(tzinfo=None)

        metadata = PlaybookMetadata(
            domain=create_data.domain,
            base_model=create_data.base_model,
            total_tokens=0,
            total_bullets=0,
        )

        playbook = Playbook(
            playbook_id=playbook_id,
            version="0.1.0",
            metadata=metadata,
            sections={
                "strategies_and_hard_rules": [],
                "test_assertion_rules": [],
                "code_snippets": [],
                "troubleshooting": [],
                "domain_knowledge": [],
                "session-wins": [],
                "global-go-bullets": [],
            },
            created_at=now,
            updated_at=now,
        )

        self._playbooks[playbook_id] = playbook
        logger.info(f"Created playbook {playbook_id} for domain '{create_data.domain}'")

        # Auto-save to disk
        self._save_playbook(playbook_id)

        return playbook

    def get_playbook(self, playbook_id: str) -> Playbook | None:
        """
        Retrieve a playbook by ID.

        Args:
            playbook_id: Unique playbook identifier

        Returns:
            Playbook if found, None otherwise
        """
        return self._playbooks.get(playbook_id)

    def add_bullet(
        self,
        playbook_id: str,
        bullet_data: BulletCreate,
        auto_save: bool = True,
    ) -> Bullet:
        """
        Add a new bullet to a playbook.

        Args:
            playbook_id: Target playbook ID
            bullet_data: Bullet content and metadata

        Returns:
            Created bullet with ID and metadata

        Raises:
            ValueError: If playbook not found or section invalid
        """
        playbook = self.get_playbook(playbook_id)
        if not playbook:
            raise ValueError(f"Playbook {playbook_id} not found")

        if bullet_data.section not in playbook.sections:
            raise ValueError(f"Invalid section: {bullet_data.section}")

        # Universal content-safety backstop (acezero-z51): bullets get
        # concatenated verbatim into future Generator/Worker prompts, so a
        # clear instruction-hijack/delimiter-spoofing pattern is rejected
        # regardless of caller — no legitimate internal bullet should ever
        # match these. Provenance-specific FLAG-tier handling (low confidence
        # + needs-review tag) belongs at the untrusted entry points
        # (acezero/mcp/tools.py::_handle_learn, PlaybookManager.apply_delta),
        # since only they know whether the content's provenance is trusted.
        screen = screen_bullet_content(bullet_data.content)
        if screen.verdict == Verdict.REJECT:
            raise ContentRejectedError(
                f"Bullet content rejected by safety screen: {'; '.join(screen.reasons)}"
            )

        # Generate unique bullet ID
        self._bullet_counter += 1
        bullet_id = generate_bullet_id(self._bullet_counter)

        # Generate embedding for bullet content
        embedding = None
        try:
            embedding_service = get_embedding_service()
            embedding = embedding_service.embed_text(bullet_data.content)
            logger.debug(f"Generated embedding for bullet {bullet_id}")
        except Exception as e:
            logger.warning(f"Failed to generate embedding for bullet {bullet_id}: {e}")

        # Create bullet with model provenance and context
        now = datetime.now(UTC).replace(tzinfo=None)
        bullet = Bullet(
            id=bullet_id,
            content=bullet_data.content,
            section=bullet_data.section,
            tags=bullet_data.tags,
            helpful_count=0,
            harmful_count=0,
            created_at=now,
            last_used=None,
            embedding=embedding,
            created_by_model=bullet_data.created_by_model,
            model_provider=bullet_data.model_provider,
            license_type=bullet_data.license_type,
            # Contextual retrieval fields -- previously only
            # confidence_score/applicable_domains/project_ids/team_id were
            # forwarded here; valid_from/valid_until/tech_context were
            # silently dropped even when a caller set them on BulletCreate,
            # so score_temporal()'s validity window and score_tech_stack()
            # could never actually see them post-persistence.
            confidence_score=bullet_data.confidence_score,
            applicable_domains=bullet_data.applicable_domains,
            project_ids=bullet_data.project_ids,
            team_id=bullet_data.team_id,
            valid_from=bullet_data.valid_from,
            valid_until=bullet_data.valid_until,
            tech_context=bullet_data.tech_context,
            # Provenance
            created_by_type=bullet_data.created_by_type,
            created_by_id=bullet_data.created_by_id,
            source_conversation_id=bullet_data.source_conversation_id,
        )

        # Add to playbook
        playbook.sections[bullet_data.section].append(bullet)
        playbook.metadata.total_bullets += 1
        playbook.updated_at = now

        # Update version (increment patch)
        self._increment_version(playbook)

        logger.info(f"Added bullet {bullet_id} to playbook {playbook_id} section '{bullet_data.section}'")

        # Auto-save to disk (unless disabled for batch operations)
        if auto_save:
            self._save_playbook(playbook_id)

        return bullet

    def apply_delta(
        self,
        playbook_id: str,
        delta_bullets: list[DeltaBullet],
        *,
        honour_tombstones: bool = True,
    ) -> list[Bullet]:
        """
        Apply delta updates to playbook (PRD Section 4.1).

        Incremental update mechanism that adds new bullets without
        full rewrite. Optionally checks for redundancy.

        Args:
            playbook_id: Target playbook ID
            delta_bullets: List of new bullets to add

        Returns:
            List of added bullets

        Raises:
            ValueError: If playbook not found
        """
        playbook = self.get_playbook(playbook_id)
        if not playbook:
            raise ValueError(f"Playbook {playbook_id} not found")

        added_bullets: list[Bullet] = []
        # Bullets this call adds are never evicted to make room for a later
        # delta in the same call (#92).
        added_ids: set[str] = set()

        for delta in delta_bullets:
            # features/lesson_memory.feature: a lesson a reviewer already
            # rejected is not relearned. Directives pass
            # honour_tombstones=False: a reviewer may re-add a text.
            if honour_tombstones and self._suppressed_by_tombstone(playbook, delta):
                continue

            # Check redundancy if enabled
            if self.enable_redundancy_checking:
                if self._is_redundant(playbook, delta):
                    logger.debug(
                        f"Skipping redundant bullet in section '{delta.section}': {delta.content[:50]}..."
                    )
                    continue

            # Token budget (#92): a full section evicts its least-valuable
            # bullets instead of silently refusing every new lesson forever.
            if not self._make_room(playbook, delta, protected_ids=added_ids):
                continue

            # Content safety (acezero-z51): Curator content is LLM-
            # synthesized from Reflector's analysis of a task, which is
            # attacker-influenced if the originating task/spec was
            # adversarial -- this is an untrusted entry point, same as
            # acezero/mcp/tools.py::_handle_learn. Force a low starting
            # confidence (the BulletCreate default of 0.5 would otherwise
            # clear the default retrieval min_confidence=0.5 filter
            # immediately, with no real gating at all) and flag borderline
            # content for human review rather than trusting it outright.
            screen = screen_bullet_content(delta.content)
            tags = list(delta.tags)
            if screen.verdict == Verdict.FLAG and NEEDS_REVIEW_TAG not in tags:
                tags.append(NEEDS_REVIEW_TAG)

            bullet_create = BulletCreate(
                content=delta.content,
                section=delta.section,
                tags=tags,
                confidence_score=0.3,
                team_id=delta.team_id,
                project_ids=delta.project_ids,
                applicable_domains=delta.applicable_domains,
                tech_context=delta.tech_context,
            )
            try:
                bullet = self.add_bullet(playbook_id, bullet_create, auto_save=False)
            except ContentRejectedError as exc:
                logger.warning(f"Curator bullet rejected by safety screen: {exc}")
                continue
            added_bullets.append(bullet)
            added_ids.add(bullet.id)

            # Only remove what this bullet corrects once IT has actually
            # landed -- if the new bullet were rejected above (content
            # safety, token budget), removing the old guidance first would
            # leave neither instruction in the playbook.
            for superseded_id in delta.supersedes:
                # features/lesson_memory.feature: a reviewer's bullet is
                # only removed by a directive, and every supersede is audited
                # (ctx-02904 vanished through one with no record).
                target = self._find_bullet(playbook, superseded_id)
                if target is not None and REVIEWED_TAG in (target.tags or []):
                    logger.info(
                        f"Bullet {bullet.id} may not supersede reviewed bullet {superseded_id}"
                    )
                    continue
                if self.remove_bullet(playbook_id, superseded_id):
                    logger.info(
                        f"Bullet {bullet.id} supersedes {superseded_id} in playbook {playbook_id}"
                    )
                    self._emit_audit(
                        playbook_id, AuditEventType.PLAYBOOK_BULLET_SUPERSEDED,
                        {"bullet_id": superseded_id, "superseded_by": bullet.id},
                    )
                else:
                    logger.debug(
                        f"supersedes target {superseded_id} not found in playbook {playbook_id} "
                        "(already removed or never existed)"
                    )

        logger.info(
            f"Applied delta to playbook {playbook_id}: {len(added_bullets)}/{len(delta_bullets)} bullets added"
        )

        # Auto-save to disk if any bullets were added
        if added_bullets:
            self._save_playbook(playbook_id)

        return added_bullets

    def update_bullet_feedback(
        self,
        playbook_id: str,
        bullet_id: str,
        feedback: str,
    ) -> None:
        """
        Update bullet helpful/harmful counts and adjust confidence_score based on feedback.

        Confidence adjustment:
        - helpful: confidence increases asymptotically toward 1.0 (+10% of remaining gap)
        - harmful: confidence decreases by 0.15 (faster decay for bad patterns)
        - neutral: no confidence change

        Args:
            playbook_id: Playbook ID
            bullet_id: Bullet ID
            feedback: One of "helpful", "harmful", "neutral"

        Raises:
            ValueError: If playbook or bullet not found, or invalid feedback
        """
        playbook = self.get_playbook(playbook_id)
        if not playbook:
            raise ValueError(f"Playbook {playbook_id} not found")

        # Find bullet
        bullet = self._find_bullet(playbook, bullet_id)
        if not bullet:
            raise ValueError(f"Bullet {bullet_id} not found in playbook {playbook_id}")

        # Get current confidence (default 0.5 for bullets without it)
        current_confidence = getattr(bullet, 'confidence_score', 0.5)

        # Update counts and confidence
        if feedback == "helpful":
            bullet.helpful_count += 1
            if NEEDS_REVIEW_TAG in bullet.tags:
                # Flagged content (acezero-z51) can't be promoted by
                # ordinary positive feedback -- a human must call
                # clear_review_flag() first. Still record the helpful count
                # for visibility; just don't let it raise confidence.
                logger.info(
                    f"Bullet {bullet_id} is flagged ({NEEDS_REVIEW_TAG}) -- "
                    f"helpful feedback recorded but confidence not promoted"
                )
            else:
                # Increase confidence asymptotically toward 1.0
                # Each helpful feedback closes 10% of the gap to 1.0
                bullet.confidence_score = min(
                    1.0,
                    current_confidence + (1.0 - current_confidence) * 0.1
                )
        elif feedback == "harmful":
            bullet.harmful_count += 1
            # Decrease confidence more aggressively
            # Harmful patterns should decay faster than helpful ones grow
            bullet.confidence_score = max(
                0.0,
                current_confidence - 0.15
            )
        elif feedback == "neutral":
            pass  # No change to confidence
        else:
            raise ValueError(f"Invalid feedback: {feedback}")

        # Update last used timestamp
        bullet.last_used = datetime.now(UTC).replace(tzinfo=None)
        playbook.updated_at = datetime.now(UTC).replace(tzinfo=None)

        logger.debug(
            f"Updated feedback for bullet {bullet_id}: {feedback} "
            f"(confidence: {current_confidence:.2f} -> {bullet.confidence_score:.2f})"
        )

        # Auto-save to disk
        self._save_playbook(playbook_id)

    def clear_review_flag(self, playbook_id: str, bullet_id: str) -> Bullet:
        """Human review action: clear a bullet's needs-review flag.

        Removes NEEDS_REVIEW_TAG so future "helpful" feedback can promote its
        confidence_score again (acezero-z51). Does not itself change
        confidence_score — a human clearing the flag is vouching for the
        content, not instantly promoting it.

        Raises:
            ValueError: If playbook or bullet not found.
        """
        playbook = self.get_playbook(playbook_id)
        if not playbook:
            raise ValueError(f"Playbook {playbook_id} not found")

        bullet = self._find_bullet(playbook, bullet_id)
        if not bullet:
            raise ValueError(f"Bullet {bullet_id} not found in playbook {playbook_id}")

        if NEEDS_REVIEW_TAG in bullet.tags:
            bullet.tags = [t for t in bullet.tags if t != NEEDS_REVIEW_TAG]
            playbook.updated_at = datetime.now(UTC).replace(tzinfo=None)
            logger.info(f"Cleared {NEEDS_REVIEW_TAG} flag on bullet {bullet_id} (human review)")
            self._save_playbook(playbook_id)

        return bullet

    def mark_curated(self, playbook_id: str, bullet_id: str) -> bool:
        """Human review action: tag a bullet CURATED_TAG (features/
        curated_rules.feature), so GREEN serves it on every cycle and
        eviction never removes it. True when the tag was added, False when
        the bullet already had it.

        Raises:
            ValueError: If playbook or bullet not found.
        """
        playbook = self.get_playbook(playbook_id)
        if not playbook:
            raise ValueError(f"Playbook {playbook_id} not found")

        bullet = self._find_bullet(playbook, bullet_id)
        if not bullet:
            raise ValueError(f"Bullet {bullet_id} not found in playbook {playbook_id}")

        if CURATED_TAG in bullet.tags:
            return False
        bullet.tags = [*bullet.tags, CURATED_TAG]
        playbook.updated_at = datetime.now(UTC).replace(tzinfo=None)
        logger.info(f"Tagged bullet {bullet_id} {CURATED_TAG} in playbook {playbook_id}")
        self._save_playbook(playbook_id)
        return True

    def get_section_bullets(
        self,
        playbook_id: str,
        section: str,
    ) -> list[Bullet]:
        """
        Get all bullets in a specific section.

        Args:
            playbook_id: Playbook ID
            section: Section name

        Returns:
            List of bullets in section

        Raises:
            ValueError: If playbook not found or invalid section
        """
        playbook = self.get_playbook(playbook_id)
        if not playbook:
            raise ValueError(f"Playbook {playbook_id} not found")

        if section not in playbook.sections:
            raise ValueError(f"Invalid section: {section}")

        return playbook.sections[section]

    def get_bullets(self, section: str, playbook_id: str | None = None) -> list[str]:
        """Return bullet content strings for a section; see get_bullets_with_ids."""
        return [content for _, content in self.get_bullets_with_ids(section, playbook_id)]

    def get_bullets_with_ids(
        self, section: str, playbook_id: str | None = None,
    ) -> list[tuple[str, str]]:
        """Return (bullet_id, content) pairs for a section.

        With playbook_id, only that playbook's bullets (empty if it doesn't
        exist). Without it, every loaded playbook's -- which, with
        data/playbooks holding 148 of them, put ~43k tokens of unrelated
        projects' guidance into every GREEN prompt until WorkerAgent was
        scoped (#97). Callers that know their playbook should pass it.

        Callers that need to correlate retrieval with downstream cycle outcomes
        (e.g. WorkerAgent recording retrieved_bullet_ids for the audit trail)
        need the id -- get_bullets() alone discards it.
        """
        if playbook_id is None:
            playbooks = list(self._playbooks.values())
        else:
            playbook = self.get_playbook(playbook_id)
            playbooks = [playbook] if playbook else []
        result = []
        for playbook in playbooks:
            for bullet in playbook.sections.get(section, []):
                result.append((bullet.id, bullet.content))
        return result

    def get_all_bullets(self, playbook_id: str) -> list[Bullet]:
        """
        Get all bullets across all sections.

        Args:
            playbook_id: Playbook ID

        Returns:
            List of all bullets

        Raises:
            ValueError: If playbook not found
        """
        playbook = self.get_playbook(playbook_id)
        if not playbook:
            raise ValueError(f"Playbook {playbook_id} not found")

        all_bullets = []
        for bullets in playbook.sections.values():
            all_bullets.extend(bullets)

        return all_bullets

    def get_playbooks_by_domain(self, domain: str) -> list[Playbook]:
        """
        Get all playbooks for a specific domain.

        Args:
            domain: Domain name

        Returns:
            List of playbooks matching the domain
        """
        return [
            playbook
            for playbook in self._playbooks.values()
            if playbook.metadata.domain == domain
        ]

    def get_cross_model_bullets(
        self,
        primary_playbook_id: str,
        include_primary: bool = True,
    ) -> dict[str, list[Bullet]]:
        """
        Get bullets from all playbooks in the same domain as the primary playbook.

        Args:
            primary_playbook_id: Primary playbook ID
            include_primary: Whether to include bullets from primary playbook

        Returns:
            Dictionary mapping playbook_id to list of bullets
        """
        primary_playbook = self.get_playbook(primary_playbook_id)
        if not primary_playbook:
            raise ValueError(f"Playbook {primary_playbook_id} not found")

        domain = primary_playbook.metadata.domain
        domain_playbooks = self.get_playbooks_by_domain(domain)

        result = {}
        for playbook in domain_playbooks:
            # Skip primary playbook if requested
            if not include_primary and playbook.playbook_id == primary_playbook_id:
                continue

            # Get all bullets from this playbook
            bullets = []
            for section_bullets in playbook.sections.values():
                bullets.extend(section_bullets)

            if bullets:
                result[playbook.playbook_id] = bullets

        return result

    def remove_bullet(
        self,
        playbook_id: str,
        bullet_id: str,
    ) -> bool:
        """
        Remove a bullet from playbook.

        Args:
            playbook_id: Playbook ID
            bullet_id: Bullet ID to remove

        Returns:
            True if removed, False if not found

        Raises:
            ValueError: If playbook not found
        """
        playbook = self.get_playbook(playbook_id)
        if not playbook:
            raise ValueError(f"Playbook {playbook_id} not found")

        # Search all sections
        for _section_name, bullets in playbook.sections.items():
            for i, bullet in enumerate(bullets):
                if bullet.id == bullet_id:
                    bullets.pop(i)
                    playbook.metadata.total_bullets -= 1
                    playbook.updated_at = datetime.now(UTC).replace(tzinfo=None)
                    self._increment_version(playbook)
                    logger.info(f"Removed bullet {bullet_id} from playbook {playbook_id}")

                    # Auto-save to disk
                    self._save_playbook(playbook_id)

                    return True

        return False

    def deprecate_bullet(
        self,
        playbook_id: str,
        bullet_id: str,
        reason: str,
        *,
        audit_client: Any = None,
        actor_id: str = "playbook-pruner",
    ) -> bool:
        """Remove a bullet for a stated reason (e.g. negative causal
        uplift) and, when an audit_client is supplied, append a
        PLAYBOOK_BULLET_DEPRECATED event to the hash-chained audit log --
        remove_bullet() itself has no audit trail, since most of its
        callers (dedup, content-safety rejection) don't need one.

        Best-effort on the audit side: emit_simple failing/raising never
        undoes the removal that already happened -- the playbook write and
        the audit write are two separate operations, and losing the audit
        record is preferable to silently leaving a known-bad bullet active
        because of an unrelated audit-store outage.

        Returns:
            True if the bullet was found and removed, False otherwise
            (matching remove_bullet's own return contract). No audit event
            is emitted when nothing was actually removed.

        Raises:
            ValueError: If playbook not found (propagated from remove_bullet).
        """
        playbook = self.get_playbook(playbook_id)
        bullet = self._find_bullet(playbook, bullet_id) if playbook else None
        removed = self.remove_bullet(playbook_id, bullet_id)
        if removed and bullet is not None:
            # features/lesson_memory.feature: remember the rejected lesson.
            playbook.tombstones.append({
                "id": bullet.id, "section": bullet.section, "content": bullet.content,
                "reason": reason, "embedding": bullet.embedding,
            })
            self._save_playbook(playbook_id)
        if removed and audit_client is not None:
            try:
                audit_client.emit_simple(
                    event_type=AuditEventType.PLAYBOOK_BULLET_DEPRECATED,
                    actor_id=actor_id,
                    payload={"bullet_id": bullet_id, "reason": reason},
                    playbook_id=playbook_id,
                )
            except Exception as exc:  # noqa: BLE001 -- audit is best-effort here
                logger.warning(f"PlaybookManager: failed to emit deprecation audit event: {exc}")
        return removed

    # ============================================================================
    # Private Helper Methods
    # ============================================================================

    def _find_bullet(self, playbook: Playbook, bullet_id: str) -> Bullet | None:
        """Find a bullet by ID across all sections."""
        for bullets in playbook.sections.values():
            for bullet in bullets:
                if bullet.id == bullet_id:
                    return bullet
        return None

    def _is_redundant(self, playbook: Playbook, delta: DeltaBullet) -> bool:
        """
        Check if delta bullet is redundant with existing bullets in the
        same section: exact match first (cheap), then semantic similarity
        via embeddings (PRD Section 4.2 -- matches the ACE paper's own
        Curator merge step, which explicitly dedupes "by comparing bullets
        via semantic embeddings"). This used to be exact-match only, with
        semantic comparison left as an unimplemented TODO -- found via
        forensic analysis of real curated output: batches of 3-6 bullets
        from one failure often restate the same point in different words
        (e.g. "Use os.path.abspath..." / "Check for path traversal..." /
        "Review file handling functions..."), none byte-identical, so none
        of them ever tripped the old check.
        """
        section_bullets = playbook.sections.get(delta.section, [])
        if not section_bullets:
            return False

        delta_normalized = delta.content.strip().lower()
        for bullet in section_bullets:
            if bullet.content.strip().lower() == delta_normalized:
                return True

        try:
            delta_embedding = get_embedding_service().embed_text(delta.content)
        except Exception as e:
            logger.warning(f"Could not compute embedding for redundancy check: {e}")
            return False
        if delta_embedding is None:
            return False

        for bullet in section_bullets:
            if bullet.embedding is None:
                continue
            similarity = BulletDeduplicator._cosine_similarity(bullet.embedding, delta_embedding)
            if similarity >= self.dedup_threshold:
                logger.debug(
                    f"Semantic duplicate detected (similarity={similarity:.3f}): "
                    f"'{delta.content[:50]}...' ~= '{bullet.content[:50]}...'"
                )
                return True

        return False

    def _make_room(
        self, playbook: Playbook, delta: DeltaBullet, protected_ids: set[str],
    ) -> bool:
        """Evict bullets from delta.section until delta fits its token budget.

        Returns False (evicting nothing) when the bullet can't fit even after
        every evictable bullet is gone. Only unproven or net-harmful bullets
        (helpful_count <= harmful_count) that are not curated are evictable
        (curated_rules.evictable), lowest value first:
        net feedback, then confidence, then least recently used/created. With
        no feedback recorded anywhere this is oldest-first, so a new lesson
        displaces the stalest unproven one, never a proven one. Bullets
        delta supersedes are about to be removed anyway, so they count as
        free space, and protected_ids (added earlier in this apply_delta)
        are kept.

        Token estimate: ~4 chars per token, same as the budget setting.
        """
        budget_chars = self.token_budget_per_section * 4
        superseded = set(delta.supersedes)
        section = playbook.sections.get(delta.section, [])
        used = sum(len(b.content) for b in section if b.id not in superseded)
        overflow = used + len(delta.content) - budget_chars
        if overflow <= 0:
            return True
        if not self.evict_when_full:
            logger.warning(
                f"Section '{delta.section}' is at its token budget "
                f"({self.token_budget_per_section}) and eviction is off "
                f"(no CGR3 feedback to rank by); skipping new bullet"
            )
            return False

        candidates = sorted(
            (
                b for b in section
                if b.id not in superseded
                and b.id not in protected_ids
                and evictable(rule_view(b))
            ),
            key=lambda b: (
                b.helpful_count - b.harmful_count,
                b.confidence_score,
                b.last_used or b.created_at,
            ),
        )
        victims = []
        for bullet in candidates:
            if overflow <= 0:
                break
            victims.append(bullet)
            overflow -= len(bullet.content)
        if overflow > 0:
            logger.warning(
                f"No room in section '{delta.section}' (token budget "
                f"{self.token_budget_per_section}) even after evicting every "
                f"unproven bullet; skipping new bullet"
            )
            return False

        victim_ids = {b.id for b in victims}
        section[:] = [b for b in section if b.id not in victim_ids]
        playbook.metadata.total_bullets -= len(victims)
        for bullet in victims:
            logger.info(
                f"Evicted bullet {bullet.id} from section '{delta.section}' to stay "
                f"within its token budget (helpful={bullet.helpful_count}, "
                f"harmful={bullet.harmful_count}): {bullet.content[:50]}..."
            )
            self._emit_eviction(playbook.playbook_id, bullet, delta)
        return True

    def _suppressed_by_tombstone(self, playbook: Playbook, delta: DeltaBullet) -> bool:
        """True (and audited) when delta matches a tombstone in its section.
        No embedding, no match: the lesson goes on to the other checks."""
        if not playbook.tombstones:
            return False
        try:
            embedding = get_embedding_service().embed_text(delta.content)
        except Exception as e:  # noqa: BLE001 -- as in _is_redundant
            logger.warning(f"Could not compute embedding for tombstone check: {e}")
            return False
        match = tombstone_match(
            embedding, delta.section, playbook.tombstones, settings.tombstone_similarity_threshold,
        )
        if match is None:
            return False
        logger.info(f"Suppressed lesson matching rejected {match['id']}: {delta.content[:60]}...")
        self._emit_audit(playbook.playbook_id, AuditEventType.PATTERN_SUPPRESSED, {
            "section": delta.section,
            "content_hash": delta.content_hash,
            "tombstone_id": match["id"],
            "similarity": round(cosine(embedding, match["embedding"]), 3),
        })
        return True

    def _emit_audit(self, playbook_id: str, event_type: AuditEventType, payload: dict) -> None:
        """Best-effort audit event under eviction_actor_id, as _emit_eviction."""
        if self.audit_client is None:
            return
        try:
            self.audit_client.emit_simple(
                event_type=event_type, actor_id=self.eviction_actor_id,
                payload=payload, playbook_id=playbook_id,
            )
        except Exception as exc:  # noqa: BLE001 -- audit is best-effort here
            logger.warning(f"PlaybookManager: failed to emit {event_type}: {exc}")

    def _emit_eviction(self, playbook_id: str, bullet: Bullet, delta: DeltaBullet) -> None:
        """PLAYBOOK_BULLET_EVICTED for one victim of _make_room. Best-effort,
        as in deprecate_bullet: a failed audit write never undoes the eviction."""
        if self.audit_client is None:
            return
        try:
            self.audit_client.emit_simple(
                event_type=AuditEventType.PLAYBOOK_BULLET_EVICTED,
                actor_id=self.eviction_actor_id,
                payload={
                    "bullet_id": bullet.id,
                    "section": bullet.section,
                    "content_hash": DeltaBullet(content=bullet.content, section=bullet.section).content_hash,
                    "helpful_count": bullet.helpful_count,
                    "harmful_count": bullet.harmful_count,
                    "admitted_content_hash": delta.content_hash,
                    "reason": "section token budget",
                },
                playbook_id=playbook_id,
            )
        except Exception as exc:  # noqa: BLE001 -- audit is best-effort here
            logger.warning(f"PlaybookManager: failed to emit eviction audit event: {exc}")

    def _increment_version(self, playbook: Playbook) -> None:
        """Increment playbook version (semantic versioning)."""
        parts = playbook.version.split(".")
        patch = int(parts[2]) + 1
        playbook.version = f"{parts[0]}.{parts[1]}.{patch}"

    def get_statistics(self, playbook_id: str) -> dict[str, Any]:
        """
        Get playbook statistics.

        Args:
            playbook_id: Playbook ID

        Returns:
            Dictionary with statistics

        Raises:
            ValueError: If playbook not found
        """
        playbook = self.get_playbook(playbook_id)
        if not playbook:
            raise ValueError(f"Playbook {playbook_id} not found")

        stats = {
            "playbook_id": playbook.playbook_id,
            "version": playbook.version,
            "domain": playbook.metadata.domain,
            "total_bullets": playbook.metadata.total_bullets,
            "sections": {},
        }

        for section_name, bullets in playbook.sections.items():
            helpful = sum(b.helpful_count for b in bullets)
            harmful = sum(b.harmful_count for b in bullets)
            total_feedback = helpful + harmful

            stats["sections"][section_name] = {
                "bullet_count": len(bullets),
                "helpful_count": helpful,
                "harmful_count": harmful,
                "helpful_ratio": helpful / total_feedback if total_feedback > 0 else 0.0,
            }

        return stats

    # ============================================================================
    # Persistence Methods
    # ============================================================================

    def _save_playbook(self, playbook_id: str) -> None:
        """
        Save a playbook to disk as JSON.

        Args:
            playbook_id: Playbook ID to save
        """
        playbook = self.get_playbook(playbook_id)
        if not playbook:
            logger.warning(f"Cannot save playbook {playbook_id}: not found")
            return

        file_path = self.storage_path / f"{playbook_id}.json"

        # Convert playbook to dict
        data = {
            "playbook_id": playbook.playbook_id,
            "version": playbook.version,
            "metadata": {
                "domain": playbook.metadata.domain,
                "base_model": playbook.metadata.base_model,
                "total_tokens": playbook.metadata.total_tokens,
                "total_bullets": playbook.metadata.total_bullets,
                # features/playbook_ids.feature: the manager's counter, so a
                # reload never re-issues the ID of a deprecated bullet.
                "highest_issued_id": self._bullet_counter,
            },
            "sections": {},
            "tombstones": playbook.tombstones,
            "created_at": playbook.created_at.isoformat(),
            "updated_at": playbook.updated_at.isoformat(),
        }

        # Convert bullets to dicts
        for section_name, bullets in playbook.sections.items():
            data["sections"][section_name] = [
                {
                    "id": b.id,
                    "content": b.content,
                    "section": b.section,
                    "tags": b.tags,
                    "helpful_count": b.helpful_count,
                    "harmful_count": b.harmful_count,
                    "created_at": b.created_at.isoformat(),
                    "last_used": b.last_used.isoformat() if b.last_used else None,
                    "embedding": b.embedding,
                    "created_by_model": b.created_by_model,
                    "model_provider": b.model_provider,
                    "license_type": b.license_type,
                    # Contextual retrieval fields
                    "confidence_score": getattr(b, 'confidence_score', 0.5),
                    "applicable_domains": getattr(b, 'applicable_domains', None),
                    "project_ids": getattr(b, 'project_ids', None),
                    "team_id": getattr(b, 'team_id', None),
                    "tech_context": getattr(b, 'tech_context', None),
                    "valid_from": b.valid_from.isoformat() if getattr(b, 'valid_from', None) else None,
                    "valid_until": b.valid_until.isoformat() if getattr(b, 'valid_until', None) else None,
                    # Provenance
                    "created_by_type": getattr(b, 'created_by_type', 'ai'),
                    "created_by_id": getattr(b, 'created_by_id', None),
                    "source_conversation_id": getattr(b, 'source_conversation_id', None),
                }
                for b in bullets
            ]

        # Write to file
        with open(file_path, 'w') as f:
            json.dump(data, f, indent=2)

        logger.debug(f"Saved playbook {playbook_id} to {file_path}")

    def _load_playbook(self, file_path: Path) -> Playbook | None:
        """
        Load a playbook from disk.

        Args:
            file_path: Path to JSON file

        Returns:
            Loaded playbook or None if loading failed
        """
        try:
            with open(file_path) as f:
                data = json.load(f)

            # Recreate metadata
            metadata = PlaybookMetadata(
                domain=data["metadata"]["domain"],
                base_model=data["metadata"]["base_model"],
                total_tokens=data["metadata"]["total_tokens"],
                total_bullets=data["metadata"]["total_bullets"],
                highest_issued_id=data["metadata"].get("highest_issued_id", 0),
            )
            # The bullet scan below still raises it: playbooks saved before
            # highest_issued_id have no key, and an ID in use is never reissued.
            self._bullet_counter = max(self._bullet_counter, metadata.highest_issued_id)

            # Recreate bullets
            sections = {}
            for section_name, bullets_data in data["sections"].items():
                bullets = []
                for b_data in bullets_data:
                    bullet = Bullet(
                        id=b_data["id"],
                        content=b_data["content"],
                        section=b_data["section"],
                        tags=b_data["tags"],
                        helpful_count=b_data["helpful_count"],
                        harmful_count=b_data["harmful_count"],
                        created_at=datetime.fromisoformat(b_data["created_at"]),
                        last_used=datetime.fromisoformat(b_data["last_used"]) if b_data["last_used"] else None,
                        embedding=b_data.get("embedding"),
                        created_by_model=b_data.get("created_by_model"),
                        model_provider=b_data.get("model_provider"),
                        license_type=b_data.get("license_type"),
                        # Contextual retrieval fields
                        confidence_score=b_data.get("confidence_score", 0.5),
                        applicable_domains=b_data.get("applicable_domains"),
                        project_ids=b_data.get("project_ids"),
                        team_id=b_data.get("team_id"),
                        tech_context=b_data.get("tech_context"),
                        valid_from=datetime.fromisoformat(b_data["valid_from"]) if b_data.get("valid_from") else None,
                        valid_until=datetime.fromisoformat(b_data["valid_until"]) if b_data.get("valid_until") else None,
                        # Provenance
                        created_by_type=b_data.get("created_by_type", "ai"),
                        created_by_id=b_data.get("created_by_id"),
                        source_conversation_id=b_data.get("source_conversation_id"),
                    )
                    bullets.append(bullet)

                    # Update bullet counter
                    if bullet.id.startswith("ctx-"):
                        try:
                            num = int(bullet.id.split("-")[1])
                            self._bullet_counter = max(self._bullet_counter, num)
                        except (IndexError, ValueError):
                            pass

                sections[section_name] = bullets

            # Recreate playbook
            playbook = Playbook(
                playbook_id=data["playbook_id"],
                version=data["version"],
                metadata=metadata,
                sections=sections,
                tombstones=data.get("tombstones", []),
                created_at=datetime.fromisoformat(data["created_at"]),
                updated_at=datetime.fromisoformat(data["updated_at"]),
            )

            logger.debug(f"Loaded playbook {playbook.playbook_id} from {file_path}")
            return playbook

        except Exception as e:
            logger.error(f"Failed to load playbook from {file_path}: {e}")
            return None

    def _load_all_playbooks(self) -> None:
        """Load all playbooks from storage directory."""
        if not self.storage_path.exists():
            logger.debug(f"Storage path {self.storage_path} does not exist, skipping load")
            return

        json_files = list(self.storage_path.glob("*.json"))
        logger.info(f"Loading {len(json_files)} playbook(s) from {self.storage_path}")

        for file_path in json_files:
            playbook = self._load_playbook(file_path)
            if playbook:
                self._playbooks[playbook.playbook_id] = playbook
                logger.debug(f"Loaded playbook {playbook.playbook_id} ({playbook.metadata.total_bullets} bullets)")

    def save_all_playbooks(self) -> None:
        """Save all playbooks to disk."""
        for playbook_id in self._playbooks:
            self._save_playbook(playbook_id)
        logger.info(f"Saved {len(self._playbooks)} playbook(s)")

    def delete_playbook(self, playbook_id: str) -> bool:
        """
        Delete a playbook from memory and disk.

        Args:
            playbook_id: Playbook ID to delete

        Returns:
            True if deleted, False if not found
        """
        # Remove from memory
        if playbook_id in self._playbooks:
            del self._playbooks[playbook_id]

            # Remove file
            file_path = self.storage_path / f"{playbook_id}.json"
            if file_path.exists():
                file_path.unlink()
                logger.info(f"Deleted playbook {playbook_id}")
                return True

        return False
