# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import ast
import dataclasses
import inspect
import logging
from pathlib import Path

import pytest

import acezero.plugins as plugins
from acezero.plugins import (
    CURATOR_MODES_GROUP,
    MCP_TOOLS_GROUP,
    MODEL_ROUTER_GROUP,
    McpToolset,
    ModelRouter,
    ModelRoutingDecision,
    curator_modes,
    load_plugins,
    mcp_toolsets,
    model_router,
    valid_curator_modes,
)
from tests.conftest import FakeEntryPoint, fake_entry_points


def test_load_plugins_skips_faulty_and_duplicate_entry_points_with_warnings(caplog):
    eps = fake_entry_points(
        FakeEntryPoint("twin", value="a"),
        FakeEntryPoint("faulty", error=ImportError("no module named fancy")),
        FakeEntryPoint("twin", value="b"),
    )

    with caplog.at_level(logging.WARNING, logger="acezero.plugins"):
        loaded = load_plugins("acezero.example", eps)

    assert loaded == {"twin": "a"}
    assert any(
        record.levelno == logging.WARNING
        and "acezero.example" in record.getMessage()
        and "faulty" in record.getMessage()
        and "no module named fancy" in record.getMessage()
        for record in caplog.records
    )
    assert any(
        record.levelno == logging.WARNING
        and "acezero.example" in record.getMessage()
        and "twin" in record.getMessage()
        for record in caplog.records
    )


def test_single_candidate_summary_takes_precedence_over_fallback():
    decision = ModelRoutingDecision(
        selected_model="p/a",
        candidates=["p/a"],
        confidence=0.0,
        verdict="ASK_FIRST",
        is_fallback=True,
    )

    assert decision.summary_line() == "Model: p/a (no routing — single candidate)"


def test_model_router_rejects_multiple_factories_without_calling_them():
    router = object()

    assert model_router(fake_entry_points()) is None
    assert model_router(
        fake_entry_points(FakeEntryPoint("broker", value=lambda: router))
    ) is router

    calls = []
    eps = fake_entry_points(
        FakeEntryPoint("b", value=lambda: calls.append("b")),
        FakeEntryPoint("a", value=lambda: calls.append("a")),
    )

    with pytest.raises(
        ValueError, match="^more than one model router installed: a, b$"
    ):
        model_router(eps)

    assert calls == []
    assert eps.groups == ["acezero.model_router"]


def test_curator_mode_standard_plugin_is_skipped_without_calling_factories(caplog):
    calls = []
    def dream(config, curator, playbook_manager, audit_client):
        return calls.append("dream")
    eps = fake_entry_points(
        FakeEntryPoint("standard", value=lambda *a: calls.append("standard")),
        FakeEntryPoint("dream", value=dream),
    )

    with caplog.at_level(logging.WARNING, logger="acezero.plugins"):
        assert curator_modes(eps) == {"dream": dream}
        assert calls == []
        assert any(
            "standard" in record.getMessage()
            and record.levelno == logging.WARNING
            for record in caplog.records
        )

    assert valid_curator_modes(eps) == ("standard", "dream")
    assert valid_curator_modes(fake_entry_points()) == ("standard",)
    assert eps.groups[0] == "acezero.curator_modes"


def test_mcp_toolsets_skip_factory_errors_and_return_successes_in_name_order(caplog):
    eps = fake_entry_points(
        FakeEntryPoint("zz", value=lambda: "Z"),
        FakeEntryPoint(
            "bad",
            value=lambda: (_ for _ in ()).throw(ZeroDivisionError("division by zero")),
        ),
        FakeEntryPoint("aa", value=lambda: "A"),
    )

    with caplog.at_level(logging.WARNING, logger="acezero.plugins"):
        assert mcp_toolsets(eps) == ["A", "Z"]

    assert any(
        "acezero.mcp_tools" in record.getMessage()
        and "bad" in record.getMessage()
        and "division by zero" in record.getMessage()
        for record in caplog.records
    )
    assert mcp_toolsets(fake_entry_points()) == []


def test_model_routing_decision_payload_rounds_scores_and_preserves_field_order():
    decision = ModelRoutingDecision(
        selected_model="p/b",
        candidates=["p/a", "p/b"],
        confidence=0.123456,
        verdict="APPLY",
        is_fallback=False,
        task_type="python",
        scored_candidates=[("p/a", 0.33333), ("p/b", 0.987654)],
        reason="best history",
    )

    assert decision.to_payload() == {
        "selected_model": "p/b",
        "candidates": ["p/a", "p/b"],
        "confidence": 0.1235,
        "verdict": "APPLY",
        "is_fallback": False,
        "task_type": "python",
        "scored_candidates": [["p/a", 0.3333], ["p/b", 0.9877]],
        "reason": "best history",
    }
    assert list(decision.to_payload()) == [
        "selected_model",
        "candidates",
        "confidence",
        "verdict",
        "is_fallback",
        "task_type",
        "scored_candidates",
        "reason",
    ]
    assert ModelRoutingDecision(
        selected_model="p/a",
        candidates=["p/a"],
        confidence=1.0,
        verdict="APPLY",
        is_fallback=False,
    ).to_payload()["scored_candidates"] == []
    assert dataclasses.is_dataclass(ModelRoutingDecision)
    assert ModelRoutingDecision(
        selected_model="p/a",
        candidates=["p/a"],
        confidence=1.0,
        verdict="APPLY",
        is_fallback=False,
    ) == ModelRoutingDecision(
        selected_model="p/a",
        candidates=["p/a"],
        confidence=1.0,
        verdict="APPLY",
        is_fallback=False,
        scored_candidates=[],
        reason="",
    )


def test_load_plugins_sorts_names_and_exposes_standard_library_protocols():
    eps = fake_entry_points(
        FakeEntryPoint("zeta", value=1),
        FakeEntryPoint("alpha", value=2),
    )

    loaded = load_plugins("acezero.example", eps)

    assert loaded == {"alpha": 2, "zeta": 1}
    assert list(loaded) == ["alpha", "zeta"]
    assert eps.groups == ["acezero.example"]
    assert MODEL_ROUTER_GROUP == "acezero.model_router"
    assert CURATOR_MODES_GROUP == "acezero.curator_modes"
    assert MCP_TOOLS_GROUP == "acezero.mcp_tools"
    allowed = {"__future__", "collections", "dataclasses", "importlib", "logging", "typing"}
    tree = ast.parse(Path(plugins.__file__).read_text())
    assert not [
        node
        for node in ast.walk(tree)
        if (
            isinstance(node, ast.Import)
            and any(alias.name.split(".")[0] not in allowed for alias in node.names)
        )
        or (
            isinstance(node, ast.ImportFrom)
            and (
                node.level
                or (node.module or "").split(".")[0] not in allowed
            )
        )
    ]
    assert [
        name
        for name in ("FakeEntryPoint", "fake_entry_points", "pytest", "ast", "Path", "plugins")
        if hasattr(plugins, name)
    ] == []
    assert getattr(ModelRouter, "_is_protocol", False) is True
    assert getattr(McpToolset, "_is_protocol", False) is True


def test_plugin_protocols_expose_capabilities_without_call_methods():
    assert "route" in ModelRouter.__dict__
    assert "__call__" not in ModelRouter.__dict__
    assert "tool_definitions" in McpToolset.__dict__
    assert "handlers" in McpToolset.__dict__
    assert "__call__" not in McpToolset.__dict__


def test_default_metadata_entry_points_load_each_optional_plugin_group(monkeypatch):
    monkeypatch.setattr(
        plugins.metadata,
        "entry_points",
        lambda group: [FakeEntryPoint("only", value=group)],
    )

    assert load_plugins("acezero.example") == {"only": "acezero.example"}
    assert load_plugins("acezero.other") == {"only": "acezero.other"}

    monkeypatch.setattr(
        plugins.metadata,
        "entry_points",
        lambda group: [FakeEntryPoint("only", value=lambda: group)],
    )

    assert model_router() == "acezero.model_router"
    assert mcp_toolsets() == ["acezero.mcp_tools"]
    assert list(curator_modes()) == ["only"]
    assert valid_curator_modes() == ("standard", "only")


def test_plugin_protocol_method_signatures_are_plain_functions():
    assert inspect.isfunction(ModelRouter.__dict__["route"])
    assert list(inspect.signature(ModelRouter.__dict__["route"]).parameters) == [
        "self",
        "candidates",
        "task_type",
        "audit_database_url",
    ]
    assert inspect.isfunction(McpToolset.__dict__["tool_definitions"])
    assert list(inspect.signature(McpToolset.__dict__["tool_definitions"]).parameters) == [
        "self",
    ]
    assert inspect.isfunction(McpToolset.__dict__["handlers"])
    assert list(inspect.signature(McpToolset.__dict__["handlers"]).parameters) == [
        "self",
        "server",
    ]
    assert "__call__" not in ModelRouter.__dict__
    assert "__call__" not in McpToolset.__dict__


def test_summary_line_uses_router_wording_for_all_routing_outcomes():
    single = ModelRoutingDecision(
        selected_model="p/a",
        candidates=["p/a"],
        confidence=1.0,
        verdict="APPLY",
        is_fallback=False,
    )
    fallback = ModelRoutingDecision(
        selected_model="p/a",
        candidates=["p/a", "p/b", "p/c"],
        confidence=0.0,
        verdict="ASK_FIRST",
        is_fallback=True,
    )
    routed = ModelRoutingDecision(
        selected_model="p/b",
        candidates=["p/a", "p/b", "p/c"],
        confidence=0.8,
        verdict="APPLY",
        is_fallback=False,
        scored_candidates=[("p/a", 0.5), ("p/b", 0.8), ("p/c", 0.25)],
    )
    alone = ModelRoutingDecision(
        selected_model="p/b",
        candidates=["p/a", "p/b"],
        confidence=0.8,
        verdict="SKIP",
        is_fallback=False,
        scored_candidates=[("p/b", 0.8)],
    )

    assert single.summary_line() == "Model: p/a (no routing — single candidate)"
    assert fallback.summary_line() == (
        "Model: p/a (router fallback — no audit history for 3 candidates)"
    )
    assert routed.summary_line() == (
        "Model: p/b (router APPLY, confidence 0.80; others: p/a=0.50, p/c=0.25)"
    )
    assert alone.summary_line() == "Model: p/b (router SKIP, confidence 0.80)"
    assert "broker" not in inspect.getsource(ModelRoutingDecision)


def test_curator_mode_protocol_has_exact_call_and_validate_signatures():
    curator_mode = plugins.CuratorMode

    assert getattr(curator_mode, "_is_protocol", False) is True
    assert inspect.isfunction(curator_mode.__dict__["__call__"])
    assert list(inspect.signature(curator_mode.__dict__["__call__"]).parameters) == [
        "self",
        "config",
        "curator",
        "playbook_manager",
        "audit_client",
    ]
    assert inspect.isfunction(curator_mode.__dict__["validate"])
    assert list(inspect.signature(curator_mode.__dict__["validate"]).parameters) == [
        "self",
        "config",
    ]
