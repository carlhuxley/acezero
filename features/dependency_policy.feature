# Issue #111. Pass 1 built 6 of 6 for module_architect.py. First runs
# (2026-11-14): "The architect prompts name the allowed packages" built;
# "With no allowed packages the architect prompts are unchanged" and "A
# reply with no JSON still fails" were already satisfied; the three [R6]
# scenarios failed on ACE bugs (#113: ambiguous patches, whole-file
# fallback). Rerun after #113 (2026-11-14): 3 of 3, 2 GREEN attempts,
# $0.06. Review: a generated test wrote an integration test's assertion
# as an assert statement, and GREEN made check_contract_consistency accept
# that; reverted by hand and the test fixed, since render_integration_tests
# emits `assert {assertion}`, so assertion is a bare expression.
#
# Pass 2 (2026-11-14, $0.70): 7 of 12 (4 built, 3 already satisfied); the
# code for all 12 landed, but 5 scenarios failed on test doubles of the
# wrong shape (a worker of None or with llm_client=object(); a
# SimpleNamespace or object() where a config or LLM client was needed) and
# on patches to the pod whose SEARCH text did not exist. Review reverted a
# guard GREEN added to PythonLanguagePod.__init__ so a bare llm_client
# would pass, moved factory.py's PythonLanguagePod import back inside
# build_agent, and fixed the two tests that relied on them. Tests for the
# rest build their doubles as these existing tests do:
#   - Rule R2 scenarios: PythonLanguagePod(worker, tmp_path, MagicMock(), import_allow=...)
#        with worker = MagicMock() and worker.llm_client = MagicMock(), as
#        make_pod in tests/test_python_language_pod.py does (__init__ wraps
#        worker.llm_client.generate); the filter is pod._import_filter.
#   - Rule R3 scenarios: ProjectBuilder(llm_client=MagicMock(), import_allow=...), then, as
#        TestDefaultIterativeRunnerCGR3Wiring in tests/test_project_builder.py
#        does, pb._project_root = tmp_path and runner, _ =
#        pb._default_iterative_runner(tmp_path / "src", tmp_path / "tests");
#        the filter is runner._pod._import_filter.
#   - Rule R7 scenarios: cmd_project as
#        test_diff_editing_flag_forwarded_to_project_builder in
#        tests/test_cli_project.py runs it (its structured_project,
#        _patch_deps and _args), with .ace/config.yaml written in the
#        project root; the kwargs come from ProjectBuilderClass.call_args.
# Rerun of those 5 (2026-11-15, $0.15): 4 already satisfied, their tests
# kept. "ace project passes both settings from the project config" failed
# 3 times: its test reached podman, which ace tdd's sandbox lacks. Its test
# was written by hand in tests/test_cli_project.py
# (test_project_config_dependency_settings_forwarded_to_project_builder)
# and fails without the cmd_project wiring. All 18 scenarios are covered.
#
# Build in two passes with --scenario (or
# --skip-passed on the second), since the rules span six files:
#
#   Pass 1, [R4]-[R6] (the batch path), its five scenarios only:
#   ace tdd --feature features/dependency_policy.feature
#     --impl acezero/contracts/module_architect.py
#     --scenario "With no allowed packages the architect prompts are unchanged"
#     --scenario "The architect prompts name the allowed packages"
#     --scenario "A test importing a third-party package is still rejected by default"
#     --scenario "An allowed package may be imported in integration tests"
#     --scenario "The architect accepts a contract that imports an allowed package without re-asking"
#     --scenario "A reply with no JSON still fails"
#     --model openrouter/openai/gpt-6-luna-pro
#
#   Pass 2, [R1]-[R3] and [R7] (config, the pod and the wiring):
#   ace tdd --feature features/dependency_policy.feature --skip-passed
#     --impl acezero/cli/config.py
#     --edit acezero/agents/python_language_pod.py
#     --edit acezero/cli/factory.py
#     --edit acezero/cli/project_builder.py
#     --edit acezero/cli/main.py
#     --model openrouter/openai/gpt-6-luna-pro
#
# Amended 2026-11-14 after pass 1 (5 of 5 passed): its test stubs returned
# a SimpleNamespace holding YAML, and to pass them the build added a YAML
# fallback to _parse_module and object-or-dict handling of the reply,
# neither asked for. Rule R8 and "A reply with no JSON still fails" pin
# both out; the stub shape is now stated. Pass 1 was discarded and rerun.
#
# Amended again 2026-11-14 after that rerun (0 of 5 built, 3 failed, then
# stopped): every GREEN attempt rewrote large parts of module_architect.py,
# broke the triple-quoted prompt templates ("unterminated triple-quoted
# string literal") and often dropped the change itself. Causes in this
# spec: rule R5 pointed at the templates and said they go through
# str.format, which invited editing them; and rule R8 was numbered R6a,
# which rule_coverage doesn't parse (R + digits only), so its text never
# reached GREEN. R5 now gives only the prompt sent and keeps the
# constants as they are.
#
# Let a project opt out of ACE's two hard-coded dependency rules, one per
# build path, from .ace/config.yaml. With neither new setting, every rule,
# prompt and message stays exactly as it is today.
#
# Today (checked 2026-11-14):
# - Iterative path (a .feature file or parsed contract -> IterativeTDDRunner
#   -> PythonLanguagePod): the pod checks every candidate with one
#   module-level `_import_filter = ImportFilter()`
#   (acezero/agents/python_language_pod.py:35), used at four call sites.
#   Its DEFAULT_BLOCKLIST is os, subprocess, socket, sys, shutil, ctypes;
#   os is allowed for SAFE_OS_ATTRS only. A new file can't use
#   subprocess at all.
# - Batch path (`ace project` with a free-text spec -> ModuleArchitect ->
#   ModuleTDDBuilder): no ImportFilter, but MODULE_ARCHITECT_PROMPT says
#   "Use only the Python standard library (json, pathlib, collections, ...)."
#   and MODULE_ARCHITECT_CONTEXT_PROMPT says "Use ONLY the Python standard
#   library otherwise -- there is NO database and\n   NO framework".
#   check_contract_consistency rejects any integration test that imports a
#   module outside this module, an already-built one, or the stdlib.
#   ModuleTDDBuilder already installs third-party packages the built code
#   imports into its sandbox (#53), so nothing else blocks them.
# - Real failure: running ACEZero through a coding benchmark, a spec that
#   reads YAML made ace project hand-roll a YAML parser. It passed ACE's
#   own tests and failed every benchmark test at startup, because the
#   tests that model wrote fed it only the YAML its parser could read.
#
# The filter is advisory: the sandbox container is the security boundary
# (ImportFilter.check's docstring). These settings are opt-in per project.
#
# acezero/cli/config.py, ProjectConfig:
#   [R1] Two new fields after sandbox_packages, read by ProjectConfig.load
#        from .ace/config.yaml with _str_list:
#          import_allow: list[str] = []      (key `import_allow`)
#          allowed_packages: list[str] = []  (key `allowed_packages`)
#        import_allow names modules to take off ImportFilter's blocklist.
#        Each entry must be in acezero.agents.import_filter.DEFAULT_BLOCKLIST;
#        otherwise load raises ValueError(
#          f"import_allow: {name!r} is not in the import blocklist "
#          f"({', '.join(sorted(DEFAULT_BLOCKLIST))})")
#        for the first entry that isn't.
#        allowed_packages names third-party packages by their top-level
#        import name (yaml for PyYAML). Each entry must satisfy
#        str.isidentifier(); otherwise load raises ValueError(
#          f"allowed_packages: {name!r} is not an import name")
#        for the first entry that doesn't.
#
# acezero/agents/python_language_pod.py, PythonLanguagePod:
#   [R2] __init__ gains a keyword-only `import_allow: Iterable[str] = ()`
#        and sets self._import_filter = ImportFilter(
#          blocklist=DEFAULT_BLOCKLIST - frozenset(import_allow)).
#        All four `_import_filter.check(...)` calls in this module use
#        self._import_filter, with the same arguments, and the module-level
#        _import_filter is removed. acezero/agents/simulation_pod.py keeps
#        its own module-level filter unchanged.
#
# acezero/cli/factory.py and acezero/cli/project_builder.py (the iterative path):
#   [R3] build_agent's PythonLanguagePod(...) call passes
#        import_allow=tuple(config.import_allow). ProjectBuilder.__init__
#        gains keyword-only `import_allow: Iterable[str] = ()` and
#        `allowed_packages: Iterable[str] = ()`, stored as tuples;
#        _default_iterative_runner's PythonLanguagePod(...) call passes
#        import_allow=self._import_allow.
#
# acezero/contracts/module_architect.py (the batch path):
#   [R4] ModuleArchitect.__init__ gains keyword-only
#        `allowed_packages: Iterable[str] = ()`, stored as a tuple sorted
#        and de-duplicated.
#   [R5] The prompt generate_module_contract sends to the LLM names the
#        allowed packages. With none, it is exactly the prompt sent today.
#        With allowed packages P (sorted, joined with ", "):
#        - without context, where today's prompt has the line
#          "Use only the Python standard library (json, pathlib, collections, ...).",
#          the prompt sent has "Use only the Python standard library (json,
#          pathlib, collections, ...) and these third-party packages: P."
#          (one line);
#        - with context, where today's prompt has "3. Use ONLY the Python
#          standard library otherwise -- there is NO database and" followed by
#          a line break and "NO framework", the prompt sent has "3. Use ONLY
#          the Python standard library and these third-party packages
#          otherwise: P -- there is NO database and NO framework" (one line).
#        The module constants MODULE_ARCHITECT_PROMPT and
#        MODULE_ARCHITECT_CONTEXT_PROMPT keep their current values.
#   [R6] check_contract_consistency(contract, context=None,
#        allowed_packages=()) accepts `import X`, `import X.y` and
#        `from X... import ...` in integration tests when X (the top-level
#        name) is in allowed_packages, as it accepts stdlib modules. Every
#        other check and every problem message is unchanged.
#        generate_module_contract passes self._allowed_packages to both of
#        its check_contract_consistency calls.
#   [R8] Nothing else in module_architect.py changes. generate_module_contract
#        reads result["content"] from the dict LLMClient.generate returns, and
#        _parse_module accepts JSON only: a reply with no JSON still fails
#        with error "No JSON found in response". Tests stub the LLM as
#        tests/test_module_architect_contract_yaml.py does: llm.generate
#        returns {"content": <a JSON contract>}, never an object or YAML.
#
# acezero/cli/project_builder.py and acezero/cli/main.py (wiring the batch path):
#   [R7] _default_architect passes allowed_packages=self._allowed_packages
#        to ModuleArchitect. cmd_project's ProjectBuilder(...) call passes
#        import_allow=config.import_allow and
#        allowed_packages=config.allowed_packages.
#
# Not in scope: installing packages (ModuleTDDBuilder already does, #53;
# the iterative pod's sandbox_packages is separate), the simulation pod's
# filter, and the ace tdd prompts, which have no stdlib-only rule.

Feature: A project can allow blocked imports and third-party packages
  As someone building a project whose spec needs subprocess or a package like PyYAML
  I want .ace/config.yaml to relax ACE's dependency rules for that project
  So that ACE uses the right library instead of hand-rolling one that only passes its own tests

  @rule-R1
  Scenario: A project without the new settings keeps today's dependency rules
    Given a project whose .ace/config.yaml sets neither import_allow nor allowed_packages
    When ProjectConfig.load reads it
    Then import_allow is [] and allowed_packages is []

  @rule-R1
  Scenario: Both settings are read from the project config
    Given a project whose .ace/config.yaml sets import_allow to [os, subprocess] and allowed_packages to [yaml]
    When ProjectConfig.load reads it
    Then import_allow is ["os", "subprocess"] and allowed_packages is ["yaml"]

  @rule-R1
  Scenario: import_allow rejects a module that isn't blocked
    Given a project whose .ace/config.yaml sets import_allow to [subprocess, requests]
    When ProjectConfig.load reads it
    Then it raises ValueError "import_allow: 'requests' is not in the import blocklist (ctypes, os, shutil, socket, subprocess, sys)"

  @rule-R1
  Scenario: allowed_packages rejects something that isn't an import name
    Given a project whose .ace/config.yaml sets allowed_packages to [python-dateutil]
    When ProjectConfig.load reads it
    Then it raises ValueError "allowed_packages: 'python-dateutil' is not an import name"

  @rule-R2
  Scenario: A pod with no import_allow blocks what it blocks today
    Given a PythonLanguagePod built without import_allow
    When its import filter checks "import subprocess\nsubprocess.run(['ls'])\n"
    Then it raises ForbiddenImportError mentioning "subprocess"

  @rule-R2
  Scenario: A pod allows the modules named in import_allow and still blocks the rest
    Given a PythonLanguagePod built with import_allow ("subprocess",)
    When its import filter checks "import subprocess\nsubprocess.run(['ls'])\n"
    Then it raises nothing
    And checking "import socket\n" still raises ForbiddenImportError mentioning "socket"

  @rule-R2
  Scenario: Allowing os lifts its safe-attribute limit
    Given a PythonLanguagePod built with import_allow ("os",)
    When its import filter checks "import os\nos.system('ls')\n"
    Then it raises nothing

  @rule-R2
  Scenario: Every candidate check in the pod uses the pod's own filter
    Given a PythonLanguagePod built with import_allow ("subprocess",)
    Then python_language_pod has no module-level _import_filter
    And every ImportFilter check in PythonLanguagePod goes through self._import_filter

  @rule-R3
  Scenario: ace tdd's pod gets the project's import_allow
    Given a ProjectConfig with import_allow ["subprocess"]
    When build_agent builds the pod
    Then the pod's import filter allows "import subprocess\n"

  @rule-R3
  Scenario: ace project's iterative pod gets the project's import_allow
    Given a ProjectBuilder built with import_allow ("subprocess",)
    When _default_iterative_runner builds its runner
    Then the runner's pod's import filter allows "import subprocess\n"

  @rule-R4 @rule-R5
  Scenario: With no allowed packages the architect prompts are unchanged
    Given a ModuleArchitect built without allowed_packages and a stub LLM that records prompts and returns {"content": a valid JSON contract}
    When generate_module_contract runs without context and then with context
    Then the first prompt contains "Use only the Python standard library (json, pathlib, collections, ...)."
    And the second prompt contains "3. Use ONLY the Python standard library otherwise -- there is NO database and"
    And neither prompt contains "third-party packages"

  @rule-R4 @rule-R5
  Scenario: The architect prompts name the allowed packages
    Given a ModuleArchitect built with allowed_packages ("yaml", "dateutil", "yaml") and a stub LLM that records prompts and returns {"content": a valid JSON contract}
    When generate_module_contract runs without context and then with context
    Then the first prompt contains "Use only the Python standard library (json, pathlib, collections, ...) and these third-party packages: dateutil, yaml."
    And the second prompt contains "3. Use ONLY the Python standard library and these third-party packages otherwise: dateutil, yaml -- there is NO database and NO framework"

  @rule-R6
  Scenario: A test importing a third-party package is still rejected by default
    Given a module contract one of whose integration tests has setup "import yaml"
    When check_contract_consistency checks it without allowed_packages
    Then it reports "imports 'yaml', which is not this module, an already-built dependency, or the stdlib"

  @rule-R6
  Scenario: An allowed package may be imported in integration tests
    Given a module contract whose integration tests import "import yaml", "import yaml.constructor" and "from yaml import safe_load", and one that imports "import requests"
    When check_contract_consistency checks it with allowed_packages ("yaml",)
    Then it reports exactly one problem, naming 'requests'

  @rule-R6
  Scenario: The architect accepts a contract that imports an allowed package without re-asking
    Given a ModuleArchitect built with allowed_packages ("yaml",)
    And a stub LLM returning {"content": a JSON contract with one function and an integration test whose setup is "import yaml" and whose assertion calls that function}
    When generate_module_contract runs
    Then it succeeds after one LLM call

  @rule-R8
  Scenario: A reply with no JSON still fails
    Given a ModuleArchitect built with allowed_packages ("yaml",)
    And a stub LLM returning {"content": "id: sample\nname: sample\nfunctions: []\n"}
    When generate_module_contract runs
    Then it fails with error "No JSON found in response"

  @rule-R7
  Scenario: ace project's architect gets the project's allowed packages
    Given a ProjectBuilder built with allowed_packages ("yaml",)
    When _default_architect builds the architect
    Then the architect's allowed packages are ("yaml",)

  @rule-R7
  Scenario: ace project passes both settings from the project config
    Given a project whose .ace/config.yaml sets import_allow to [subprocess] and allowed_packages to [yaml]
    When cmd_project builds its ProjectBuilder with a stub architect plan
    Then the ProjectBuilder gets import_allow ["subprocess"] and allowed_packages ["yaml"]
