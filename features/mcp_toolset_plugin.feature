# Build with:
#   ace tdd --feature features/mcp_toolset_plugin.feature
#     --impl acezero/mcp/tools.py
#     --test tests/test_mcp_toolset_plugin.py
#     --model openrouter/openai/gpt-6-luna-pro
#
# The MCP server lists and handles extra tools from the acezero.mcp_tools
# plugin point (acezero/plugins.py, features/plugins.feature) instead of
# checking for an optional package. With no toolset registered, the
# server offers what it offers today without that package.
#
# Today (checked 2026-11-28), in acezero/mcp/tools.py:
# - _ENSEMBLE_PACKAGE names an optional package and _installed(module)
#   checks it with importlib.util.find_spec (the only use of importlib).
# - ACETools.get_tool_definitions() builds core's list; when
#   self.enable_tdd, it includes a build_feature_ensemble definition after
#   build_feature, and drops it again unless the package is installed.
# - ACETools.call_tool(name, arguments) maps names to handlers, including
#   build_feature_ensemble -> self._handle_build_feature_ensemble, deletes
#   that entry unless the package is installed, and raises
#   ValueError(f"Unknown tool: {name}") for a name it doesn't have.
# - plugins.mcp_toolsets() returns the registered toolsets (each with
#   tool_definitions() -> list of definitions and handlers(server) ->
#   {name: handler}), already constructed, in name order.
#
#   [R1] ACETools asks for toolsets through the module at call time
#        (`from acezero import plugins`, then `plugins.mcp_toolsets()`),
#        once per ACETools, the first time get_tool_definitions or
#        call_tool runs, and keeps them for later calls. Constructing
#        ACETools or importing acezero.mcp.tools asks nothing.
#   [R2] get_tool_definitions() returns core's own definitions as today
#        (build_feature's "models" handling included), without
#        build_feature_ensemble, followed by each toolset's definitions in
#        toolset order. A definition whose name is a core tool's, or one
#        an earlier toolset already listed, is left out, with a warning
#        containing that name. A core tool's name is any key of
#        ACETools._core_handlers(self), the {name: handler} map of core's
#        tools that call_tool uses (TDD tools included, whether or not
#        enable_tdd is set). That method is the only place core's handler
#        names are listed. Toolset tools are listed whether or not
#        enable_tdd is set; their handlers decide what to do.
#   [R3] call_tool(name, arguments): core's handlers as today
#        (self._core_handlers(), without build_feature_ensemble), plus, for each toolset in order,
#        handlers(self) for the names that toolset lists and R2 kept. The
#        handler's result is returned. A name neither has raises
#        ValueError(f"Unknown tool: {name}") as today.
#   [R4] acezero/mcp/tools.py has no _ENSEMBLE_PACKAGE, no _installed, no
#        _handle_build_feature_ensemble and no build_feature_ensemble
#        definition, and does not import importlib.
#   [R5] Unchanged: every other definition and handler (no handler gains
#        or loses an argument check); importing acezero.mcp.tools loads no
#        optional package.
#
# Superseded tests, deleted before the build (they test the find_spec
# check this replaces; the scenarios below cover the behaviour):
# - tests/test_mcp_optional_tools.py:
#   test_with_both_installed_everything_is_offered,
#   test_without_the_ensemble_runner_its_tool_is_neither_listed_nor_accepted,
#   test_installed_reports_a_missing_package_without_raising, and the
#   _without and _definition helpers.
#   test_loading_the_server_imports_no_optional_package stays.
# - tests/test_model_router_plugin.py: the two assertions of
#   test_factory_and_tools_do_not_name_optional_router_package that
#   _ENSEMBLE_PACKAGE and _installed are still there (its spec kept them
#   until this change).
#
# Not in scope: the toolsets themselves; build_feature's routing.
#
# Testing strategy: tests/test_mcp_toolset_plugin.py starts with
#   import inspect
#   import logging
#   from types import SimpleNamespace
#   import pytest
#   import acezero.mcp.tools as mcp_tools
#   import acezero.plugins as plugins
#   from acezero.mcp.tools import ACETools
#   from tests.conftest import FakeEntryPoint, fake_entry_points
# It never defines its own fixtures. A toolset is faked inline as
#   SimpleNamespace(tool_definitions=lambda: [{"name": "extra", "description": "x", "inputSchema": {"type": "object", "properties": {}}}],
#                   handlers=lambda server: {"extra": lambda args: ("extra", server, args)})
# and registered with monkeypatch.setattr(plugins.metadata,
# "entry_points", fake_entry_points(FakeEntryPoint("<name>", lambda: toolset))),
# eps.groups listing the groups asked for. ACETools(playbook_id="pb1")
# then t._audit = None. Warnings are read with caplog at WARNING. No
# network, no containers, no LLM calls.

Feature: The MCP server offers tools from plugins
  As the maintainer of ACE's MCP server
  I want extra tools listed and handled from the toolset plugin point
  So that the server offers them without importing their packages

  @rule-R1 @rule-R2
  Scenario: A registered toolset's tool is listed after core's
    Given toolset = SimpleNamespace(tool_definitions=lambda: [{"name": "extra", "description": "x", "inputSchema": {"type": "object", "properties": {}}}], handlers=lambda server: {"extra": lambda args: ("extra", server, args)})
    And eps = fake_entry_points(FakeEntryPoint("one", lambda: toolset))
    And monkeypatch.setattr(plugins.metadata, "entry_points", eps)
    And t = ACETools(playbook_id="pb1") and t._audit = None
    Then eps.groups == []
    When names = [tool["name"] for tool in t.get_tool_definitions()]
    Then names[-1] == "extra" and names[:-1] == [n for n in names if n != "extra"]
    And "build_feature" in names and "build_feature_ensemble" not in names
    And "acezero.mcp_tools" in eps.groups

  @rule-R3
  Scenario: A registered toolset's tool is handled with the server
    Given toolset = SimpleNamespace(tool_definitions=lambda: [{"name": "extra", "description": "x", "inputSchema": {"type": "object", "properties": {}}}], handlers=lambda server: {"extra": lambda args: ("extra", server, args)})
    And monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points(FakeEntryPoint("one", lambda: toolset)))
    And t = ACETools(playbook_id="pb1") and t._audit = None
    Then t.call_tool("extra", {"a": 1}) == ("extra", t, {"a": 1})

  @rule-R1
  Scenario: Toolsets are asked for once per server
    Given made = []
    And toolset = SimpleNamespace(tool_definitions=lambda: [{"name": "extra", "description": "x", "inputSchema": {"type": "object", "properties": {}}}], handlers=lambda server: {"extra": lambda args: "ok"})
    And monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points(FakeEntryPoint("one", lambda: made.append(1) or toolset)))
    And t = ACETools(playbook_id="pb1") and t._audit = None
    When t.get_tool_definitions(), t.get_tool_definitions() and t.call_tool("extra", {}) have run
    Then made == [1]

  @rule-R2 @rule-R3
  Scenario: A toolset can't take a core tool's name, and the first toolset wins a name
    Given first = SimpleNamespace(tool_definitions=lambda: [{"name": "query", "description": "x", "inputSchema": {"type": "object", "properties": {}}}, {"name": "extra", "description": "first", "inputSchema": {"type": "object", "properties": {}}}], handlers=lambda server: {"query": lambda args: "plugin query", "extra": lambda args: "first"})
    And second = SimpleNamespace(tool_definitions=lambda: [{"name": "extra", "description": "second", "inputSchema": {"type": "object", "properties": {}}}], handlers=lambda server: {"extra": lambda args: "second"})
    And monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points(FakeEntryPoint("a", lambda: first), FakeEntryPoint("b", lambda: second)))
    And t = ACETools(playbook_id="pb1") and t._audit = None
    When tools = t.get_tool_definitions(), with caplog at WARNING
    Then [tool["name"] for tool in tools].count("query") == 1 and [tool["description"] for tool in tools if tool["name"] == "extra"] == ["first"]
    And "query" in caplog.text and "extra" in caplog.text
    And t.call_tool("extra", {}) == "first"
    And with monkeypatch.setattr(t, "_handle_query", lambda args: "core query"), t.call_tool("query", {}) == "core query"

  @rule-R2 @rule-R3
  Scenario: With no toolset registered the extra tools are neither listed nor accepted
    Given monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points())
    And t = ACETools(playbook_id="pb1") and t._audit = None
    Then "build_feature_ensemble" not in [tool["name"] for tool in t.get_tool_definitions()]
    And t.call_tool("build_feature_ensemble", {}) raises ValueError, with str(raised.value) == "Unknown tool: build_feature_ensemble"

  @rule-R2 @rule-R3
  Scenario: Toolset tools are listed with TDD tools off, but TDD tool names stay core's
    Given toolset = SimpleNamespace(tool_definitions=lambda: [{"name": "build_feature", "description": "plugin", "inputSchema": {"type": "object", "properties": {}}}, {"name": "extra", "description": "x", "inputSchema": {"type": "object", "properties": {}}}], handlers=lambda server: {"build_feature": lambda args: "plugin build", "extra": lambda args: "ok"})
    And monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points(FakeEntryPoint("one", lambda: toolset)))
    And t = ACETools(playbook_id="pb1", enable_tdd=False) and t._audit = None
    When names = [tool["name"] for tool in t.get_tool_definitions()], with caplog at WARNING
    Then names[-1] == "extra" and "build_feature" not in names
    And "build_feature" in caplog.text
    And t.call_tool("extra", {}) == "ok"
    And t.call_tool("build_feature", {}) != "plugin build"

  @rule-R4 @rule-R5
  Scenario: Core names no optional package
    Given source = inspect.getsource(mcp_tools)
    Then "_ENSEMBLE_PACKAGE" not in source and "_installed" not in source and "importlib" not in source
    And "_handle_build_feature_ensemble" not in source and "build_feature_ensemble" not in source
    And not hasattr(ACETools, "_handle_build_feature_ensemble")

  @rule-R2 @rule-R3
  Scenario: Core's reserved names are the ones its handler map lists
    Given toolset = SimpleNamespace(tool_definitions=lambda: [{"name": "newcore", "description": "plugin", "inputSchema": {"type": "object", "properties": {}}}, {"name": "extra", "description": "x", "inputSchema": {"type": "object", "properties": {}}}], handlers=lambda server: {"newcore": lambda args: "plugin", "extra": lambda args: "ok"})
    And monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points(FakeEntryPoint("one", lambda: toolset)))
    And monkeypatch.setattr(ACETools, "_core_handlers", lambda self: {"query": lambda args: "core query", "newcore": lambda args: "core newcore"})
    And t = ACETools(playbook_id="pb1") and t._audit = None
    When names = [tool["name"] for tool in t.get_tool_definitions()]
    Then "newcore" not in names and names[-1] == "extra"
    And t.call_tool("newcore", {}) == "core newcore" and t.call_tool("query", {}) == "core query"
    And '"list_providers"' not in inspect.getsource(ACETools._append_mcp_toolset_definitions) if hasattr(ACETools, "_append_mcp_toolset_definitions") else True
