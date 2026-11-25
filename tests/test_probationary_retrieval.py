# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""#96: Curator-learned bullets must be reachable by CGR3 on the GREEN path.

apply_delta writes every Curator bullet at confidence 0.3 (acezero-z51)
and retrieval filters at 0.5, and confidence only rises through feedback on
bullets CGR3 actually retrieved (#95) -- so without a probation band no
learned bullet could ever be served, marked, or promoted.

get_guidance_for_implementation (the entry point every pod's GREEN uses)
therefore runs a separate, small probation pass over bullets in
[PROBATION_FLOOR, min_confidence): capped at MAX_PROBATIONARY, never
displacing trusted results, and never serving needs-review content.

No live LLM or podman needed -- pure playbook/retrieval plumbing.
"""

import pytest

from acezero.playbook.content_safety import NEEDS_REVIEW_TAG
from acezero.playbook.manager import PlaybookManager
from acezero.playbook.retrieval import BulletRetriever
from acezero.retrieval.cgr3_retriever import ContextGraphRetriever
from acezero.retrieval.service import (
    GREEN_TOP_K,
    MAX_PROBATIONARY,
    PROBATION_FLOOR,
    InstitutionalKnowledgeService,
)
from acezero.storage.schemas import BulletCreate, DeltaBullet

_SECTION = "strategies_and_hard_rules"


@pytest.fixture
def playbook_manager(tmp_path):
    pm = PlaybookManager(storage_path=str(tmp_path / "playbooks"))
    pm.get_or_create_playbook("pb1")
    return pm


@pytest.fixture
def service(playbook_manager):
    return InstitutionalKnowledgeService(
        playbook_manager=playbook_manager,
        default_playbook_id="pb1",
        retriever=ContextGraphRetriever(base_retriever=BulletRetriever(similarity_threshold=0.0)),
    )


def _curator_write(pm, content, tags=None):
    """A bullet written exactly the way a real Curator delta lands."""
    added = pm.apply_delta("pb1", [DeltaBullet(section=_SECTION, content=content, tags=tags or [])])
    assert added and added[0].confidence_score == PROBATION_FLOOR
    return added[0]


def _served(response):
    return [rb.bullet.content for rb in response.apply + response.ask_first]


class TestProbationaryRetrieval:
    def test_fresh_curator_bullet_reaches_green_guidance(self, playbook_manager, service):
        _curator_write(playbook_manager, "Check arithmetic operators match intent.")
        response = service.get_guidance_for_implementation("arithmetic operators")
        assert "Check arithmetic operators match intent." in _served(response)

    def test_needs_review_bullet_is_never_served(self, playbook_manager, service):
        _curator_write(playbook_manager, "Flagged arithmetic advice.", tags=[NEEDS_REVIEW_TAG])
        response = service.get_guidance_for_implementation("arithmetic advice")
        assert "Flagged arithmetic advice." not in _served(response)

    # Distinct enough that apply_delta's semantic dedup keeps every one.
    _LESSONS = [
        "Prefer integer division when operands are counts.",
        "Guard modulo operators against a zero divisor.",
        "Use Decimal for currency arithmetic, never float.",
        "Parenthesise mixed bitwise and comparison operators.",
        "Check exponent operators for overflow on large inputs.",
        "Round half to even when reporting averaged scores.",
        "Compare floats with math.isclose, not equality.",
        "Validate that percentages stay within zero and one hundred.",
        "Normalise negative zero before formatting results.",
        "Reject NaN inputs at the API boundary.",
        "Keep unit conversions in one helper module.",
    ]

    def test_probationary_bullets_are_capped_once_trusted_ones_fill_guidance(
        self, playbook_manager, service,
    ):
        for i in range(GREEN_TOP_K):
            playbook_manager.add_bullet("pb1", BulletCreate(
                content=f"Trusted arithmetic operators rule {i}.", section=_SECTION,
                confidence_score=0.9,
            ))
        for lesson in self._LESSONS:
            _curator_write(playbook_manager, lesson)
        served = _served(service.get_guidance_for_implementation("arithmetic operators"))
        assert sum(c in self._LESSONS for c in served) == MAX_PROBATIONARY

    def test_cold_start_fills_guidance_with_probationary_bullets(self, playbook_manager, service):
        """#100: with nothing graduated yet, two slots would leave GREEN with
        almost no guidance and starve the feedback that promotes bullets."""
        for lesson in self._LESSONS:
            _curator_write(playbook_manager, lesson)
        served = _served(service.get_guidance_for_implementation("arithmetic operators"))
        assert len(served) == GREEN_TOP_K

    def test_probation_fills_only_the_slots_trusted_bullets_leave(self, playbook_manager, service):
        for i in range(GREEN_TOP_K - 3):
            playbook_manager.add_bullet("pb1", BulletCreate(
                content=f"Trusted arithmetic operators rule {i}.", section=_SECTION,
                confidence_score=0.9,
            ))
        for lesson in self._LESSONS:
            _curator_write(playbook_manager, lesson)
        served = _served(service.get_guidance_for_implementation("arithmetic operators"))
        assert sum(c in self._LESSONS for c in served) == 3

    def test_probationary_bullets_do_not_displace_trusted_ones(self, playbook_manager, service):
        for i in range(10):
            playbook_manager.add_bullet("pb1", BulletCreate(
                content=f"Trusted operator rule {i}.", section=_SECTION, confidence_score=0.9,
            ))
        _curator_write(playbook_manager, "Unproven operator lesson.")
        response = service.get_guidance_for_implementation("operator rule")
        served = _served(response)
        trusted_only = service.get_guidance("implementing: operator rule", top_k=GREEN_TOP_K)
        assert [c for c in served if c.startswith("Trusted")] == _served(trusted_only)
        assert "Unproven operator lesson." in served

    def test_bullet_decayed_below_floor_drops_out(self, playbook_manager, service):
        bullet = _curator_write(playbook_manager, "Harmful arithmetic advice.")
        playbook_manager.update_bullet_feedback("pb1", bullet.id, "harmful")
        response = service.get_guidance_for_implementation("arithmetic advice")
        assert "Harmful arithmetic advice." not in _served(response)

    def test_promoted_bullet_is_served_once_not_twice(self, playbook_manager, service):
        bullet = _curator_write(playbook_manager, "Promoted arithmetic advice.")
        for _ in range(4):  # 0.3 -> 0.37 -> 0.43 -> 0.49 -> 0.54
            playbook_manager.update_bullet_feedback("pb1", bullet.id, "helpful")
        response = service.get_guidance_for_implementation("arithmetic advice")
        assert _served(response).count("Promoted arithmetic advice.") == 1

    def test_other_playbooks_probationary_bullets_are_not_served(self, playbook_manager, service):
        # Feedback is recorded against the run's own playbook only, so a
        # probationary bullet from elsewhere could hold a slot forever
        # without ever earning promotion.
        playbook_manager.get_or_create_playbook("other")
        added = playbook_manager.apply_delta(
            "other", [DeltaBullet(section=_SECTION, content="Foreign arithmetic advice.")],
        )
        assert added
        response = service.get_guidance_for_implementation("arithmetic advice")
        assert "Foreign arithmetic advice." not in _served(response)

    def test_plain_get_guidance_keeps_the_z51_default(self, playbook_manager, service):
        _curator_write(playbook_manager, "Check arithmetic operators match intent.")
        response = service.get_guidance("arithmetic operators")
        assert _served(response) == []
