# Issue #118 step 6. Build in two passes, so each build keeps its guard
# tests passing:
#   Pass 1, the batch path's post-build checks as a list ([R1], [R2]):
#   ace tdd --feature features/post_build_checks.feature
#     --impl acezero/contracts/module_tdd_builder.py
#     --test tests/test_post_build_checks.py
#     --scenario "The two post-build checks are a list of functions"
#     --scenario "Each check returns what its helper returns"
#     --scenario "Integration runs every listed check before the sandbox failures"
#     --scenario "A check added to the list is run"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 1 built 4 of 4 (2026-11-17, $0.08; 2 already satisfied). Review,
#   by hand: the #28 and #115 docstrings were cut to one line and a new
#   comment replaced validate_module's; both restored. A test lambda made
#   a def (ruff E731).
#   By hand before pass 2: the assembler doubles in
#   tests/test_project_builder.py (three `lambda t, s: ...`) take
#   `**kw` as tests/test_project_builder_existing_module.py's already do,
#   and tests/test_entry_module_wiring.py's two `calls == [{}]` become
#   `calls == [{"extra_tests": {}}]` (they fail until pass 2 lands).
#   Pass 2, ProjectBuilder.build as a thin loop ([R3]-[R5]):
#   ace tdd --feature features/post_build_checks.feature
#     --impl acezero/cli/project_builder.py
#     --test tests/test_project_builder_thin_loop.py
#     --scenario "build loops over the plan and delegates each module"
#     --scenario "A module is built, relinked and retried by one method"
#     --scenario "Assembly always receives the entry module's extra tests"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 2's first run (2026-11-17, $0.13) built 1 of 3: the testing
#   strategy said to reuse tests/test_project_builder.py's FakeArchitect,
#   which the sandbox cannot import (tests is not a package there), and
#   the structure scenario passed with _build_planned_module taking name,
#   relinked, retried and resume positionally plus an unasked
#   _record_module_outcome method. Discarded; the strategy now has the
#   doubles written in the test file, and the scenarios pin the method set
#   and the exact signature.
#   Pass 2's second run (2026-11-18, $0.12) built 2 of 3; the relink and
#   retry scenario failed (NameError on impl_path) and was rerun alone on
#   top ($0.03), which fixed the signature. Review, by hand: an unused
#   test_path left in build's loop (ruff F841) and a docstring for
#   _build_planned_module. build: complexity 24 -> 11, 152 -> 74 lines.
#
# Today (checked 2026-11-17 at an earlier commit):
#
# acezero/contracts/module_tdd_builder.py, ModuleTDDBuilder.
# _run_integration_tests(self, contract, module_code, dep_modules=None,
# known_project_modules=None, entry=False) -> tuple[dict[str, bool], list[str]]
# calls `passed, failures = validate_module(contract, module_code,
# extra_files=dep_modules, known_project_modules=known_project_modules)`,
# then inline: `failures = [*module_check_failures(module_code,
# entry=entry), *failures]` (#115, imported at the top as
# `from acezero.utils.module_checks import module_check_failures`), then
# `dup = _redeclared_upstream(module_code, _upstream_symbols(dep_modules))`
# and `if dup: failures = [*dup, *failures]` (#28). So the list is the
# redeclared-upstream messages, then module_check_failures' messages, then
# validate_module's. Each new check has been one more inline block here.
# _redeclared_upstream(module_code, upstream) and
# _upstream_symbols(dep_modules) are module-level functions of the same file.
#
# acezero/cli/project_builder.py, ProjectBuilder.build(self, plan,
# project_root, src_dir, test_dir, *, resume=False, stop_on_failure=True,
# session_id=None) -> ProjectBuildResult is 152 lines, complexity 24. Its
# loop body, per module in plan.build_order: blocked by a failed dependency
# (BLOCKED outcome, added to `failed`, continue); impl_path = src_dir /
# f"{name}.py", test_path = test_dir / f"test_{name}.py"; the --resume skip
# (#52: SKIPPED unless the last recorded status is FAILED, in which case
# both files are unlinked and it rebuilds); existing_code (#116: read once,
# None when the file is absent or the last build FAILED); one
# self._build_module(module, built_paths, impl_path, test_path, by_name,
# existing_code=existing_code); the undeclared-sibling relink (#30:
# _undeclared_sibling_deps, at most once, replacing by_name[name] with the
# widened module and rebuilding); the retry once on FAILED (#52); then the
# outcome is appended, BUILT/FAILED saved with save_module_status, BUILT
# added to built_paths, FAILED added to `failed` and, with stop_on_failure,
# the loop stops. After the loop: BLOCKED outcomes for the modules not
# attempted; assembly when any module is BUILT or SKIPPED and none FAILED,
# where `extra_tests = entry_extra_tests(self._entry, src_dir)` is passed
# as `**({"extra_tests": extra_tests} if extra_tests else {})` -- only
# when set, so that assembler doubles taking (test_dir, src_dir) still
# work (#118's "passed only when set" smell); then
# _persist_dependency_graph when any code, and _emit.
#
# acezero/contracts/module_tdd_builder.py:
#   [R1] Pass 1. Two module-level functions, each with the signature
#        (module_code: str, *, dep_modules: dict[str, str] | None,
#        entry: bool) -> list[str]:
#        _redeclared_upstream_check returns
#        _redeclared_upstream(module_code, _upstream_symbols(dep_modules)),
#        calling the two existing functions of this file (not copies);
#        _module_shape_check returns module_check_failures(module_code,
#        entry=entry), the function imported from acezero.utils.module_checks
#        (not a copy). The #28 and #115 comments that explain each check
#        become their docstrings. A module-level tuple
#        POST_BUILD_CHECKS = (_redeclared_upstream_check, _module_shape_check)
#        follows them, in that order.
#   [R2] Pass 1. _run_integration_tests keeps its signature and return value.
#        After validate_module it builds
#        failures = [every message of check(module_code,
#        dep_modules=dep_modules, entry=entry) for check in
#        POST_BUILD_CHECKS, in list order] + validate_module's failures,
#        which is the same list, in the same order, as today. It reads the
#        module's POST_BUILD_CHECKS when it runs, so a check added to the
#        tuple is run with no other change. The inline module_check_failures
#        call and the `dup` block are gone; the rest of the method (logging,
#        the per-test results) is unchanged, and nothing else in
#        module_tdd_builder.py changes.
#
# acezero/cli/project_builder.py:
#   [R3] Pass 2. A new method
#        _build_planned_module(self, module: ModuleSpec,
#        by_name: dict[str, ModuleSpec], built_paths: list[Path],
#        module_status: dict[str, str], src_dir: Path, test_dir: Path, *,
#        resume: bool) -> ModuleOutcome
#        holds the loop body from impl_path to the retry, moved as it is,
#        with its #52, #116, #30 and retry comments: it returns
#        ModuleOutcome(name, ModuleStatus.SKIPPED) for a --resume skip, and
#        otherwise the outcome after the relink (at most once) and the retry
#        (at most once), each calling self._build_module as today. The
#        `relinked` and `retried` sets go: each module is built by one call,
#        so "at most once" holds within that call. The relink still replaces
#        by_name[name] in the dict passed in.
#   [R4] Pass 2. A new method
#        _run_project_assembly(self, result: ProjectBuildResult,
#        src_dir: Path, test_dir: Path) -> None
#        runs assembly when any outcome is BUILT or SKIPPED and none is
#        FAILED, as `passed, failures = self._assemble(test_dir, src_dir,
#        extra_tests=entry_extra_tests(self._entry, src_dir))` -- always
#        passed, {} when there is no entry module -- and sets
#        result.assembly_passed and result.assembly_failures. The #115
#        comment keeps its first sentence; the "passed only when set"
#        sentences go.
#   [R5] Pass 2. build keeps its signature, setup and results. Its loop
#        handles the blocked check, calls self._build_planned_module, then
#        appends the outcome, saves BUILT/FAILED status, adds the module's
#        impl_path to built_paths when the outcome is BUILT or SKIPPED, and
#        handles FAILED and stop_on_failure as today. After the loop: the
#        not-attempted BLOCKED outcomes, ProjectBuildResult,
#        self._run_project_assembly(result, src_dir, test_dir), then
#        _persist_dependency_graph when any code, and _emit. build's body
#        has at most 10 ast.If, ast.For, ast.While and ast.IfExp nodes in
#        all, and no ast.Try.
#
# Not in scope: ModuleTDDBuilder.build_module's own loop (complexity 21),
# the iterative path, splitting cmd_project and _run_tdd_build (step 7),
# arch_metrics in CI (step 8).
#
# Testing strategy: tests/test_post_build_checks.py constructs
# ModuleTDDBuilder(llm_client=SimpleNamespace(model="x")) as
# tests/test_module_tdd_builder_repair.py does, patches
# acezero.contracts.module_tdd_builder.validate_module with
# unittest.mock.patch to return a fixed (passed, failures), and uses a
# ModuleContract with no integration tests. Source shapes are checked with
# ast over the file's text. tests/test_project_builder_thin_loop.py
# imports nothing from tests/ (the sandbox cannot import it) and defines
# its own doubles: an architect whose
# generate_module_contract(*, requirement, context=None, contract_yaml=None,
# existing_code=None) returns SimpleNamespace(success=True,
# contract=ModuleContract(id=f"{name}-1", name=name, description=...,
# shared_state="", functions=[FunctionSpec(f"{name}_fn", "() -> int",
# "does a thing")], integration_tests=[], complexity=1), error=None) for
# name = requirement.split()[1] (ModuleSpec descriptions are "the <name>
# module"; ModuleContract and FunctionSpec from
# acezero.contracts.module_architect), and a builder whose
# build_module(contract, dep_modules=None, known_project_modules=None, **kw)
# counts calls per contract.name and returns SimpleNamespace(success=...,
# module_code=f"def {contract.name}_fn():\n    return 1\n",
# total_cycles=1, error=None or "boom"), with
# ProjectBuilder(ProjectOptions(llm_client=object(), ...), architect_factory=...,
# builder_factory=..., assembler=...) and plans built from ModuleSpec and
# ProjectPlan. No LLM, no sandbox. tests/test_project_builder.py's and
# tests/test_project_builder_existing_module.py's tests pin that build's
# behaviour is unchanged.

Feature: The post-build checks are a list, and ace project's build is a thin loop
  As the maintainer splitting ProjectBuilder
  I want each post-build check to be one entry in a list, and build to delegate each module
  So that a new check is one function, not one more inline branch

  @rule-R1
  Scenario: The two post-build checks are a list of functions
    Given acezero/contracts/module_tdd_builder.py is parsed with ast
    Then module_tdd_builder.POST_BUILD_CHECKS is (module_tdd_builder._redeclared_upstream_check, module_tdd_builder._module_shape_check)
    And each of the two has parameters module_code, then keyword-only dep_modules and entry
    And _redeclared_upstream_check's body calls the names _redeclared_upstream and _upstream_symbols, and _module_shape_check's body calls module_check_failures
    And the file defines no function named module_check_failures, and module_tdd_builder.module_check_failures is acezero.utils.module_checks.module_check_failures

  @rule-R1
  Scenario: Each check returns what its helper returns
    Given dep_modules {"base": "def helper():\n    return 1\n"} and module_code "def helper():\n    return 2\n"
    Then _redeclared_upstream_check(module_code, dep_modules=dep_modules, entry=False) == _redeclared_upstream(module_code, _upstream_symbols(dep_modules)), a list of one message naming helper and base
    And _redeclared_upstream_check(module_code, dep_modules=None, entry=False) == []
    And _module_shape_check("def f():\n    return missing_name\n", dep_modules=None, entry=False) == module_check_failures("def f():\n    return missing_name\n", entry=False), a list of one message naming missing_name
    And _module_shape_check("def f():\n    return 1\n", dep_modules=None, entry=True) == module_check_failures("def f():\n    return 1\n", entry=True), which reports the missing main block

  @rule-R2
  Scenario: Integration runs every listed check before the sandbox failures
    Given validate_module is patched to return (False, ["sandbox: 1 failed"])
    And module_code "def helper():\n    return missing_name\n" with dep_modules {"base": "def helper():\n    return 1\n"}
    When builder._run_integration_tests(contract, module_code, dep_modules=dep_modules, entry=False) runs
    Then its failures are the _redeclared_upstream_check messages, then the _module_shape_check messages, then "sandbox: 1 failed"
    And validate_module was called once with (contract, module_code, extra_files=dep_modules, known_project_modules=None)

  @rule-R2
  Scenario: A check added to the list is run
    Given validate_module is patched to return (True, [])
    And module_tdd_builder.POST_BUILD_CHECKS is patched to (a function returning ["extra check"],)
    When builder._run_integration_tests(contract, "def f():\n    return 1\n") runs
    Then its failures are ["extra check"]
    And with POST_BUILD_CHECKS patched to () the failures are []

  @rule-R3
  Scenario: A module is built, relinked and retried by one method
    Given a plan with modules core and app, app depending on core, and a builder double whose first build of app fails and second succeeds
    When ProjectBuilder.build runs with stop_on_failure=True
    Then both outcomes are BUILT, and the builder double built app twice
    And inspect.signature(ProjectBuilder._build_planned_module) has exactly the parameters self, module, by_name, built_paths, module_status, src_dir, test_dir (positional or keyword, no defaults) and resume (keyword-only, no default)
    And with resume=True on a second build, both outcomes are SKIPPED and the builder double is not called again

  @rule-R4
  Scenario: Assembly always receives the entry module's extra tests
    Given an assembler double assembler(test_dir, src_dir, *, extra_tests) that records extra_tests
    When a plan with modules core and cli is built with entry "" and then with entry "cli"
    Then the recorded extra_tests are {} for the first build and {ENTRY_SMOKE_TEST: entry_smoke_test("cli")} for the second (ENTRY_SMOKE_TEST and entry_smoke_test from acezero.cli.project_assembly)
    And a build where the builder double fails core twice records no assembler call
    And the assertions compare only the recorded extra_tests dicts and the outcome statuses

  @rule-R5
  Scenario: build loops over the plan and delegates each module
    Given acezero/cli/project_builder.py is parsed with ast
    Then ProjectBuilder's methods are exactly __init__, _default_architect, _default_builder, _default_iterative_runner, build, _build_planned_module, _run_project_assembly, _build_module, _persist_dependency_graph and _emit
    And ProjectBuilder.build's body calls self._build_planned_module once and self._run_project_assembly once
    And it has at most 10 ast.If, ast.For, ast.While and ast.IfExp nodes in all, and no ast.Try
    And the file contains no "if extra_tests else {}"
