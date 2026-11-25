# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for PlaybookManager.get_bullets(section) (acezero-7eo)."""

from acezero.playbook.manager import PlaybookManager
from acezero.storage.schemas import BulletCreate


def _manager(tmp_path):
    return PlaybookManager(storage_path=str(tmp_path / "playbook.json"))


def _add(pm, playbook_id, section, content):
    pm.add_bullet(playbook_id, BulletCreate(section=section, content=content))


# ---------------------------------------------------------------------------
# get_bullets — basic contract
# ---------------------------------------------------------------------------

class TestGetBullets:
    def test_returns_list(self, tmp_path):
        pm = _manager(tmp_path)
        pm.get_or_create_playbook("pb1")
        assert isinstance(pm.get_bullets("global-go-bullets"), list)

    def test_empty_when_no_playbooks_loaded(self, tmp_path):
        pm = _manager(tmp_path)
        assert pm.get_bullets("global-go-bullets") == []

    def test_empty_when_section_has_no_bullets(self, tmp_path):
        pm = _manager(tmp_path)
        pm.get_or_create_playbook("pb1")
        assert pm.get_bullets("global-go-bullets") == []

    def test_empty_when_section_absent_from_playbook(self, tmp_path):
        pm = _manager(tmp_path)
        pm.get_or_create_playbook("pb1")
        assert pm.get_bullets("strategies_and_hard_rules") == []

    def test_returns_content_strings_not_bullet_objects(self, tmp_path):
        pm = _manager(tmp_path)
        pm.get_or_create_playbook("pb1")
        _add(pm, "pb1", "global-go-bullets", "use errors.New for sentinel errors")
        result = pm.get_bullets("global-go-bullets")
        assert all(isinstance(s, str) for s in result)

    def test_returns_bullet_content_for_populated_section(self, tmp_path):
        pm = _manager(tmp_path)
        pm.get_or_create_playbook("pb1")
        _add(pm, "pb1", "global-go-bullets", "use errors.New for sentinel errors")
        result = pm.get_bullets("global-go-bullets")
        assert "use errors.New for sentinel errors" in result

    def test_returns_all_bullets_in_section(self, tmp_path):
        pm = _manager(tmp_path)
        pm.get_or_create_playbook("pb1")
        _add(pm, "pb1", "global-go-bullets", "prefer interfaces over concrete types")
        _add(pm, "pb1", "global-go-bullets", "use goroutines for concurrency")
        result = pm.get_bullets("global-go-bullets")
        assert len(result) == 2

    def test_does_not_return_bullets_from_other_sections(self, tmp_path):
        pm = _manager(tmp_path)
        pm.get_or_create_playbook("pb1")
        _add(pm, "pb1", "global-go-bullets", "go idiom")
        _add(pm, "pb1", "session-wins", "session win")
        result = pm.get_bullets("global-go-bullets")
        assert result == ["go idiom"]


# ---------------------------------------------------------------------------
# Multiple playbooks
# ---------------------------------------------------------------------------

class TestGetBulletsAcrossPlaybooks:
    def test_aggregates_across_multiple_playbooks(self, tmp_path):
        pm = _manager(tmp_path)
        pm.get_or_create_playbook("pb1")
        pm.get_or_create_playbook("pb2")
        _add(pm, "pb1", "global-go-bullets", "bullet from pb1")
        _add(pm, "pb2", "global-go-bullets", "bullet from pb2")
        result = pm.get_bullets("global-go-bullets")
        assert "bullet from pb1" in result
        assert "bullet from pb2" in result
        assert len(result) == 2

    def test_skips_playbooks_missing_the_section(self, tmp_path):
        pm = _manager(tmp_path)
        # Create a playbook without global-go-bullets by using raw create --
        # its mere existence in the DB is the point of this test, not the
        # variable itself.
        from acezero.storage.schemas import PlaybookCreate
        _pb2 = pm.create_playbook(PlaybookCreate(domain="test", base_model="gpt-4o"))
        pm.get_or_create_playbook("pb1")
        _add(pm, "pb1", "global-go-bullets", "only bullet")
        result = pm.get_bullets("global-go-bullets")
        assert result == ["only bullet"]


# ---------------------------------------------------------------------------
# GoLanguagePod integration with real PlaybookManager
# ---------------------------------------------------------------------------

class TestGoLanguagePodWithRealPlaybook:
    def test_pod_uses_playbook_bullets_not_defaults(self, tmp_path):
        from unittest.mock import MagicMock

        from acezero.agents.go_language_pod import GoLanguagePod
        from acezero.agents.language_pod import PhaseResult, PodSpec

        pm = _manager(tmp_path)
        pm.get_or_create_playbook("go-playbook")
        _add(pm, "go-playbook", "global-go-bullets", "always return error as last value")

        captured = []
        client = MagicMock()
        client.generate.side_effect = lambda prompt, **kw: captured.append(prompt) or {
            "content": "package pulse", "tokens_used": 10, "latency_ms": 5, "model": "gpt-4o"
        }

        orchestrator = MagicMock()
        orchestrator.pulse.return_value = PhaseResult(passed=True, output="ok", error=None)

        pod = GoLanguagePod(
            llm_client=client, project_root=tmp_path, orchestrator=orchestrator, playbook_manager=pm
        )
        spec = PodSpec(
            feature_requirement="Order processing",
            test_file=tmp_path / "order_test.go",
            implementation_file=tmp_path / "order.go",
            cycle_number=1,
        )

        pod.run_green(spec)

        assert any("always return error as last value" in p for p in captured)


# ---------------------------------------------------------------------------
# #97: scoping to one playbook
# ---------------------------------------------------------------------------

class TestScopedToOnePlaybook:
    """Unscoped reads sweep every playbook on disk -- in this repo that put
    ~43k tokens from 26 unrelated playbooks into every GREEN prompt (#97)."""

    def _two_playbooks(self, tmp_path):
        pm = _manager(tmp_path)
        for pb in ("mine", "other"):
            pm.get_or_create_playbook(pb)
            _add(pm, pb, "strategies_and_hard_rules", f"{pb} rule")
        return pm

    def test_playbook_id_limits_bullets_to_that_playbook(self, tmp_path):
        pm = self._two_playbooks(tmp_path)
        assert pm.get_bullets("strategies_and_hard_rules", playbook_id="mine") == ["mine rule"]

    def test_playbook_id_limits_bullets_with_ids_too(self, tmp_path):
        pm = self._two_playbooks(tmp_path)
        pairs = pm.get_bullets_with_ids("strategies_and_hard_rules", playbook_id="mine")
        assert [content for _, content in pairs] == ["mine rule"]

    def test_unknown_playbook_id_returns_nothing(self, tmp_path):
        pm = self._two_playbooks(tmp_path)
        assert pm.get_bullets("strategies_and_hard_rules", playbook_id="nope") == []

    def test_without_playbook_id_all_playbooks_are_still_read(self, tmp_path):
        # Go/TypeScript/Simulation pods rely on this and aren't scoped yet.
        pm = self._two_playbooks(tmp_path)
        assert sorted(pm.get_bullets("strategies_and_hard_rules")) == ["mine rule", "other rule"]
