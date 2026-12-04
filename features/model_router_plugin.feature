# Build with:
#   ace tdd --feature features/model_router_plugin.feature
#     --impl acezero/cli/factory.py
#     --edit acezero/mcp/tools.py
#     --test tests/test_model_router_plugin.py
#     --model openrouter/openai/gpt-6-luna-pro
#
# Core finds the model router through the acezero.model_router plugin
# point (acezero/plugins.py, features/plugins.feature) instead of importing
# an optional package. With no router registered, behaviour is what it is
# today without one.
#
# Today (checked 2026-11-25):
# - acezero/cli/factory.py: _route_llm(config, audit_client) returns None
#   when config.candidate_models is empty. Otherwise it tries to import
#   route_model from the optional router package; when that fails, one
#   candidate returns None (build_agent then uses that candidate directly)
#   and two or more raise ValueError("candidate_models lists {n} models;
#   list one, name one with --model, or use model_ladder"). When the import
#   works it calls route_model(config.candidate_models, task_type="python",
#   audit_database_url=default_local_audit_url()), emits a
#   ROUTING_DECISION audit event (actor_id=decision.selected_model,
#   payload=decision.to_payload(), playbook_id=config.playbook_id or None;
#   any exception from the emit is swallowed) and returns the decision.
#   The decision type is imported from the optional package under
#   TYPE_CHECKING only. build_agent calls _route_llm only when neither a
#   model_ref nor a model ladder is given.
# - acezero/mcp/tools.py: _ROUTER_PACKAGE names the optional package and
#   _installed(module) checks it with importlib.util.find_spec.
#   get_tool_definitions() deletes the "models" property from
#   build_feature's inputSchema when the package isn't installed.
#   ACETools._route_model(args, task_type, playbook_id) returns None unless
#   args["models"] is a list of 2 or more; then, without the package, it
#   raises ValueError(f"'models' lists {n} models; name one with 'model'"),
#   and with it calls route_model([str(c) for c in candidates],
#   task_type=task_type, audit_database_url=self._audit.database_url),
#   emits the same ROUTING_DECISION event (playbook_id=playbook_id; a
#   failed emit is logged at debug and swallowed) and returns the decision.
#
#   [R1] _route_llm asks acezero.plugins for the router, looking up
#        plugins.model_router through the module at call time
#        (`from acezero import plugins`, then `plugins.model_router()`),
#        and only when config.candidate_models is non-empty. With no
#        candidates it returns None without asking. When model_router()
#        returns None: one candidate returns None, two or more raise the
#        same ValueError as today. Otherwise it calls
#        router.route(list(config.candidate_models), task_type="python",
#        audit_database_url=default_local_audit_url()), emits the
#        ROUTING_DECISION event exactly as today and returns the decision.
#        A ValueError from model_router() itself (two routers installed)
#        propagates.
#   [R2] acezero/cli/factory.py names no optional package: no import of
#        the router package anywhere in it, TYPE_CHECKING included. Its return
#        annotation uses ModelRoutingDecision from acezero.plugins.
#   [R3] get_tool_definitions() keeps the "models" property of
#        build_feature's inputSchema exactly when
#        plugins.load_plugins(plugins.MODEL_ROUTER_GROUP) is non-empty, so
#        listing tools never builds a router. Everything else in the
#        listing is unchanged.
#   [R4] ACETools._route_model: same as today up to the router. For 2 or
#        more models it calls plugins.model_router() (through the module at
#        call time); None raises the same ValueError as today; otherwise
#        router.route([str(c) for c in candidates], task_type=task_type,
#        audit_database_url=self._audit.database_url), the same audit
#        event, and the decision is returned. Fewer than 2 models (or a
#        "models" that isn't a list) returns None without asking.
#   [R5] acezero/mcp/tools.py has no _ROUTER_PACKAGE and imports nothing
#        from the router package. _installed and _ENSEMBLE_PACKAGE stayed
#        until the extra tools moved to their own plugin point
#        (features/mcp_toolset_plugin.feature).
#   [R6] Unchanged: build_agent's choice between model_ref, a ladder and
#        candidate_models; the routing payload in build_feature's result;
#        importing acezero.cli.factory or acezero.mcp.tools loads no
#        optional package.
#
# Superseded tests, deleted before the build (they test the import
# mechanism this replaces; the scenarios below cover the behaviour):
# - tests/test_cli_factory.py: test_model_ref_beats_candidate_models_routing,
#   test_single_candidate_model_is_used_instead_of_the_env_default,
#   test_candidate_models_route_and_select_the_model,
#   test_routing_decision_is_audited (the one in TestBuildAgentWiring),
#   TestWithoutTheModelRouter.test_one_candidate_is_used_as_is,
#   TestWithoutTheModelRouter.test_two_candidates_are_refused_with_how_to_proceed.
#   TestWithoutTheModelRouter.test_importing_the_factory_does_not_load_the_broker
#   stays.
# - tests/test_mcp_optional_tools.py:
#   test_without_the_router_build_feature_offers_no_models,
#   test_without_the_router_two_models_are_refused,
#   test_without_the_router_fewer_than_two_models_need_no_routing; and
#   test_with_both_installed_everything_is_offered loses its "models"
#   assertion (its ensemble assertion stays).
# - tests/test_mcp_build_feature_language.py, TestModelRouting:
#   test_two_models_route_and_select_the_client,
#   test_routing_decision_is_audited.
#
# Not in scope: the router plugin itself and moving the decision type out
# of the optional package (a separate change); curator modes;
# the ensemble tool; registering entry points.
#
# Testing strategy: tests/test_model_router_plugin.py starts with
#   from unittest.mock import MagicMock, patch
#   import pytest
#   import acezero.plugins as plugins
#   from acezero.audit.local_client import LocalAuditClient, default_local_audit_url
#   from acezero.audit.schemas import AuditEventType
#   from acezero.cli.factory import build_agent
#   from acezero.plugins import ModelRoutingDecision
#   from tests.conftest import FakeEntryPoint, fake_entry_points
# and uses two fixtures that are hand-written glue in tests/conftest.py,
# there before the build: routing_config (a ProjectConfig for a tmp
# project with src/ and tests/, playbook_id "test-project",
# max_iterations 5) and routing_tools (ACETools(playbook_id="pb1") whose
# _audit is a LocalAuditClient on a tmp SQLite file). It never defines its
# own fakes or fixtures. Registered plugins are faked with
# monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points(...)),
# a router is a MagicMock whose route returns a ModelRoutingDecision, and
# "nothing registered" is fake_entry_points() with no arguments. Audit
# events are checked with patch.object(LocalAuditClient, "emit_simple").
# No network, no containers, no LLM calls (build_agent only wires).

Feature: Core finds the model router through its plugin point
  As the maintainer of ACE's core
  I want model routing to come from a registered plugin
  So that core never imports the package that provides it

  @rule-R1 @rule-R6
  Scenario: Without candidate models no router is asked for
    Given asked = []
    And monkeypatch.setattr(plugins, "model_router", lambda: asked.append(1))
    When handle = build_agent(routing_config)
    Then handle.routing is None
    And asked == []

  @rule-R1
  Scenario: With no router registered, one candidate is used as-is and two are refused
    Given monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points())
    And routing_config.candidate_models = ["openrouter/qwen/q1"]
    When handle = build_agent(routing_config)
    Then handle.routing is None
    And handle.runner._runner_kwargs["model_id"] == "openrouter/qwen/q1"
    When routing_config.candidate_models = ["openrouter/qwen/q1", "ollama/q2"]
    Then pytest.raises(ValueError, build_agent, routing_config).match("^candidate_models lists 2 models; list one, name one with --model, or use model_ladder$")

  @rule-R1
  Scenario: A registered router picks the model and the choice is audited
    Given decision = ModelRoutingDecision(selected_model="ollama/q2", candidates=["openrouter/qwen/q1", "ollama/q2"], confidence=0.5, verdict="APPLY", is_fallback=False, task_type="python")
    And router = MagicMock()
    And router.route.return_value = decision
    And monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points(FakeEntryPoint("fake", value=lambda: router)))
    And routing_config.candidate_models = ["openrouter/qwen/q1", "ollama/q2"]
    When emit = patch.object(LocalAuditClient, "emit_simple").start()
    And handle = build_agent(routing_config)
    Then handle.routing is decision
    And handle.runner._runner_kwargs["model_id"] == "ollama/q2"
    And router.route.call_args.args == (["openrouter/qwen/q1", "ollama/q2"],)
    And router.route.call_args.kwargs == {"task_type": "python", "audit_database_url": default_local_audit_url()}
    And [c.kwargs for c in emit.call_args_list if c.kwargs.get("event_type") == AuditEventType.ROUTING_DECISION] == [{"event_type": AuditEventType.ROUTING_DECISION, "actor_id": "ollama/q2", "payload": decision.to_payload(), "playbook_id": "test-project"}]
    And patch.stopall() is None

  @rule-R1 @rule-R6
  Scenario: An explicit model wins over candidate models, and the router isn't asked
    Given router = MagicMock()
    And monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points(FakeEntryPoint("fake", value=lambda: router)))
    And routing_config.candidate_models = ["ollama/a", "ollama/b"]
    When handle = build_agent(routing_config, model_ref="anthropic/claude-sonnet-4-5")
    Then handle.routing is None
    And router.route.called is False
    And handle.runner._runner_kwargs["model_id"] == "anthropic/claude-sonnet-4-5"

  @rule-R2 @rule-R5 @rule-R6
  Scenario: Neither the factory nor the MCP tools name the router package
    Given factory_source = open(build_agent.__code__.co_filename).read()
    And tools_source = open(routing_tools.__class__.__init__.__code__.co_filename).read()
    And router_package = "acezero." + "broker"
    Then router_package not in factory_source and "TYPE_CHECKING" not in factory_source
    And router_package not in tools_source and "_ROUTER_PACKAGE" not in tools_source
    And "_ENSEMBLE_PACKAGE" in tools_source and "def _installed" in tools_source

  @rule-R3
  Scenario: build_feature offers "models" only when a router is registered, without building it
    Given built = []
    When monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points())
    Then "models" not in next(t for t in routing_tools.get_tool_definitions() if t["name"] == "build_feature")["inputSchema"]["properties"]
    When monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points(FakeEntryPoint("fake", value=lambda: built.append(1))))
    Then "models" in next(t for t in routing_tools.get_tool_definitions() if t["name"] == "build_feature")["inputSchema"]["properties"]
    And "model" in next(t for t in routing_tools.get_tool_definitions() if t["name"] == "build_feature")["inputSchema"]["properties"]
    And built == []

  @rule-R4
  Scenario: The MCP tools route two or more models through a registered router
    Given decision = ModelRoutingDecision(selected_model="b/m", candidates=["a/m", "b/m"], confidence=0.9, verdict="APPLY", is_fallback=False, task_type="go")
    And router = MagicMock()
    And router.route.return_value = decision
    And monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points(FakeEntryPoint("fake", value=lambda: router)))
    When emit = patch.object(LocalAuditClient, "emit_simple").start()
    And result = routing_tools._route_model({"models": ["a/m", "b/m"]}, task_type="go", playbook_id="pb7")
    Then result is decision
    And router.route.call_args.args == (["a/m", "b/m"],)
    And router.route.call_args.kwargs == {"task_type": "go", "audit_database_url": routing_tools._audit.database_url}
    And [c.kwargs for c in emit.call_args_list if c.kwargs.get("event_type") == AuditEventType.ROUTING_DECISION] == [{"event_type": AuditEventType.ROUTING_DECISION, "actor_id": "b/m", "payload": decision.to_payload(), "playbook_id": "pb7"}]
    And routing_tools._route_model({"models": ["a/m"]}, task_type="go", playbook_id="pb7") is None
    And router.route.call_count == 1
    And patch.stopall() is None

  @rule-R4
  Scenario: Without a router the MCP tools refuse two models and pass one through
    Given monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points())
    Then pytest.raises(ValueError, routing_tools._route_model, {"models": ["a/m", "b/m"]}, task_type="python", playbook_id="pb1").match("^'models' lists 2 models; name one with 'model'$")
    And routing_tools._route_model({"models": ["a/m"]}, task_type="python", playbook_id="pb1") is None
    And routing_tools._route_model({"models": "a/m"}, task_type="python", playbook_id="pb1") is None
