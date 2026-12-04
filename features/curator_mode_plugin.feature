# Build with:
#   ace tdd --feature features/curator_mode_plugin.feature
#     --impl acezero/cli/factory.py
#     --edit acezero/cli/config.py
#     --test tests/test_curator_mode_plugin.py
#     --model openrouter/openai/gpt-6-luna-pro
#
# Core finds curator modes other than "standard" through the
# acezero.curator_modes plugin point (acezero/plugins.py,
# features/plugins.feature) instead of importing an optional package. With
# no mode registered, only "standard" is accepted, as today without one.
#
# Second change (R5, R6; checked 2026-11-28): a mode checks its own
# settings. ProjectConfig.load (acezero/cli/config.py) asks
# plugins.valid_curator_modes() once, and then, still in core, refuses
# curator_mode "dream" unless its stripped dream_engine is "uplift" or
# contains ":", with a ValueError naming dream_engine. A registered mode
# may now have validate(config) (acezero.plugins.CuratorMode,
# features/plugins.feature), and the mode that needs that check has one
# doing it, so core's copy goes.
#
# Today (checked 2026-11-27):
# - acezero/cli/factory.py: build_learn_gate(config, curator,
#   playbook_manager, audit_client) returns None unless
#   config.curator_mode == "dream". For "dream" it imports the optional
#   gate modules inside the function and builds the gate itself.
# - acezero/cli/config.py: _DREAM_GATE_MODULE names the optional gate
#   module and _valid_curator_modes() is ("standard",) when
#   importlib.util.find_spec cannot find it, else ("standard", "dream").
#   ProjectConfig.load raises ValueError(f"curator_mode must be one of
#   {valid_modes}, got {curator_mode!r}") for any other mode. It then
#   refuses curator_mode "dream" unless dream_engine is "uplift" or
#   contains ":".
# - acezero.plugins.curator_modes() returns {name: factory} for the
#   registered acezero.curator_modes entry points, without calling them;
#   plugins.valid_curator_modes() is ("standard", *those names).
#
#   [R1] build_learn_gate returns None when config.curator_mode is
#        "standard", without asking acezero.plugins. Otherwise it asks for
#        the modes through the module at call time
#        (`from acezero import plugins`, then `plugins.curator_modes()`),
#        once. A registered mode's factory is called positionally with
#        (config, curator, playbook_manager, audit_client) and what it
#        returns is returned; nothing it raises is caught. A mode that
#        isn't registered raises ValueError(f"curator_mode must be one of
#        {valid}, got {mode!r}"), valid being ("standard", *the registered
#        names), a tuple.
#   [R2] acezero/cli/factory.py imports no optional gate module anywhere:
#        its only import from acezero.core.curator is
#        `from acezero.core.curator.module import Curator`, as today.
#        Its build_learn_gate docstring says it asks the plugin point.
#   [R3] ProjectConfig.load accepts curator_mode exactly when it is in
#        plugins.valid_curator_modes() (asked through the module at call
#        time), with today's message otherwise. acezero/cli/config.py has
#        no _DREAM_GATE_MODULE and no _valid_curator_modes, and neither
#        file calls importlib.util.find_spec.
#   [R4] Unchanged: ProjectConfig.load's dream_engine reading (stripped,
#        "" when absent, stored on the config); build_agent's and
#        acezero/cli/main.py's calls to build_learn_gate; importing
#        acezero.cli.factory or acezero.cli.config loads no optional
#        package and lists no entry points.
#   [R5] ProjectConfig.load asks for the modes once per load, as
#        `plugins.curator_modes()` through the module at call time (R3's
#        check is then curator_mode in ("standard", *those names), same
#        message). Once it has built the ProjectConfig, and only when
#        curator_mode isn't "standard", it calls the mode's
#        validate(config) with that ProjectConfig if the registered object
#        has a validate attribute, and returns the config. A mode without
#        validate accepts every config. Whatever validate raises reaches
#        the caller unchanged; nothing is caught.
#   [R6] ProjectConfig.load no longer checks dream_engine itself: its
#        source has no "requires dream_engine", no "UpliftProxyEngine" and
#        no "== \"dream\"" (the check moved into the mode that needs it). The
#        comment above ProjectConfig's curator_mode field says that
#        "standard" is core's own mode, others come from the
#        acezero.curator_modes plugin point and check their own settings,
#        and that dream_engine is read for a mode that needs an engine
#        import path ("package.module:attr").
#
# Superseded tests, deleted before the build (they test the find_spec
# check this replaces; the scenarios below cover the behaviour):
# - tests/test_cli_config.py: test_dream_mode_is_refused_without_the_learn_gate,
#   test_dream_mode_is_accepted_with_the_learn_gate.
# - Second change: the scenario "The dream engine check stays in the
#   config" and its test (R4 kept that check, checked at an earlier commit); the
#   mode that registers dream checks it now, in its own package.
# Not in scope: the modes themselves; the ensemble tool.
#
# Testing strategy: tests/test_curator_mode_plugin.py starts with
#   import inspect
#   from types import SimpleNamespace
#   import pytest
#   import acezero.plugins as plugins
#   from acezero.cli import config as config_module
#   from acezero.cli import factory
#   from acezero.cli.config import ProjectConfig
#   from tests.conftest import FakeEntryPoint, fake_entry_points
# It never defines its own fakes or fixtures. Registered modes are faked
# with monkeypatch.setattr(plugins.metadata, "entry_points",
# fake_entry_points(...)); eps.groups lists the groups asked for. A
# scenario that loads a config first runs (tmp_path / ".ace").mkdir() and
# writes the scenario's text to tmp_path / ".ace" / "config.yaml", then
# calls ProjectConfig.load(tmp_path). Errors are checked with
# pytest.raises(ValueError) and str(raised.value) ==. No network, no
# containers, no LLM calls.

Feature: Core finds curator modes through their plugin point
  As the maintainer of ACE's LEARN phase
  I want core to build a non-standard curator mode's gate from its plugin
  So that core works with or without the modes installed

  @rule-R1
  Scenario: Standard mode asks no plugin
    Given eps = fake_entry_points()
    And monkeypatch.setattr(plugins.metadata, "entry_points", eps)
    Then factory.build_learn_gate(SimpleNamespace(curator_mode="standard"), object(), object(), object()) is None
    And eps.groups == []

  @rule-R1
  Scenario: A registered mode's factory builds the gate
    Given gate = object()
    And calls = []
    And make = lambda *args: calls.append(args) or gate
    And eps = fake_entry_points(FakeEntryPoint("dream", make))
    And monkeypatch.setattr(plugins.metadata, "entry_points", eps)
    And config = SimpleNamespace(curator_mode="dream")
    And curator, pm, audit = object(), object(), object()
    When result = factory.build_learn_gate(config, curator, pm, audit)
    Then result is gate
    And calls == [(config, curator, pm, audit)]
    And eps.groups == ["acezero.curator_modes"]

  @rule-R1
  Scenario: A mode that isn't registered is refused when the gate is built
    Given monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points(FakeEntryPoint("dream", object())))
    When factory.build_learn_gate(SimpleNamespace(curator_mode="turbo"), object(), object(), object()) raises ValueError
    Then str(raised.value) == "curator_mode must be one of ('standard', 'dream'), got 'turbo'"

  @rule-R3
  Scenario: The config accepts a registered mode
    Given monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points(FakeEntryPoint("tidy", object())))
    And .ace/config.yaml is "curator_mode: tidy\n"
    Then ProjectConfig.load(tmp_path).curator_mode == "tidy"

  @rule-R3
  Scenario: Without a registered mode only standard is accepted
    Given monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points())
    And .ace/config.yaml is "curator_mode: dream\ndream_engine: uplift\n"
    When ProjectConfig.load(tmp_path) raises ValueError
    Then str(raised.value) == "curator_mode must be one of ('standard',), got 'dream'"

  @rule-R2 @rule-R3
  Scenario: Core names no optional gate module
    Given factory_source = inspect.getsource(factory)
    And config_source = inspect.getsource(config_module)
    Then [line.strip() for line in factory_source.splitlines() if "acezero.core.curator" in line] == ["from acezero.core.curator.module import Curator"]
    And "acezero.core.curator" not in config_source
    And "_DREAM_GATE_MODULE" not in config_source and "_valid_curator_modes" not in config_source
    And "find_spec" not in config_source and "find_spec" not in factory_source

  @rule-R5
  Scenario: A registered mode checks the loaded config
    Given seen = []
    And mode = SimpleNamespace(validate=lambda config: seen.append(config))
    And eps = fake_entry_points(FakeEntryPoint("tidy", mode))
    And monkeypatch.setattr(plugins.metadata, "entry_points", eps)
    And .ace/config.yaml is "curator_mode: tidy\ndream_engine: '  pkg.mod:make  '\n"
    When config = ProjectConfig.load(tmp_path)
    Then seen == [config] and isinstance(config, ProjectConfig)
    And config.curator_mode == "tidy" and config.dream_engine == "pkg.mod:make"
    And eps.groups == ["acezero.curator_modes"]

  @rule-R5
  Scenario: A mode's refusal reaches the caller unchanged
    Given mode = SimpleNamespace(validate=lambda config: (_ for _ in ()).throw(ValueError("tidy says no")))
    And monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points(FakeEntryPoint("tidy", mode)))
    And .ace/config.yaml is "curator_mode: tidy\n"
    When ProjectConfig.load(tmp_path) raises ValueError
    Then str(raised.value) == "tidy says no"

  @rule-R4 @rule-R5 @rule-R6
  Scenario: Core no longer checks the dream engine itself
    Given monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points(FakeEntryPoint("dream", object())))
    And .ace/config.yaml is "curator_mode: dream\n"
    Then ProjectConfig.load(tmp_path).dream_engine == ""
    And with .ace/config.yaml "curator_mode: standard\ndream_engine: nonsense\n", ProjectConfig.load(tmp_path).dream_engine == "nonsense"
    And "requires dream_engine" not in inspect.getsource(config_module) and "UpliftProxyEngine" not in inspect.getsource(config_module) and '== "dream"' not in inspect.getsource(config_module)

  @rule-R5
  Scenario: Standard mode calls no mode's validate
    Given seen = []
    And monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points(FakeEntryPoint("tidy", SimpleNamespace(validate=lambda config: seen.append(config)))))
    And .ace/config.yaml is "curator_mode: standard\n"
    When config = ProjectConfig.load(tmp_path)
    Then config.curator_mode == "standard" and seen == []
