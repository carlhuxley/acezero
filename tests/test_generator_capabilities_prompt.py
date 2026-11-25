# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""#90: the Reflector and Curator are told the generator has no tools, so
they don't write lessons like "grep the class first" that it can't act on."""
from datetime import UTC, datetime
from unittest.mock import MagicMock

from acezero.core.curator.module import Curator
from acezero.core.generator.capabilities import GENERATOR_CAPABILITIES
from acezero.core.reflector.module import Reflector
from acezero.storage.schemas import (
    EnvironmentFeedback,
    GeneratorOutput,
    Playbook,
    PlaybookMetadata,
    ReflectorOutput,
    TaskInput,
)


def _system_prompt(llm: MagicMock) -> str:
    call = llm.generate.call_args
    return call.kwargs.get("system_prompt") or call.args[1]


def test_reflector_system_prompt_states_generator_has_no_tools():
    llm = MagicMock()
    llm.generate.return_value = {"content": "### Root Cause\nx\n", "tokens_used": 1}
    Reflector(llm_client=llm, enable_iterative=False).reflect(
        TaskInput(id="t1", query="q"),
        GeneratorOutput(
            trajectory="", solution="", bullets_used=[], bullet_feedback={},
            latency_ms=0, tokens_used=0,
        ),
        EnvironmentFeedback(result="FAILED", feedback="boom"),
    )

    assert GENERATOR_CAPABILITIES in _system_prompt(llm)


def test_curator_system_prompt_states_generator_has_no_tools():
    now = datetime.now(UTC).replace(tzinfo=None)
    manager = MagicMock()
    manager.get_playbook.return_value = Playbook(
        playbook_id="pb1", version="0.1.0",
        metadata=PlaybookMetadata(domain="test", base_model="", total_tokens=0, total_bullets=0),
        sections={"strategies_and_hard_rules": [], "code_snippets": [], "troubleshooting": [], "domain_knowledge": []},
        created_at=now, updated_at=now,
    )
    llm = MagicMock()
    llm.generate.return_value = {"content": "", "tokens_used": 1}

    Curator(playbook_manager=manager, llm_client=llm).curate(
        ReflectorOutput(root_cause="guessed a constructor"), "pb1",
    )

    assert GENERATOR_CAPABILITIES in _system_prompt(llm)


def test_capabilities_note_forbids_action_style_lessons():
    assert "NO tools" in GENERATOR_CAPABILITIES
    assert "grep" in GENERATOR_CAPABILITIES
