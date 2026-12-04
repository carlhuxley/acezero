# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import inspect
import logging
from types import SimpleNamespace

import pytest

import acezero.mcp.tools as mcp_tools
import acezero.plugins as plugins
from acezero.mcp.tools import ACETools
from tests.conftest import FakeEntryPoint, fake_entry_points


def test_registered_toolset_extra_is_listed_after_core_and_uses_plugin_group(monkeypatch):
    toolset = SimpleNamespace(
        tool_definitions=lambda: [
            {
                "name": "extra",
                "description": "x",
                "inputSchema": {"type": "object", "properties": {}},
            }
        ],
        handlers=lambda server: {"extra": lambda args: ("extra", server, args)},
    )
    eps = fake_entry_points(FakeEntryPoint("one", lambda: toolset))
    monkeypatch.setattr(plugins.metadata, "entry_points", eps)
    t = ACETools(playbook_id="pb1")
    t._audit = None

    assert eps.groups == []
    names = [tool["name"] for tool in t.get_tool_definitions()]
    assert names[-1] == "extra"
    assert names[:-1] == [n for n in names if n != "extra"]
    assert "build_feature" in names
    assert "build_feature_ensemble" not in names
    assert "acezero.mcp_tools" in eps.groups


def test_registered_toolset_extra_handler_receives_server_and_arguments(monkeypatch):
    toolset = SimpleNamespace(
        tool_definitions=lambda: [
            {
                "name": "extra",
                "description": "x",
                "inputSchema": {"type": "object", "properties": {}},
            }
        ],
        handlers=lambda server: {"extra": lambda args: ("extra", server, args)},
    )
    monkeypatch.setattr(
        plugins.metadata,
        "entry_points",
        fake_entry_points(FakeEntryPoint("one", lambda: toolset)),
    )
    t = ACETools(playbook_id="pb1")
    t._audit = None

    assert t.call_tool("extra", {"a": 1}) == ("extra", t, {"a": 1})


def test_registered_toolset_factory_is_cached_across_listing_and_handling(monkeypatch):
    made = []
    toolset = SimpleNamespace(
        tool_definitions=lambda: [
            {
                "name": "extra",
                "description": "x",
                "inputSchema": {"type": "object", "properties": {}},
            }
        ],
        handlers=lambda server: {"extra": lambda args: "ok"},
    )
    monkeypatch.setattr(
        plugins.metadata,
        "entry_points",
        fake_entry_points(FakeEntryPoint("one", lambda: made.append(1) or toolset)),
    )
    t = ACETools(playbook_id="pb1")
    t._audit = None

    t.get_tool_definitions()
    t.get_tool_definitions()
    t.call_tool("extra", {})

    assert made == [1]


def test_unregistered_toolset_does_not_expose_ensemble_tool(monkeypatch):
    monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points())
    t = ACETools(playbook_id="pb1")
    t._audit = None

    assert "build_feature_ensemble" not in [
        tool["name"] for tool in t.get_tool_definitions()
    ]
    with pytest.raises(ValueError) as raised:
        t.call_tool("build_feature_ensemble", {})
    assert str(raised.value) == "Unknown tool: build_feature_ensemble"


def test_core_module_source_excludes_optional_ensemble_tool_references():
    source = inspect.getsource(mcp_tools)

    assert "_ENSEMBLE_PACKAGE" not in source
    assert "_installed" not in source
    assert "importlib" not in source
    assert "_handle_build_feature_ensemble" not in source
    assert "build_feature_ensemble" not in source
    assert not hasattr(ACETools, "_handle_build_feature_ensemble")


def test_toolset_conflicts_keep_core_query_and_first_extra_with_warnings(monkeypatch, caplog):
    first = SimpleNamespace(
        tool_definitions=lambda: [
            {
                "name": "query",
                "description": "x",
                "inputSchema": {"type": "object", "properties": {}},
            },
            {
                "name": "extra",
                "description": "first",
                "inputSchema": {"type": "object", "properties": {}},
            },
        ],
        handlers=lambda server: {
            "query": lambda args: "plugin query",
            "extra": lambda args: "first",
        },
    )
    second = SimpleNamespace(
        tool_definitions=lambda: [
            {
                "name": "extra",
                "description": "second",
                "inputSchema": {"type": "object", "properties": {}},
            }
        ],
        handlers=lambda server: {"extra": lambda args: "second"},
    )
    monkeypatch.setattr(
        plugins.metadata,
        "entry_points",
        fake_entry_points(
            FakeEntryPoint("a", lambda: first),
            FakeEntryPoint("b", lambda: second),
        ),
    )
    t = ACETools(playbook_id="pb1")
    t._audit = None

    with caplog.at_level(logging.WARNING):
        tools = t.get_tool_definitions()

    assert [tool["name"] for tool in tools].count("query") == 1
    assert [
        tool["description"] for tool in tools if tool["name"] == "extra"
    ] == ["first"]
    assert any("query" in record.getMessage() for record in caplog.records)
    assert any("extra" in record.getMessage() for record in caplog.records)
    assert t.call_tool("extra", {}) == "first"

    monkeypatch.setattr(t, "_handle_query", lambda args: "core query")
    assert t.call_tool("query", {}) == "core query"


def test_tdd_disabled_toolset_cannot_override_core_build_feature(monkeypatch, caplog):
    toolset = SimpleNamespace(
        tool_definitions=lambda: [
            {
                "name": "build_feature",
                "description": "plugin",
                "inputSchema": {"type": "object", "properties": {}},
            },
            {
                "name": "extra",
                "description": "x",
                "inputSchema": {"type": "object", "properties": {}},
            },
        ],
        handlers=lambda server: {
            "build_feature": lambda args: "plugin build",
            "extra": lambda args: "ok",
        },
    )
    monkeypatch.setattr(
        plugins.metadata,
        "entry_points",
        fake_entry_points(FakeEntryPoint("one", lambda: toolset)),
    )
    t = ACETools(playbook_id="pb1", enable_tdd=False)
    t._audit = None

    with caplog.at_level(logging.WARNING):
        names = [tool["name"] for tool in t.get_tool_definitions()]

    assert names[-1] == "extra"
    assert "build_feature" not in names
    assert "build_feature" in caplog.text
    assert t.call_tool("extra", {}) == "ok"
    assert t.call_tool("build_feature", {}) != "plugin build"


def test_core_handler_map_reserves_new_toolset_names(monkeypatch):
    toolset = SimpleNamespace(
        tool_definitions=lambda: [
            {
                "name": "newcore",
                "description": "plugin",
                "inputSchema": {"type": "object", "properties": {}},
            },
            {
                "name": "extra",
                "description": "x",
                "inputSchema": {"type": "object", "properties": {}},
            },
        ],
        handlers=lambda server: {
            "newcore": lambda args: "plugin newcore",
            "extra": lambda args: "extra",
        },
    )
    monkeypatch.setattr(
        plugins.metadata,
        "entry_points",
        fake_entry_points(FakeEntryPoint("one", lambda: toolset)),
    )
    monkeypatch.setattr(
        ACETools,
        "_core_handlers",
        lambda self: {
            "query": lambda args: "core query",
            "newcore": lambda args: "core newcore",
        },
        raising=False,
    )
    t = ACETools(playbook_id="pb1")
    t._audit = None

    names = [tool["name"] for tool in t.get_tool_definitions()]

    assert "newcore" not in names
    assert names[-1] == "extra"
    assert t.call_tool("newcore", {}) == "core newcore"
    assert t.call_tool("query", {}) == "core query"
    if hasattr(ACETools, "_append_mcp_toolset_definitions"):
        assert '"list_providers"' not in inspect.getsource(
            ACETools._append_mcp_toolset_definitions
        )
