# Issue #116, part 1. Build in two passes:
#   Pass 1, the architect prompt ([R1]-[R3]):
#   ace tdd --feature features/extend_existing_module.feature
#     --impl acezero/contracts/module_architect.py
#     --test tests/test_module_architect_existing_code.py
#     --scenario "The existing source reaches the plain prompt"
#     --scenario "The existing source reaches the context-aware prompt"
#     --scenario "Without existing source the prompt is unchanged"
#     --scenario "Source with braces survives"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 1 built 4 of 4 (2026-11-15, $0.06; 2 already satisfied), but GREEN
#   shortened the block: no opening sentence and no command-line clause,
#   which the scenarios' substring checks missed. Restored by hand as
#   EXISTING_MODULE_BLOCK, with a test of the whole block.
#   Pass 2, ProjectBuilder ([R4]-[R6]):
#   ace tdd --feature features/extend_existing_module.feature
#     --impl acezero/cli/project_builder.py
#     --test tests/test_project_builder_existing_module.py
#     --scenario "An existing module's source goes to its architect"
#     --scenario "A new module gets no existing source"
#     --scenario "A retry still sees the source from before the build"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 2's first run failed 3 of 3 (RED imported tests.test_project_builder,
#   which the sandbox lacks; see #114); after the spec said so, 3 of 3
#   built (2026-11-15, $0.07). Review, by hand: existing_code defaults to
#   None in _build_module, and a module whose last recorded build failed
#   gets no existing source (its file is a failed attempt; test added).
#
# When `ace project` builds a module that already exists, the module is
# extended, not replaced: its architect sees its current source.
#
# Today (checked 2026-11-15): a follow-up spec run through `ace project`
# replans the project. ProjectArchitect sees a structure-only repo map
# (#101) and reuses the existing module names, but ProjectBuilder then
# rebuilds each module from a new contract. ModuleArchitect sees only the
# requirement and a CodebaseContext of modules built earlier in the same
# run (_context_from_built), never the module's own current file, and the
# build overwrites it. On a benchmark task (2026-11-15) the
# checkpoint 2 rebuild of the entry module replaced checkpoint 1's four
# command-line options with seven different ones, and 46 of 50 hidden tests
# failed with argparse usage errors.
#
# Pass 1, ModuleArchitect.generate_module_contract in
# acezero/contracts/module_architect.py gains a keyword argument
# `existing_code: str | None = None`. Tests stub the LLM as
# tests/test_module_architect_contract_yaml.py does: a MagicMock whose
# generate returns {"content": <module JSON>} (copy its _VALID_JSON and
# _architect()), and read the prompt from llm.generate.call_args[0][0].
#
# Pass 2, ProjectBuilder in acezero/cli/project_builder.py passes it.
# Tests use the doubles of tests/test_project_builder.py, defined again in
# the new test file: never import from tests.test_project_builder (ace
# tdd's sandbox does not have that file; pass 2's first run failed all 3
# scenarios on that import). Define FakeBuilder, _plan and the dirs
# fixture there, and an architect double like its
# FakeArchitect whose generate_module_contract also accepts
# existing_code=None and records it per module. ProjectBuilder(
# llm_client=object(), architect_factory=lambda: architect,
# builder_factory=lambda: builder, assembler=lambda t, s, **kw: (True, [])).
# A builder double that fails a module once returns
# SimpleNamespace(success=False, module_code="FAILED ATTEMPT\n",
# total_cycles=1, error="boom") the first time and the FakeBuilder result
# after; ProjectBuilder writes module_code to the module's file either way.
#
# Rules:
#   [R1] When existing_code is a non-empty string, the prompt the LLM gets
#        (with or without a context) contains this block, with the source
#        copied exactly between the fences:
#          ## EXISTING MODULE — extend it, do not replace it
#
#          This module already exists; its current source is below. Your
#          `functions` list must keep every public function and class it
#          defines (names not starting with _), with the same names and
#          signatures, and the generated code must keep its command-line
#          options and output formats, unless the REQUIREMENT changes them.
#          Add what the REQUIREMENT needs.
#
#          ```python
#          <existing_code>
#          ```
#   [R2] With existing_code None or "", the prompt has no such block and is
#        exactly what it is today.
#   [R3] Source containing { } and format fields such as {name} reaches
#        the prompt unchanged, and the call still succeeds.
#   [R4] ProjectBuilder.build reads a planned module's file
#        (<src_dir>/<name>.py) before building it, and when the file exists
#        passes its text as existing_code= to generate_module_contract.
#   [R5] A module with no file gets no existing_code keyword at all, so
#        architect doubles without the keyword keep working.
#   [R6] The source is read once per module, before its first build
#        attempt. The retry after a failure (and the rebuild after an
#        undeclared sibling dependency) passes that same source, not the
#        file the failed attempt wrote.

Feature: ace project extends existing modules instead of replacing them
  As a developer running ace project with a follow-up spec on an existing project
  I want each existing module's architect to see the module's current source
  So that a rebuild keeps the module's interface and behaviour unless the spec changes them

  @rule-R1
  Scenario: The existing source reaches the plain prompt
    Given a ModuleArchitect whose LLM returns a valid module contract
    When generate_module_contract("build the observation module", existing_code="def observe(x):\n    return x\n") runs
    Then the prompt contains "## EXISTING MODULE — extend it, do not replace it"
    And the prompt contains "keep every public function and class it defines (names not starting with _), with the same names and"
    And the prompt contains "```python\ndef observe(x):\n    return x\n\n```"
    And the result's success is True

  @rule-R1
  Scenario: The existing source reaches the context-aware prompt
    Given a ModuleArchitect whose LLM returns a valid module contract
    When generate_module_contract("build the observation module", context=CodebaseContext(existing_functions=[]), existing_code="def observe(x):\n    return x\n") runs
    Then the prompt contains "## EXISTING MODULE — extend it, do not replace it"
    And the prompt contains "def observe(x):\n    return x\n"

  @rule-R2
  Scenario: Without existing source the prompt is unchanged
    Given two ModuleArchitects whose LLMs return a valid module contract
    When one runs generate_module_contract("build the observation module") and the other runs it with existing_code=""
    Then neither prompt contains "EXISTING MODULE"
    And the two prompts are equal
    And with existing_code=None the prompt equals them too

  @rule-R3
  Scenario: Source with braces survives
    Given a ModuleArchitect whose LLM returns a valid module contract
    When generate_module_contract("build the observation module", existing_code="TEMPLATE = '{name}: {{x}}'\nCOUNTS: dict[str, int] = {}\n") runs
    Then the result's success is True
    And the prompt contains "TEMPLATE = '{name}: {{x}}'\nCOUNTS: dict[str, int] = {}\n"

  @rule-R4
  Scenario: An existing module's source goes to its architect
    Given a project whose src dir already holds cli.py with the text "def cli_fn():\n    return 'v1'\n"
    And a plan with one module, cli
    When ProjectBuilder builds the plan
    Then the architect got existing_code "def cli_fn():\n    return 'v1'\n" for cli

  @rule-R5
  Scenario: A new module gets no existing source
    Given a project whose src dir already holds core.py with the text "def core_fn():\n    return 1\n"
    And a plan with two modules, core and web (web depends on core)
    And an architect double that records the keyword arguments of each call by module name
    When ProjectBuilder builds the plan
    Then the call for core had existing_code "def core_fn():\n    return 1\n"
    And the call for web had no existing_code keyword
    And both modules are built

  @rule-R6
  Scenario: A retry still sees the source from before the build
    Given a project whose src dir already holds cli.py with the text "def cli_fn():\n    return 'v1'\n"
    And a plan with one module, cli
    And a builder double that fails cli once, writing "FAILED ATTEMPT\n", then builds it
    When ProjectBuilder builds the plan
    Then the architect was called twice for cli
    And both calls got existing_code "def cli_fn():\n    return 'v1'\n"
