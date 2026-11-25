# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""
Institutional Knowledge Service.

Central service for knowledge retrieval that any code generation consumer can use.
This is the main entry point for CGR³ functionality.
"""

import logging

from acezero.playbook.content_safety import NEEDS_REVIEW_TAG
from acezero.playbook.manager import rule_view
from acezero.retrieval.cgr3_retriever import ContextGraphRetriever
from acezero.retrieval.schemas import (
    KnowledgeResponse,
    RankedBullet,
    ReasoningVerdict,
    RetrievalContext,
)
from acezero.storage.schemas import Bullet
from acezero.utils.curated_rules import curated_guidance, is_curated, merge_guidance

logger = logging.getLogger(__name__)

# Probation band (#96): PlaybookManager.apply_delta writes every Curator
# bullet at this confidence (acezero-z51), below the default 0.5
# retrieval filter. Confidence only rises through feedback on bullets CGR3
# actually served (#95), so without a probation band no learned bullet could
# ever be served, marked or promoted. GREEN guidance serves at most
# MAX_PROBATIONARY of them, on their own budget, so unproven bullets never
# displace trusted ones; one that decays below the floor drops out.
PROBATION_FLOOR = 0.3
MAX_PROBATIONARY = 2
# GREEN guidance size (#100). While few bullets have graduated, probation
# fills the slots trusted bullets leave empty, up to this many in all, so a
# cold-start playbook still gets real guidance and the feedback that
# promotes it. As trusted bullets fill the slots, probation shrinks back to
# MAX_PROBATIONARY.
GREEN_TOP_K = 8


class InstitutionalKnowledgeService:
    """
    Central knowledge retrieval service for all code generation activities.

    Used by:
    - TDD Agent: Test patterns, implementation patterns
    - Code Gen (Claude Code, IDE plugins): "How we do things here"
    - ML Training: Hyperparameter decisions, architecture choices
    - PR Review: Pattern compliance checking

    The service provides:
    - Context-aware retrieval (CGR³)
    - Guidance on which patterns to apply vs. ask about
    - Integration with playbook storage

    Usage:
        service = InstitutionalKnowledgeService(playbook_manager)

        response = service.get_guidance(
            query="handle database connection timeout",
            context=RetrievalContext(
                team_id="backend",
                tech_stack={"python": "3.11", "database": "postgresql"},
            ),
        )

        # Patterns safe to apply
        for rb in response.apply:
            print(f"Apply: {rb.bullet.content}")

        # Patterns needing clarification
        for question in response.questions:
            print(f"Clarify: {question}")
    """

    def __init__(
        self,
        playbook_manager=None,
        retriever: ContextGraphRetriever | None = None,
        default_playbook_id: str | None = None,
    ):
        """
        Initialize the knowledge service.

        Args:
            playbook_manager: PlaybookManager for accessing bullets
            retriever: CGR³ retriever (default: creates new one)
            default_playbook_id: Default playbook to query
        """
        self.playbook_manager = playbook_manager
        self.retriever = retriever or ContextGraphRetriever()
        self.default_playbook_id = default_playbook_id

    def get_guidance(
        self,
        query: str,
        context: RetrievalContext | None = None,
        playbook_id: str | None = None,
        domain: str | None = None,
        top_k: int = 10,
        include_cross_playbook: bool = True,
        min_confidence: float = 0.5,
        project_id: str | None = None,
        exclude_curated: bool = False,
    ) -> KnowledgeResponse:
        """
        Get institutional knowledge guidance for a query.

        This is the main entry point for consumers.

        Args:
            query: What knowledge are you looking for?
            context: Request context (team, project, tech stack, etc.)
            playbook_id: Specific playbook to query (default: project's playbook)
            domain: Filter by domain (e.g., "tdd", "ml", "architecture")
            top_k: Maximum results to return
            include_cross_playbook: Whether to include patterns from other playbooks
            min_confidence: Minimum confidence_score threshold (default 0.5).
                           Patterns below this threshold are not surfaced.
            project_id: Filter to patterns applicable to this project.
            exclude_curated: Leave curated bullets out of the search (GREEN
                serves them separately, so they never take a ranked slot).

        Returns:
            KnowledgeResponse with categorized patterns and clarifying questions
        """
        # Get bullets to search (with confidence and project filtering)
        bullets = self._get_bullets(
            playbook_id=playbook_id or self.default_playbook_id,
            domain=domain,
            include_cross_playbook=include_cross_playbook,
            min_confidence=min_confidence,
            project_id=project_id,
        )
        if exclude_curated:
            bullets = [b for b in bullets if not is_curated(rule_view(b))]

        if not bullets:
            logger.warning(f"No bullets found for query: {query}")
            return KnowledgeResponse(query=query, context=context)

        # Run CGR³ retrieval. min_confidence is forwarded again here --
        # ContextGraphRetriever.retrieve() re-applies its own confidence
        # filter via base_retriever.retrieve(), independent of the
        # pre-filtering _get_bullets() already did above.
        return self.retriever.retrieve(
            query=query,
            bullets=bullets,
            context=context,
            top_k=top_k,
            min_confidence=min_confidence,
        )

    def get_guidance_for_tdd(
        self,
        test_name: str,
        implementation_context: str,
        context: RetrievalContext | None = None,
    ) -> KnowledgeResponse:
        """
        Get guidance specifically for TDD cycles.

        Args:
            test_name: Name of the test being written
            implementation_context: What's being implemented
            context: Request context

        Returns:
            KnowledgeResponse with TDD-relevant patterns
        """
        query = f"writing test {test_name}: {implementation_context}"

        # Ensure context has TDD domain
        if context is None:
            context = RetrievalContext(domain="tdd")
        elif not context.domain:
            context.domain = "tdd"

        return self.get_guidance(query, context, domain="tdd")

    def get_guidance_for_implementation(
        self,
        feature_description: str,
        context: RetrievalContext | None = None,
    ) -> KnowledgeResponse:
        """
        Get guidance for implementing a feature.

        Args:
            feature_description: What feature is being implemented
            context: Request context

        Returns:
            KnowledgeResponse with implementation patterns
        """
        query = f"implementing: {feature_description}"
        response = self.get_guidance(
            query=query, context=context, top_k=GREEN_TOP_K, exclude_curated=True,
        )
        slots = max(MAX_PROBATIONARY, GREEN_TOP_K - len(response.apply))
        probation = self._probationary_guidance(query, context, top_k=slots)
        response.apply.extend(probation.apply)
        response.ask_first.extend(probation.ask_first)
        response.total_candidates += probation.total_candidates
        response.apply = self._with_curated(response.apply)
        return response

    def _with_curated(self, ranked: list[RankedBullet]) -> list[RankedBullet]:
        """The primary playbook's curated rules (features/curated_rules.feature:
        bullets a person approved, served ahead of GREEN_TOP_K on
        curated_guidance's own character budget), then `ranked` without them
        (merge_guidance). Overflow is logged, never served: a person prunes
        curated rules with a directive."""
        playbook = (
            self.playbook_manager.get_playbook(self.default_playbook_id)
            if self.playbook_manager is not None and self.default_playbook_id
            else None
        )
        if playbook is None:
            return ranked
        bullets = [b for section in playbook.sections.values() for b in section]
        guidance = curated_guidance([rule_view(b) for b in bullets])
        if guidance["overflow"]:
            logger.warning(
                f"Curated rules in playbook {self.default_playbook_id} exceed their "
                f"character budget; not served: {', '.join(guidance['overflow'])}"
            )
        by_id = {b.id: b for b in bullets}
        curated = [
            RankedBullet(
                bullet=by_id[entry["id"]],
                semantic_score=1.0,
                context_score=1.0,
                combined_score=1.0,
                verdict=ReasoningVerdict.APPLY,
                reasoning="curated rule",
            )
            for entry in guidance["served"]
        ]
        ranked_by_id = {rb.bullet.id: rb for rb in [*curated, *ranked]}
        merged = merge_guidance(
            [{"id": rb.bullet.id, "content": rb.bullet.content} for rb in curated],
            [{"id": rb.bullet.id, "content": rb.bullet.content} for rb in ranked],
        )
        return [ranked_by_id[entry["id"]] for entry in merged]

    def _probationary_guidance(
        self,
        query: str,
        context: RetrievalContext | None,
        min_confidence: float = 0.5,
        top_k: int = MAX_PROBATIONARY,
    ) -> KnowledgeResponse:
        """Up to top_k bullets from [PROBATION_FLOOR, min_confidence),
        ranked by CGR3 like any other. needs-review content is excluded: z51
        says flagged bullets wait for a human, so they must not be served.
        Only the primary playbook is read: feedback is recorded against the
        run's own playbook, so a bullet from elsewhere could never earn its
        way out and would hold a slot forever."""
        bullets = [
            b for b in self._get_bullets(
                playbook_id=self.default_playbook_id,
                domain=None,
                include_cross_playbook=False,
                min_confidence=PROBATION_FLOOR,
                project_id=None,
            )
            if getattr(b, 'confidence_score', 0.5) < min_confidence
            and NEEDS_REVIEW_TAG not in (b.tags or [])
            and not is_curated(rule_view(b))
        ]
        if not bullets:
            return KnowledgeResponse(query=query, context=context)
        return self.retriever.retrieve(
            query=query,
            bullets=bullets,
            context=context,
            top_k=top_k,
            min_confidence=PROBATION_FLOOR,
        )

    def get_anti_patterns(
        self,
        context_description: str,
        context: RetrievalContext | None = None,
    ) -> KnowledgeResponse:
        """
        Get anti-patterns to avoid.

        Args:
            context_description: What you're working on
            context: Request context

        Returns:
            KnowledgeResponse with anti-patterns
        """
        return self.get_guidance(
            query=f"anti-patterns avoid {context_description}",
            context=context,
            domain="anti-patterns",
        )

    def _get_bullets(
        self,
        playbook_id: str | None,
        domain: str | None,
        include_cross_playbook: bool,
        min_confidence: float = 0.5,
        project_id: str | None = None,
    ) -> list[Bullet]:
        """
        Get bullets from playbook(s) with confidence and context filtering.

        Args:
            playbook_id: Primary playbook ID
            domain: Filter by domain
            include_cross_playbook: Include other playbooks
            min_confidence: Minimum confidence_score threshold
            project_id: Filter to patterns applicable to this project

        Returns:
            List of bullets to search
        """
        if self.playbook_manager is None:
            logger.warning("No playbook manager configured")
            return []

        bullets = []

        # Get primary playbook
        if playbook_id:
            playbook = self.playbook_manager.get_playbook(playbook_id)
            if playbook:
                for section_bullets in playbook.sections.values():
                    bullets.extend(section_bullets)

        # Get cross-playbook bullets if requested
        if include_cross_playbook and hasattr(self.playbook_manager, '_playbooks'):
            for pb_id, pb in self.playbook_manager._playbooks.items():
                if pb_id == playbook_id:
                    continue  # Skip primary
                for section_bullets in pb.sections.values():
                    bullets.extend(section_bullets)

        # Filter by confidence threshold
        bullets = [
            b for b in bullets
            if getattr(b, 'confidence_score', 0.5) >= min_confidence
        ]

        # Filter by domain if specified
        if domain:
            bullets = [
                b for b in bullets
                if not getattr(b, 'applicable_domains', None)
                or domain in (b.applicable_domains or [])
                or domain in (b.tags or [])
            ]

        # Filter by project if specified
        if project_id:
            bullets = [
                b for b in bullets
                if not getattr(b, 'project_ids', None)
                or project_id in (b.project_ids or [])
            ]

        return bullets

    def format_guidance(
        self,
        response: KnowledgeResponse,
        include_ask_first: bool = False,
    ) -> str:
        """
        Format guidance response as text for injection into prompts.

        Args:
            response: KnowledgeResponse from get_guidance
            include_ask_first: Whether to include uncertain patterns

        Returns:
            Formatted text suitable for prompt injection
        """
        if not response.has_results:
            return "No relevant patterns found."

        lines = []

        if response.apply:
            lines.append("**Confirmed patterns (safe to apply):**")
            for rb in response.apply:
                lines.append(f"- {rb.bullet.content}")
            lines.append("")

        if include_ask_first and response.ask_first:
            lines.append("**Patterns that may apply (verify context):**")
            for rb in response.ask_first:
                gaps = ", ".join(g.description for g in rb.context_gaps)
                lines.append(f"- {rb.bullet.content}")
                lines.append(f"  *Note: {gaps}*")
            lines.append("")

        if not lines:
            # has_results was True (ask_first is non-empty) but
            # include_ask_first=False means neither branch above added
            # anything -- without this, the result was "" instead of the
            # same placeholder the "truly no results" case above returns.
            return "No relevant patterns found."

        return "\n".join(lines)


# Module-level service instance
_service_instance: InstitutionalKnowledgeService | None = None


def get_knowledge_service(
    playbook_manager=None,
    force_new: bool = False,
) -> InstitutionalKnowledgeService:
    """
    Get the knowledge service singleton.

    Args:
        playbook_manager: PlaybookManager to use (only for first call)
        force_new: Force creation of new instance

    Returns:
        InstitutionalKnowledgeService instance
    """
    global _service_instance

    if _service_instance is None or force_new:
        _service_instance = InstitutionalKnowledgeService(
            playbook_manager=playbook_manager,
        )

    return _service_instance
