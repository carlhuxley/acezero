# Build with:
#   ace tdd --feature features/plugins.feature
#     --impl acezero/plugins.py
#     --test tests/test_plugins.py
#     --model openrouter/openai/gpt-6-luna-pro
#
# Plugin points: how core finds optional features without importing them.
# A package installed beside acezero registers objects under three
# entry-point groups (importlib.metadata); core asks this module for them
# and never imports the package. With nothing registered, core behaves as
# it does with no optional packages installed.
#
# Today (checked 2026-11-25): core reaches its optional features through
# imports guarded by try/except ImportError or importlib.util.find_spec, in
# acezero/cli/factory.py (_route_llm, build_learn_gate),
# acezero/cli/config.py (_valid_curator_modes) and acezero/mcp/tools.py
# (_installed, _route_model, the ensemble tool). The routing decision type
# lives in the optional package and core names it only under
# TYPE_CHECKING. acezero/plugins.py doesn't exist. This build adds it;
# switching those callers over is a separate change.
#
# Second change (checked 2026-11-28; callers switched since): a curator
# mode may check its own settings, so core's config loader needn't know
# them. CuratorMode is the Protocol a mode follows; core calls validate
# when it loads a config (features/curator_mode_plugin.feature). And
# summary_line names no particular router: it said "broker" (the name of
# one router plugin), and now says "router".
#
# New module acezero/plugins.py. Standard library only; it imports nothing
# from acezero, so every other module, optional or not, can import it.
# Exact public shapes:
#   from importlib import metadata          (module-level name `metadata`)
#   MODEL_ROUTER_GROUP = "acezero.model_router"
#   CURATOR_MODES_GROUP = "acezero.curator_modes"
#   MCP_TOOLS_GROUP = "acezero.mcp_tools"
#   @dataclass class ModelRoutingDecision:
#       selected_model: str
#       candidates: list[str]
#       confidence: float
#       verdict: str                         # APPLY | ASK_FIRST | SKIP
#       is_fallback: bool
#       task_type: str | None = None
#       scored_candidates: list[tuple[str, float]] = field(default_factory=list)
#       reason: str = ""
#       def to_payload(self) -> dict
#       def summary_line(self) -> str
#   class ModelRouter(Protocol):
#       def route(self, candidates: list[str], task_type: str,
#                 audit_database_url: str) -> ModelRoutingDecision: ...
#   class CuratorMode(Protocol):
#       def __call__(self, config: Any, curator: Any, playbook_manager: Any,
#                    audit_client: Any) -> Any: ...
#       def validate(self, config: Any) -> None: ...
#   class McpToolset(Protocol):
#       def tool_definitions(self) -> list[dict]: ...
#       def handlers(self, server: Any) -> dict[str, Callable[[dict], Any]]: ...
#   def load_plugins(group: str, entry_points=None) -> dict[str, Any]
#   def model_router(entry_points=None) -> ModelRouter | None
#   def curator_modes(entry_points=None) -> dict[str, Callable[..., Any]]
#   def valid_curator_modes(entry_points=None) -> tuple[str, ...]
#   def mcp_toolsets(entry_points=None) -> list[McpToolset]
# Private helpers (leading underscore) are allowed. Logging goes to
# logging.getLogger("acezero.plugins").
#
#   [R1] load_plugins(group, entry_points) gets the group's entry points by
#        calling entry_points(group) when entry_points is given, else
#        metadata.entry_points(group=group) (looked up through the
#        module-level `metadata` at call time). Each entry point has .name
#        and .load(). It returns {name: ep.load()}, its keys in sorted name
#        order. When two entry points share a name, the first one seen
#        (in the order they were given) is kept and the other is skipped
#        with a warning containing the group and the name. When .load()
#        raises any Exception, that entry point is skipped with a warning
#        containing the group, the name and the exception's text.
#        load_plugins never raises because of a plugin.
#   [R2] model_router(entry_points) loads MODEL_ROUTER_GROUP. None when
#        nothing is registered. With one, it calls the loaded object (a
#        factory taking no arguments) and returns what it returns. With two
#        or more it raises ValueError(f"more than one model router
#        installed: {names}"), names being the sorted names joined with
#        ", ", and calls none of them.
#   [R3] curator_modes(entry_points) loads CURATOR_MODES_GROUP and returns
#        {name: loaded object} without calling anything (each is a factory
#        that core calls later with (config, curator, playbook_manager,
#        audit_client); one may also have validate(config), CuratorMode,
#        which core calls to check its settings). The name "standard" is
#        core's own mode: a plugin
#        registered as "standard" is left out, with a warning containing
#        "standard". valid_curator_modes(entry_points) is ("standard",)
#        followed by the names curator_modes returns, in its order.
#   [R4] mcp_toolsets(entry_points) loads MCP_TOOLS_GROUP and calls each
#        loaded object (a factory taking no arguments) in name order,
#        returning their results as a list. A factory that raises any
#        Exception is left out with a warning containing the group, the
#        name and the exception's text.
#   [R5] ModelRoutingDecision.to_payload() returns {"selected_model",
#        "candidates", "confidence": round(confidence, 4), "verdict",
#        "is_fallback", "task_type", "scored_candidates": [[ref,
#        round(score, 4)] for each pair], "reason"}, keys in that order.
#        summary_line():
#        - fewer than 2 candidates: f"Model: {selected_model} (no routing — single candidate)"
#        - is_fallback: f"Model: {selected_model} (router fallback — no audit history for {len(candidates)} candidates)"
#        - otherwise f"Model: {selected_model} (router {verdict}, confidence {confidence:.2f}{tail})"
#          where tail is "" when no scored candidate other than the
#          selected one exists, else "; others: " followed by
#          f"{ref}={score:.2f}" for each scored candidate whose ref isn't
#          selected_model, in order, joined with ", ".
#        The dashes in the first two are em dashes (U+2014).
#        ModelRoutingDecision is a dataclass (dataclasses.is_dataclass), so
#        two decisions with equal fields are ==; scored_candidates defaults
#        to [] and reason to "". ModelRouter and McpToolset are
#        typing.Protocol classes whose methods are plain functions (not
#        properties) with exactly the parameters shown above: route(self,
#        candidates, task_type, audit_database_url), tool_definitions(self),
#        handlers(self, server); neither class defines __call__.
#        CuratorMode is a typing.Protocol class too, whose __call__ and
#        validate are plain functions with exactly the parameters shown
#        above: __call__(self, config, curator, playbook_manager,
#        audit_client) and validate(self, config).
#   [R6] acezero/plugins.py imports only standard-library modules: no
#        "acezero" import of any kind, no relative import, and every
#        imported top-level module is one of __future__, collections,
#        dataclasses, importlib, logging, typing (so no pytest, no
#        third-party package). The test checks this list, not
#        sys.stdlib_module_names: ACE's sandbox forbids importing sys.
#   [R7] acezero/plugins.py holds no test helpers and re-exports nothing
#        for the tests: it has no attribute FakeEntryPoint,
#        fake_entry_points, pytest, ast, Path or plugins. The fakes live in
#        tests/conftest.py; tests/test_plugins.py imports from
#        acezero.plugins only the names listed under Testing strategy.
#
# Superseded test, deleted before the second build (it pins the old
# wording): tests/test_plugins.py's
# test_summary_line_matches_all_four_routing_scenarios.
#
# Not in scope: switching factory.py, config.py and mcp/tools.py over to
# these functions, registering any plugin, and moving the decision type out
# of the optional package (a separate change, which also re-exports it
# there).
#
# Testing strategy: tests/test_plugins.py starts with
#   import ast, dataclasses, inspect, logging, typing
#   from pathlib import Path
#   import pytest
#   import acezero.plugins as plugins
#   from acezero.plugins import (CURATOR_MODES_GROUP, MCP_TOOLS_GROUP,
#       MODEL_ROUTER_GROUP, CuratorMode, McpToolset, ModelRouter,
#       ModelRoutingDecision,
#       curator_modes, load_plugins, mcp_toolsets, model_router,
#       valid_curator_modes)
#   from tests.conftest import FakeEntryPoint, fake_entry_points
# Those are its only imports from acezero.plugins. The two fakes are
# hand-written glue in tests/conftest.py, there before the build; the test
# imports them and never defines its own:
#   class FakeEntryPoint: __init__(self, name, value=None, error=None);
#     .name; .load() raises error when it is set, else returns value.
#   def fake_entry_points(*eps): returns a function f(group) that records
#     group in a list f.groups and returns list(eps).
# Nothing is installed.
# Warnings are checked with pytest's caplog at logging.WARNING for logger
# "acezero.plugins". [R1]'s default path is checked with
# monkeypatch.setattr(plugins.metadata, "entry_points", fake) where fake
# accepts group= as a keyword. [R6] parses acezero/plugins.py with ast.
# No network, no files besides acezero/plugins.py read by [R6].

Feature: Core finds optional features through entry points
  As the maintainer of ACE's core
  I want optional features discovered through registered entry points
  So that core never imports the packages that provide them

  @rule-R1 @rule-R6 @rule-R7
  Scenario: Plugins load by name, in name order, from the group asked for
    Given eps = fake_entry_points(FakeEntryPoint("zeta", value=1), FakeEntryPoint("alpha", value=2))
    When loaded = load_plugins("acezero.example", eps)
    Then loaded == {"alpha": 2, "zeta": 1}
    And list(loaded) == ["alpha", "zeta"]
    And eps.groups == ["acezero.example"]
    And MODEL_ROUTER_GROUP == "acezero.model_router" and CURATOR_MODES_GROUP == "acezero.curator_modes" and MCP_TOOLS_GROUP == "acezero.mcp_tools"
    And not [n for n in ast.walk(ast.parse(Path(plugins.__file__).read_text())) if (isinstance(n, ast.Import) and any(a.name.split(".")[0] not in {"__future__", "collections", "dataclasses", "importlib", "logging", "typing"} for a in n.names)) or (isinstance(n, ast.ImportFrom) and (n.level or (n.module or "").split(".")[0] not in {"__future__", "collections", "dataclasses", "importlib", "logging", "typing"}))]
    And [name for name in ("FakeEntryPoint", "fake_entry_points", "pytest", "ast", "Path", "plugins") if hasattr(plugins, name)] == []
    And getattr(ModelRouter, "_is_protocol", False) is True and getattr(McpToolset, "_is_protocol", False) is True
    And "__call__" not in ModelRouter.__dict__ and "__call__" not in McpToolset.__dict__
    And list(inspect.signature(ModelRouter.__dict__["route"]).parameters) == ["self", "candidates", "task_type", "audit_database_url"]
    And inspect.isfunction(McpToolset.__dict__["tool_definitions"]) and list(inspect.signature(McpToolset.__dict__["tool_definitions"]).parameters) == ["self"]
    And inspect.isfunction(McpToolset.__dict__["handlers"]) and list(inspect.signature(McpToolset.__dict__["handlers"]).parameters) == ["self", "server"]

  @rule-R1
  Scenario: A plugin that fails to load is skipped with a warning; a duplicate name keeps the first
    Given eps = fake_entry_points(FakeEntryPoint("twin", value="a"), FakeEntryPoint("faulty", error=ImportError("no module named fancy")), FakeEntryPoint("twin", value="b"))
    When loaded = load_plugins("acezero.example", eps)
    Then loaded == {"twin": "a"}
    And any("acezero.example" in r.getMessage() and "faulty" in r.getMessage() and "no module named fancy" in r.getMessage() and r.levelno == logging.WARNING for r in caplog.records)
    And any("acezero.example" in r.getMessage() and "twin" in r.getMessage() and r.levelno == logging.WARNING for r in caplog.records)

  @rule-R1 @rule-R2 @rule-R3 @rule-R4
  Scenario: Without an entry_points function, importlib.metadata is asked for the group
    Given monkeypatch.setattr(plugins.metadata, "entry_points", lambda group: [FakeEntryPoint("only", value=group)])
    Then load_plugins("acezero.example") == {"only": "acezero.example"}
    And load_plugins("acezero.other") == {"only": "acezero.other"}
    When monkeypatch.setattr(plugins.metadata, "entry_points", lambda group: [FakeEntryPoint("only", value=lambda: group)])
    Then model_router() == "acezero.model_router"
    And mcp_toolsets() == ["acezero.mcp_tools"]
    And list(curator_modes()) == ["only"]
    And valid_curator_modes() == ("standard", "only")

  @rule-R2
  Scenario: No router, one router, or too many
    Given router = object()
    Then model_router(fake_entry_points()) is None
    And model_router(fake_entry_points(FakeEntryPoint("broker", value=lambda: router))) is router
    When calls = []
    And eps = fake_entry_points(FakeEntryPoint("b", value=lambda: calls.append("b")), FakeEntryPoint("a", value=lambda: calls.append("a")))
    Then pytest.raises(ValueError, model_router, eps).match("^more than one model router installed: a, b$")
    And calls == []
    And eps.groups == ["acezero.model_router"]

  @rule-R3
  Scenario: Curator modes are factories, returned uncalled, and "standard" stays core's
    Given calls = []
    And dream = lambda config, curator, playbook_manager, audit_client: calls.append("dream")
    And eps = fake_entry_points(FakeEntryPoint("standard", value=lambda *a: calls.append("standard")), FakeEntryPoint("dream", value=dream))
    When modes = curator_modes(eps)
    Then modes == {"dream": dream}
    And calls == []
    And any("standard" in r.getMessage() and r.levelno == logging.WARNING for r in caplog.records)
    And valid_curator_modes(eps) == ("standard", "dream")
    And valid_curator_modes(fake_entry_points()) == ("standard",)
    And eps.groups[0] == "acezero.curator_modes"

  @rule-R4
  Scenario: MCP toolsets are built in name order; one that fails to build is left out
    Given eps = fake_entry_points(FakeEntryPoint("zz", value=lambda: "Z"), FakeEntryPoint("bad", value=lambda: 1 / 0), FakeEntryPoint("aa", value=lambda: "A"))
    When toolsets = mcp_toolsets(eps)
    Then toolsets == ["A", "Z"]
    And any("acezero.mcp_tools" in r.getMessage() and "bad" in r.getMessage() and "division by zero" in r.getMessage() for r in caplog.records)
    And mcp_toolsets(fake_entry_points()) == []

  @rule-R5
  Scenario: A routing decision's payload rounds scores and keeps key order
    Given d = ModelRoutingDecision(selected_model="p/b", candidates=["p/a", "p/b"], confidence=0.123456, verdict="APPLY", is_fallback=False, task_type="python", scored_candidates=[("p/a", 0.33333), ("p/b", 0.987654)], reason="best history")
    Then d.to_payload() == {"selected_model": "p/b", "candidates": ["p/a", "p/b"], "confidence": 0.1235, "verdict": "APPLY", "is_fallback": False, "task_type": "python", "scored_candidates": [["p/a", 0.3333], ["p/b", 0.9877]], "reason": "best history"}
    And list(d.to_payload()) == ["selected_model", "candidates", "confidence", "verdict", "is_fallback", "task_type", "scored_candidates", "reason"]
    And ModelRoutingDecision(selected_model="p/a", candidates=["p/a"], confidence=1.0, verdict="APPLY", is_fallback=False).to_payload()["scored_candidates"] == []
    And dataclasses.is_dataclass(ModelRoutingDecision)
    And ModelRoutingDecision(selected_model="p/a", candidates=["p/a"], confidence=1.0, verdict="APPLY", is_fallback=False) == ModelRoutingDecision(selected_model="p/a", candidates=["p/a"], confidence=1.0, verdict="APPLY", is_fallback=False, scored_candidates=[], reason="")

  @rule-R5
  Scenario: A routing decision's summary line
    Given single = ModelRoutingDecision(selected_model="p/a", candidates=["p/a"], confidence=1.0, verdict="APPLY", is_fallback=False)
    And fallback = ModelRoutingDecision(selected_model="p/a", candidates=["p/a", "p/b", "p/c"], confidence=0.0, verdict="ASK_FIRST", is_fallback=True)
    And routed = ModelRoutingDecision(selected_model="p/b", candidates=["p/a", "p/b", "p/c"], confidence=0.8, verdict="APPLY", is_fallback=False, scored_candidates=[("p/a", 0.5), ("p/b", 0.8), ("p/c", 0.25)])
    And alone = ModelRoutingDecision(selected_model="p/b", candidates=["p/a", "p/b"], confidence=0.8, verdict="SKIP", is_fallback=False, scored_candidates=[("p/b", 0.8)])
    Then single.summary_line() == "Model: p/a (no routing — single candidate)"
    And fallback.summary_line() == "Model: p/a (router fallback — no audit history for 3 candidates)"
    And routed.summary_line() == "Model: p/b (router APPLY, confidence 0.80; others: p/a=0.50, p/c=0.25)"
    And alone.summary_line() == "Model: p/b (router SKIP, confidence 0.80)"
    And "broker" not in inspect.getsource(ModelRoutingDecision)

  @rule-R3 @rule-R5
  Scenario: A curator mode's contract is a Protocol with a call and a validate
    Then getattr(CuratorMode, "_is_protocol", False) is True
    And inspect.isfunction(CuratorMode.__dict__["__call__"]) and list(inspect.signature(CuratorMode.__dict__["__call__"]).parameters) == ["self", "config", "curator", "playbook_manager", "audit_client"]
    And inspect.isfunction(CuratorMode.__dict__["validate"]) and list(inspect.signature(CuratorMode.__dict__["validate"]).parameters) == ["self", "config"]
