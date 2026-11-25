# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import re
from pathlib import Path

from acezero.core.curator.module import Curator
from acezero.playbook.manager import PlaybookManager
from acezero.storage.schemas import DeltaBullet, ReflectorOutput


class _FakeLLMClient:
    def generate(self, prompt, system_prompt=None, temperature=None):
        return {"content": ""}


def test_synthesis_prompt_offers_test_assertion_rules_for_red_phase(tmp_path: Path):
    storage_dir = tmp_path / "playbooks"
    storage_dir.mkdir(parents=True, exist_ok=True)

    manager = PlaybookManager(storage_path=str(storage_dir))
    playbook = manager.get_or_create_playbook("proj")

    curator = Curator(manager, llm_client=_FakeLLMClient())

    reflector_output = ReflectorOutput(
        root_cause="test built DeltaBullet without its required section field"
    )

    prompt = curator._build_synthesis_prompt(
        reflector_output=reflector_output,
        playbook=playbook,
        playbook_stats={},
        task_context=None,
    )

    assert isinstance(prompt, str)
    assert "test_assertion_rules" in prompt
    assert re.search(
        r"test_assertion_rules[\s\S]{0,400}?(RED|writing tests|write tests|when writing tests)",
        prompt,
        re.IGNORECASE,
    ) is not None


def test_parse_synthesis_files_test_assertion_rules_bullet_into_section(tmp_path: Path):
    curator = Curator(PlaybookManager(storage_path=str(tmp_path)), llm_client=_FakeLLMClient())

    content = (
        "#### Section: test_assertion_rules\n"
        "- Build every pydantic fixture from the real schema's required fields\n"
    )

    result = curator._parse_synthesis(content, task_context=None)
    bullets, _ = result

    assert isinstance(bullets, list)
    assert len(bullets) == 1
    assert all(isinstance(b, DeltaBullet) for b in bullets)
    assert bullets[0].section == "test_assertion_rules"


class _StubPlaybookManager:
    def __init__(self, learned_rules):
        self._learned_rules = list(learned_rules)
        self.requested_sections = []

    def get_bullets(self, section, playbook_id=None):
        self.requested_sections.append(section)
        if section == "test_assertion_rules":
            return list(self._learned_rules)
        return []


def test_get_test_bullets_appends_learned_rule_alongside_all_defaults():
    from acezero.agents.worker_agent import _DEFAULT_TEST_RULES, WorkerAgent

    learned_rule = "Build fixtures from the real schema"
    manager = _StubPlaybookManager([learned_rule])

    agent = WorkerAgent(_FakeLLMClient(), playbook_manager=manager)

    result = agent._get_test_bullets()

    assert isinstance(result, list)
    assert len(result) > 0
    assert learned_rule in result
    for default_rule in _DEFAULT_TEST_RULES:
        assert default_rule in result


def test_get_test_bullets_returns_exact_defaults_when_no_learned_rules():
    from acezero.agents.worker_agent import _DEFAULT_TEST_RULES, WorkerAgent

    manager = _StubPlaybookManager([])

    agent = WorkerAgent(_FakeLLMClient(), playbook_manager=manager)

    result = agent._get_test_bullets()

    assert isinstance(result, list)
    assert result == list(_DEFAULT_TEST_RULES)


def test_get_test_bullets_learned_copy_of_default_rule_appears_once():
    from acezero.agents.worker_agent import _DEFAULT_TEST_RULES, WorkerAgent

    manager = _StubPlaybookManager([_DEFAULT_TEST_RULES[0]])

    agent = WorkerAgent(_FakeLLMClient(), playbook_manager=manager)

    result = agent._get_test_bullets()

    assert isinstance(result, list)
    assert result.count(_DEFAULT_TEST_RULES[0]) == 1
