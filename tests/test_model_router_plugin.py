# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import acezero.plugins as plugins
from acezero.audit.local_client import LocalAuditClient, default_local_audit_url
from acezero.audit.schemas import AuditEventType
from acezero.cli.factory import build_agent
from acezero.plugins import ModelRoutingDecision
from tests.conftest import FakeEntryPoint, fake_entry_points


def test_build_agent_does_not_ask_router_without_candidate_models(routing_config, monkeypatch):
    asked = []
    monkeypatch.setattr(plugins, "model_router", lambda: asked.append(1))

    handle = build_agent(routing_config)

    assert handle.routing is None
    assert asked == []


def test_unregistered_router_uses_one_candidate_and_refuses_two(
    routing_config, monkeypatch
):
    monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points())
    routing_config.candidate_models = ["openrouter/qwen/q1"]

    handle = build_agent(routing_config)

    assert handle.routing is None
    assert handle.runner._runner_kwargs["model_id"] == "openrouter/qwen/q1"

    routing_config.candidate_models = ["openrouter/qwen/q1", "ollama/q2"]
    with pytest.raises(
        ValueError,
        match="^candidate_models lists 2 models; list one, name one with --model, or use model_ladder$",
    ):
        build_agent(routing_config)


def test_registered_router_selects_candidate_and_audits_decision(
    routing_config, monkeypatch
):
    decision = ModelRoutingDecision(
        selected_model="ollama/q2",
        candidates=["openrouter/qwen/q1", "ollama/q2"],
        confidence=0.5,
        verdict="APPLY",
        is_fallback=False,
        task_type="python",
    )
    router = MagicMock()
    router.route.return_value = decision
    monkeypatch.setattr(
        plugins.metadata,
        "entry_points",
        fake_entry_points(FakeEntryPoint("fake", value=lambda: router)),
    )
    routing_config.candidate_models = ["openrouter/qwen/q1", "ollama/q2"]

    with patch.object(LocalAuditClient, "emit_simple") as emit:
        handle = build_agent(routing_config)

    assert handle.routing is decision
    assert handle.runner._runner_kwargs["model_id"] == "ollama/q2"
    assert router.route.call_args.args == (["openrouter/qwen/q1", "ollama/q2"],)
    assert router.route.call_args.kwargs == {
        "task_type": "python",
        "audit_database_url": default_local_audit_url(),
    }
    assert [
        call.kwargs
        for call in emit.call_args_list
        if call.kwargs.get("event_type") == AuditEventType.ROUTING_DECISION
    ] == [
        {
            "event_type": AuditEventType.ROUTING_DECISION,
            "actor_id": "ollama/q2",
            "payload": decision.to_payload(),
            "playbook_id": "test-project",
        }
    ]


def test_explicit_model_ref_skips_registered_router(routing_config, monkeypatch):
    router = MagicMock()
    monkeypatch.setattr(
        plugins.metadata,
        "entry_points",
        fake_entry_points(FakeEntryPoint("fake", value=lambda: router)),
    )
    routing_config.candidate_models = ["ollama/a", "ollama/b"]

    handle = build_agent(
        routing_config, model_ref="anthropic/claude-sonnet-4-5"
    )

    assert handle.routing is None
    assert router.route.called is False
    assert handle.runner._runner_kwargs["model_id"] == "anthropic/claude-sonnet-4-5"


def test_factory_and_tools_do_not_name_optional_router_package(routing_tools):
    factory_source = Path(build_agent.__code__.co_filename).read_text()
    tools_source = Path(routing_tools.__class__.__init__.__code__.co_filename).read_text()
    router_package = "acezero." + "broker"

    assert router_package not in factory_source
    assert "TYPE_CHECKING" not in factory_source
    assert router_package not in tools_source
    assert "_ROUTER_PACKAGE" not in tools_source


def test_build_feature_model_properties_follow_router_registration_without_building(
    routing_tools, monkeypatch
):
    built = []
    monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points())

    properties = next(
        tool
        for tool in routing_tools.get_tool_definitions()
        if tool["name"] == "build_feature"
    )["inputSchema"]["properties"]
    assert "models" not in properties

    monkeypatch.setattr(
        plugins.metadata,
        "entry_points",
        fake_entry_points(FakeEntryPoint("fake", value=lambda: built.append(1))),
    )
    properties = next(
        tool
        for tool in routing_tools.get_tool_definitions()
        if tool["name"] == "build_feature"
    )["inputSchema"]["properties"]

    assert "models" in properties
    assert "model" in properties
    assert built == []


def test_mcp_router_audits_go_decision_and_skips_single_candidate(
    routing_tools, monkeypatch
):
    decision = ModelRoutingDecision(
        selected_model="b/m",
        candidates=["a/m", "b/m"],
        confidence=0.9,
        verdict="APPLY",
        is_fallback=False,
        task_type="go",
    )
    router = MagicMock()
    router.route.return_value = decision
    monkeypatch.setattr(
        plugins.metadata,
        "entry_points",
        fake_entry_points(FakeEntryPoint("fake", value=lambda: router)),
    )

    with patch.object(LocalAuditClient, "emit_simple") as emit:
        result = routing_tools._route_model(
            {"models": ["a/m", "b/m"]}, task_type="go", playbook_id="pb7"
        )
        single_candidate_result = routing_tools._route_model(
            {"models": ["a/m"]}, task_type="go", playbook_id="pb7"
        )

    assert result is decision
    assert single_candidate_result is None
    assert router.route.call_args.args == (["a/m", "b/m"],)
    assert router.route.call_args.kwargs == {
        "task_type": "go",
        "audit_database_url": routing_tools._audit.database_url,
    }
    assert router.route.call_count == 1
    assert [
        call.kwargs
        for call in emit.call_args_list
        if call.kwargs.get("event_type") == AuditEventType.ROUTING_DECISION
    ] == [
        {
            "event_type": AuditEventType.ROUTING_DECISION,
            "actor_id": "b/m",
            "payload": decision.to_payload(),
            "playbook_id": "pb7",
        }
    ]


def test_unregistered_mcp_router_rejects_multiple_models_and_skips_other_inputs(
    routing_tools, monkeypatch
):
    monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points())

    with pytest.raises(
        ValueError, match="^'models' lists 2 models; name one with 'model'$"
    ):
        routing_tools._route_model(
            {"models": ["a/m", "b/m"]}, task_type="python", playbook_id="pb1"
        )

    assert routing_tools._route_model(
        {"models": ["a/m"]}, task_type="python", playbook_id="pb1"
    ) is None
    assert routing_tools._route_model(
        {"models": "a/m"}, task_type="python", playbook_id="pb1"
    ) is None
