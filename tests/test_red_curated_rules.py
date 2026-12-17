# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import logging
from types import SimpleNamespace
from unittest.mock import MagicMock

from acezero.agents.language_pod import PodSpec
from acezero.agents.worker_agent import WorkerAgent


def test_red_prompt_shows_curated_test_rules_before_assertion_contract(tmp_path):
    assertion_rules = [
        SimpleNamespace(
            id="ctx-1",
            section="test_assertion_rules",
            content="Check the full error message.",
            tags=[],
            helpful_count=0,
            harmful_count=0,
        ),
        SimpleNamespace(
            id="ctx-2",
            section="test_assertion_rules",
            content="Start every new test file with the two SPDX lines.",
            tags=["curated"],
            helpful_count=0,
            harmful_count=0,
        ),
        SimpleNamespace(
            id="ctx-3",
            section="test_assertion_rules",
            content="Use tmp_path for files.",
            tags=[],
            helpful_count=0,
            harmful_count=0,
        ),
        SimpleNamespace(
            id="ctx-4",
            section="test_assertion_rules",
            content="Never import helpers from another test module.",
            tags=["curated"],
            helpful_count=0,
            harmful_count=0,
        ),
    ]
    strategy_rules = [
        SimpleNamespace(
            id="ctx-5",
            section="strategies_and_hard_rules",
            content="Keep the diff small.",
            tags=["curated"],
            helpful_count=0,
            harmful_count=0,
        )
    ]
    playbook = SimpleNamespace(
        sections={
            "test_assertion_rules": assertion_rules,
            "strategies_and_hard_rules": strategy_rules,
        }
    )
    manager = SimpleNamespace(
        get_playbook=lambda playbook_id: playbook if playbook_id == "acezero" else None,
        get_bullets=lambda section, playbook_id=None: [
            bullet.content
            for bullet in playbook.sections.get(section, [])
        ],
    )
    client = MagicMock()
    client.generate.return_value = {
        "content": "```python\ndef test_x():\n    assert True\n```",
        "tokens_used": 1,
        "latency_ms": 1,
        "model": "m",
    }
    worker = WorkerAgent(client, playbook_manager=manager, playbook_id="acezero")
    spec = PodSpec(
        feature_requirement="Process an order",
        test_file=tmp_path / "test_order.py",
        implementation_file=tmp_path / "order.py",
        cycle_number=1,
    )

    worker.generate_test(spec)
    prompt = client.generate.call_args[0][0]

    assert (
        "Reviewed test rules (a person approved each one; follow every one):\n"
        "- [ctx-2] Start every new test file with the two SPDX lines.\n"
        "- [ctx-4] Never import helpers from another test module.\n\n"
        "Assertion contract rules:"
    ) in prompt


def test_red_prompt_excludes_curated_rule_from_another_section(tmp_path):
    assertion_rule = SimpleNamespace(
        id="ctx-1",
        section="test_assertion_rules",
        content="Check the full error message.",
        tags=[],
        helpful_count=0,
        harmful_count=0,
    )
    strategy_rule = SimpleNamespace(
        id="ctx-5",
        section="strategies_and_hard_rules",
        content="Keep the diff small.",
        tags=["curated"],
        helpful_count=0,
        harmful_count=0,
    )
    playbook = SimpleNamespace(
        sections={
            "test_assertion_rules": [assertion_rule],
            "strategies_and_hard_rules": [strategy_rule],
        }
    )
    manager = SimpleNamespace(
        get_playbook=lambda playbook_id: playbook if playbook_id == "acezero" else None,
        get_bullets=lambda section, playbook_id=None: [
            bullet.content for bullet in playbook.sections.get(section, [])
        ],
    )
    client = MagicMock()
    client.generate.return_value = {
        "content": "```python\ndef test_x():\n    assert True\n```",
        "tokens_used": 1,
        "latency_ms": 1,
        "model": "m",
    }
    worker = WorkerAgent(client, playbook_manager=manager, playbook_id="acezero")
    spec = PodSpec(
        feature_requirement="Process an order",
        test_file=tmp_path / "test_order.py",
        implementation_file=tmp_path / "order.py",
        cycle_number=1,
    )

    worker.generate_test(spec)
    prompt = client.generate.call_args[0][0]

    assert "Keep the diff small." not in prompt


def test_red_prompt_preserves_multiline_curated_rule_content(tmp_path):
    assertion_rules = [
        SimpleNamespace(
            id="ctx-1",
            section="test_assertion_rules",
            content="Check the full error message.",
            tags=[],
            helpful_count=0,
            harmful_count=0,
        ),
        SimpleNamespace(
            id="ctx-2",
            section="test_assertion_rules",
            content="Start every new test file with:\n# SPDX-License-Identifier: Apache-2.0",
            tags=["curated"],
            helpful_count=0,
            harmful_count=0,
        ),
        SimpleNamespace(
            id="ctx-3",
            section="test_assertion_rules",
            content="Use tmp_path for files.",
            tags=[],
            helpful_count=0,
            harmful_count=0,
        ),
        SimpleNamespace(
            id="ctx-4",
            section="test_assertion_rules",
            content="Never import helpers from another test module.",
            tags=["curated"],
            helpful_count=0,
            harmful_count=0,
        ),
    ]
    strategy_rules = [
        SimpleNamespace(
            id="ctx-5",
            section="strategies_and_hard_rules",
            content="Keep the diff small.",
            tags=["curated"],
            helpful_count=0,
            harmful_count=0,
        )
    ]
    playbook = SimpleNamespace(
        sections={
            "test_assertion_rules": assertion_rules,
            "strategies_and_hard_rules": strategy_rules,
        }
    )
    manager = SimpleNamespace(
        get_playbook=lambda playbook_id: playbook if playbook_id == "acezero" else None,
        get_bullets=lambda section, playbook_id=None: [
            bullet.content for bullet in playbook.sections.get(section, [])
        ],
    )
    client = MagicMock()
    client.generate.return_value = {
        "content": "```python\ndef test_x():\n    assert True\n```",
        "tokens_used": 1,
        "latency_ms": 1,
        "model": "m",
    }
    worker = WorkerAgent(client, playbook_manager=manager, playbook_id="acezero")
    spec = PodSpec(
        feature_requirement="Process an order",
        test_file=tmp_path / "test_order.py",
        implementation_file=tmp_path / "order.py",
        cycle_number=1,
    )

    worker.generate_test(spec)
    prompt = client.generate.call_args[0][0]

    assert (
        "- [ctx-2] Start every new test file with:\n"
        "# SPDX-License-Identifier: Apache-2.0\n"
        "- [ctx-4] Never import helpers from another test module."
    ) in prompt


def test_red_prompt_deduplicates_reviewed_rules_from_assertion_contract(tmp_path):
    assertion_rules = [
        SimpleNamespace(
            id="ctx-1",
            section="test_assertion_rules",
            content="Check the full error message.",
            tags=[],
            helpful_count=0,
            harmful_count=0,
        ),
        SimpleNamespace(
            id="ctx-2",
            section="test_assertion_rules",
            content="Start every new test file with the two SPDX lines.",
            tags=["curated"],
            helpful_count=0,
            harmful_count=0,
        ),
        SimpleNamespace(
            id="ctx-3",
            section="test_assertion_rules",
            content="Use tmp_path for files.",
            tags=[],
            helpful_count=0,
            harmful_count=0,
        ),
        SimpleNamespace(
            id="ctx-4",
            section="test_assertion_rules",
            content="Never import helpers from another test module.",
            tags=["curated"],
            helpful_count=0,
            harmful_count=0,
        ),
    ]
    playbook = SimpleNamespace(sections={"test_assertion_rules": assertion_rules})
    manager = SimpleNamespace(
        get_playbook=lambda playbook_id: playbook if playbook_id == "acezero" else None,
        get_bullets=lambda section, playbook_id=None: [
            bullet.content for bullet in playbook.sections.get(section, [])
        ],
    )
    client = MagicMock()
    client.generate.return_value = {
        "content": "```python\ndef test_x():\n    assert True\n```",
        "tokens_used": 1,
        "latency_ms": 1,
        "model": "m",
    }
    worker = WorkerAgent(client, playbook_manager=manager, playbook_id="acezero")
    spec = PodSpec(
        feature_requirement="Process an order",
        test_file=tmp_path / "test_order.py",
        implementation_file=tmp_path / "order.py",
        cycle_number=1,
    )

    worker.generate_test(spec)
    prompt = client.generate.call_args[0][0]

    assert prompt.count("Start every new test file with the two SPDX lines.") == 1
    assert prompt.count("Never import helpers from another test module.") == 1
    assert "Reviewed test rules (a person approved each one; follow every one):" in prompt
    reviewed_rules, assertion_rules_prompt = prompt.split("Assertion contract rules:", 1)
    assert (
        "- [ctx-2] Start every new test file with the two SPDX lines.\n"
        "- [ctx-4] Never import helpers from another test module."
    ) in reviewed_rules
    assert "Start every new test file with the two SPDX lines." not in assertion_rules_prompt
    assert "Never import helpers from another test module." not in assertion_rules_prompt
    assert (
        "- Never assert a specific path or ordering when the algorithm may produce any valid path of equal quality\n"
        "- Check the full error message.\n"
        "- Use tmp_path for files."
    ) in assertion_rules_prompt


def test_red_over_budget_curated_rule_stays_in_contract_and_logs_overflow(tmp_path, caplog):
    assertion_rules = [
        SimpleNamespace(
            id="ctx-1",
            section="test_assertion_rules",
            content="Check the full error message.",
            tags=[],
            helpful_count=0,
            harmful_count=0,
        ),
        SimpleNamespace(
            id="ctx-2",
            section="test_assertion_rules",
            content="x" * 3990,
            tags=["curated"],
            helpful_count=0,
            harmful_count=0,
        ),
        SimpleNamespace(
            id="ctx-3",
            section="test_assertion_rules",
            content="Use tmp_path for files.",
            tags=[],
            helpful_count=0,
            harmful_count=0,
        ),
        SimpleNamespace(
            id="ctx-4",
            section="test_assertion_rules",
            content="Never import helpers from another test module.",
            tags=["curated"],
            helpful_count=0,
            harmful_count=0,
        ),
    ]
    playbook = SimpleNamespace(sections={"test_assertion_rules": assertion_rules})
    manager = SimpleNamespace(
        get_playbook=lambda playbook_id: playbook if playbook_id == "acezero" else None,
        get_bullets=lambda section, playbook_id=None: [
            bullet.content for bullet in playbook.sections.get(section, [])
        ],
    )
    client = MagicMock()
    client.generate.return_value = {
        "content": "```python\ndef test_x():\n    assert True\n```",
        "tokens_used": 1,
        "latency_ms": 1,
        "model": "m",
    }
    worker = WorkerAgent(client, playbook_manager=manager, playbook_id="acezero")
    spec = PodSpec(
        feature_requirement="Process an order",
        test_file=tmp_path / "test_order.py",
        implementation_file=tmp_path / "order.py",
        cycle_number=1,
    )

    caplog.set_level(logging.WARNING)
    worker.generate_test(spec)
    prompt = client.generate.call_args[0][0]

    assert "- Use tmp_path for files.\n- Never import helpers from another test module." in prompt
    assert prompt.count("Never import helpers from another test module.") == 1
    assert [
        record.message
        for record in caplog.records
        if record.message
        == "Curated test rules in playbook acezero exceed their character budget; not served first: ctx-4"
    ] == [
        "Curated test rules in playbook acezero exceed their character budget; not served first: ctx-4"
    ]


def test_red_without_playbook_uses_default_assertion_contract_rules(tmp_path):
    client = MagicMock()
    client.generate.return_value = {
        "content": "```python\ndef test_x():\n    assert True\n```",
        "tokens_used": 1,
        "latency_ms": 1,
        "model": "m",
    }
    worker = WorkerAgent(client)
    spec = PodSpec(
        feature_requirement="Process an order",
        test_file=tmp_path / "test_order.py",
        implementation_file=tmp_path / "order.py",
        cycle_number=1,
    )

    worker.generate_test(spec)
    prompt = client.generate.call_args[0][0]

    assert "Reviewed test rules" not in prompt
    assert "\nAssertion contract rules:\n- Assert PROPERTIES not exact value" in prompt


def test_red_with_get_bullets_only_keeps_the_unreviewed_rules_in_order(tmp_path):
    rules = [
        "Check the full error message.",
        "Start every new test file with the two SPDX lines.",
        "Use tmp_path for files.",
        "Never import helpers from another test module.",
    ]
    manager = SimpleNamespace(
        get_bullets=lambda section, playbook_id=None: (
            rules if section == "test_assertion_rules" else []
        ),
    )
    client = MagicMock()
    client.generate.return_value = {
        "content": "```python\ndef test_x():\n    assert True\n```",
        "tokens_used": 1,
        "latency_ms": 1,
        "model": "m",
    }
    worker = WorkerAgent(client, playbook_manager=manager, playbook_id="acezero")
    spec = PodSpec(
        feature_requirement="Process an order",
        test_file=tmp_path / "test_order.py",
        implementation_file=tmp_path / "order.py",
        cycle_number=1,
    )

    worker.generate_test(spec)
    prompt = client.generate.call_args[0][0]

    assert "Reviewed test rules" not in prompt
    assert (
        "- Check the full error message.\n"
        "- Start every new test file with the two SPDX lines.\n"
        "- Use tmp_path for files.\n"
        "- Never import helpers from another test module."
    ) in prompt


def test_red_with_playbook_but_no_curated_test_rules_omits_reviewed_section(tmp_path):
    assertion_rules = [
        SimpleNamespace(
            id="ctx-1",
            section="test_assertion_rules",
            content="Check the full error message.",
            tags=[],
            helpful_count=0,
            harmful_count=0,
        ),
        SimpleNamespace(
            id="ctx-2",
            section="test_assertion_rules",
            content="Start every new test file with the two SPDX lines.",
            tags=[],
            helpful_count=0,
            harmful_count=0,
        ),
        SimpleNamespace(
            id="ctx-3",
            section="test_assertion_rules",
            content="Use tmp_path for files.",
            tags=[],
            helpful_count=0,
            harmful_count=0,
        ),
        SimpleNamespace(
            id="ctx-4",
            section="test_assertion_rules",
            content="Never import helpers from another test module.",
            tags=[],
            helpful_count=0,
            harmful_count=0,
        ),
    ]
    playbook = SimpleNamespace(sections={"test_assertion_rules": assertion_rules})
    manager = SimpleNamespace(
        get_playbook=lambda playbook_id: playbook if playbook_id == "acezero" else None,
        get_bullets=lambda section, playbook_id=None: [
            bullet.content for bullet in playbook.sections.get(section, [])
        ],
    )
    client = MagicMock()
    client.generate.return_value = {
        "content": "```python\ndef test_x():\n    assert True\n```",
        "tokens_used": 1,
        "latency_ms": 1,
        "model": "m",
    }
    worker = WorkerAgent(client, playbook_manager=manager, playbook_id="acezero")
    spec = PodSpec(
        feature_requirement="Process an order",
        test_file=tmp_path / "test_order.py",
        implementation_file=tmp_path / "order.py",
        cycle_number=1,
    )

    worker.generate_test(spec)
    prompt = client.generate.call_args[0][0]

    assert "Reviewed test rules" not in prompt
    assert (
        "- Check the full error message.\n"
        "- Start every new test file with the two SPDX lines.\n"
        "- Use tmp_path for files.\n"
        "- Never import helpers from another test module."
    ) in prompt


def test_red_prompt_context_reports_curated_ids_without_changing_green_state(tmp_path):
    assertion_rules = [
        SimpleNamespace(
            id="ctx-1",
            section="test_assertion_rules",
            content="Check the full error message.",
            tags=[],
            helpful_count=0,
            harmful_count=0,
        ),
        SimpleNamespace(
            id="ctx-2",
            section="test_assertion_rules",
            content="Start every new test file with the two SPDX lines.",
            tags=["curated"],
            helpful_count=0,
            harmful_count=0,
        ),
        SimpleNamespace(
            id="ctx-3",
            section="test_assertion_rules",
            content="Use tmp_path for files.",
            tags=[],
            helpful_count=0,
            harmful_count=0,
        ),
        SimpleNamespace(
            id="ctx-4",
            section="test_assertion_rules",
            content="Never import helpers from another test module.",
            tags=["curated"],
            helpful_count=0,
            harmful_count=0,
        ),
    ]
    playbook = SimpleNamespace(
        sections={
            "test_assertion_rules": assertion_rules,
            "strategies_and_hard_rules": [
                SimpleNamespace(
                    id="ctx-5",
                    section="strategies_and_hard_rules",
                    content="Keep the diff small.",
                    tags=["curated"],
                    helpful_count=0,
                    harmful_count=0,
                )
            ],
        }
    )
    manager = SimpleNamespace(
        get_playbook=lambda playbook_id: playbook if playbook_id == "acezero" else None,
        get_bullets=lambda section, playbook_id=None: [
            bullet.content for bullet in playbook.sections.get(section, [])
        ],
    )
    events = []
    client = MagicMock()
    client.generate.return_value = {
        "content": "```python\ndef test_x():\n    assert True\n```",
        "tokens_used": 1,
        "latency_ms": 1,
        "model": "m",
    }
    worker = WorkerAgent(client, playbook_manager=manager, playbook_id="acezero")
    worker.event_sink = lambda kind, data: events.append((kind, data))
    worker.last_curated_ids = ["ctx-5"]
    worker.last_retrieved_bullet_ids = ["g1"]
    worker.last_bullet_ids = ["g1"]
    spec = PodSpec(
        feature_requirement="Process an order",
        test_file=tmp_path / "test_order.py",
        implementation_file=tmp_path / "order.py",
        cycle_number=1,
    )

    worker.generate_test(spec)

    prompt_context_events = [
        data for kind, data in events if kind == "prompt_context"
    ]
    assert len(prompt_context_events) == 1
    assert prompt_context_events[0]["curated_ids"] == ["ctx-2", "ctx-4"]
    assert prompt_context_events[0]["bullet_ids"] == []
    assert worker.last_curated_ids == ["ctx-5"]
    assert worker.last_retrieved_bullet_ids == ["g1"]
    assert worker.last_bullet_ids == ["g1"]


def test_red_without_curated_rules_reports_empty_prompt_context_after_green_state(tmp_path):
    assertion_rules = [
        SimpleNamespace(
            id="ctx-1",
            section="test_assertion_rules",
            content="Check the full error message.",
            tags=[],
            helpful_count=0,
            harmful_count=0,
        ),
        SimpleNamespace(
            id="ctx-2",
            section="test_assertion_rules",
            content="Start every new test file with the two SPDX lines.",
            tags=[],
            helpful_count=0,
            harmful_count=0,
        ),
        SimpleNamespace(
            id="ctx-3",
            section="test_assertion_rules",
            content="Use tmp_path for files.",
            tags=[],
            helpful_count=0,
            harmful_count=0,
        ),
        SimpleNamespace(
            id="ctx-4",
            section="test_assertion_rules",
            content="Never import helpers from another test module.",
            tags=[],
            helpful_count=0,
            harmful_count=0,
        ),
    ]
    playbook = SimpleNamespace(
        sections={
            "test_assertion_rules": assertion_rules,
            "strategies_and_hard_rules": [
                SimpleNamespace(
                    id="ctx-5",
                    section="strategies_and_hard_rules",
                    content="Keep the diff small.",
                    tags=["curated"],
                    helpful_count=0,
                    harmful_count=0,
                )
            ],
        }
    )
    manager = SimpleNamespace(
        get_playbook=lambda playbook_id: playbook if playbook_id == "acezero" else None,
        get_bullets=lambda section, playbook_id=None: [
            bullet.content for bullet in playbook.sections.get(section, [])
        ],
    )
    events = []
    client = MagicMock()
    client.generate.return_value = {
        "content": "```python\ndef test_x():\n    assert True\n```",
        "tokens_used": 1,
        "latency_ms": 1,
        "model": "m",
    }
    worker = WorkerAgent(client, playbook_manager=manager, playbook_id="acezero")
    worker.event_sink = lambda kind, data: events.append((kind, data))
    worker.last_curated_ids = ["ctx-5"]
    worker.last_retrieved_bullet_ids = ["g1"]
    worker.last_bullet_ids = ["g1"]
    spec = PodSpec(
        feature_requirement="Process an order",
        test_file=tmp_path / "test_order.py",
        implementation_file=tmp_path / "order.py",
        cycle_number=1,
    )

    worker.generate_test(spec)

    prompt_context_events = [
        data for kind, data in events if kind == "prompt_context"
    ]
    assert len(prompt_context_events) == 1
    assert prompt_context_events[0]["curated_ids"] == []
    assert prompt_context_events[0]["bullet_ids"] == []
    assert worker.last_curated_ids == ["ctx-5"]
    assert worker.last_retrieved_bullet_ids == ["g1"]
    assert worker.last_bullet_ids == ["g1"]
