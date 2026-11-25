# Issue #118, step 4b of splitting acezero/cli/project_builder.py (see
# the project builder's behaviour spec, rule "Iterative
# construction, scaffolding, and dependency context"). Build in two passes:
#   Pass 1, the new module ([R1]-[R6]):
#   ace tdd --feature features/iterative_module_build.feature
#     --impl acezero/cli/iterative_module_build.py
#     --test tests/test_iterative_module_build.py
#     --scenario "The module uses ACE's own helpers and defines nothing else"
#     --scenario "Each build starts from clean files"
#     --scenario "A feature file gives the runner its scenarios, text and paths"
#     --scenario "A module without a scaffold follows the diff-editing setting"
#     --scenario "A schema-driven module is scaffolded, patched and locked"
#     --scenario "A dependency's validated contract is imported by the scaffold"
#     --scenario "A schema-driven module without a feature file gets one from its contract"
#     --scenario "Built dependencies become the runner's dependency context"
#     --scenario "Outcomes report cycles, learned bullets and the first failure"
#     --scenario "The sandbox is stopped even when the run raises"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 1, first run (2026-11-16, 6 of 9, $0.23), discarded: GREEN
#   wrote its own scaffold_module (metadata and imports only),
#   extract_protected_shape (always None), GherkinFeatureBridge (a line
#   scanner), dep_import_lines and upstream_method_cheat_sheet in the new
#   module instead of importing ACE's, and the tests checked only fragments
#   ("from widget import Widget"), so they passed. It also passed
#   use_patch_mode=diff_editing for a scaffolded module (the scenario that
#   failed), counted result.iterations instead of len(result.cycles) in the
#   error, and gave diff_editing a default. Rule R8 and its scenario (built
#   first) now pin the imports and the module's own definitions; the
#   outcome scenario uses iterations 3 with one cycle so the two counts
#   differ. The module and its test were deleted and pass 1 rerun whole.
#   Pass 1, third run (2026-11-17, after the RED-gate and failed-build lint
#   fixes an earlier commit / an earlier commit): 9 of 10, $0.18, ACE's helpers imported. Review:
#   GREEN rewrote dependency_context's two block texts (dropped "import what
#   you need, do NOT reimplement..." and the ```python fences) and added a
#   str to upstream_method_cheat_sheet's list (TypeError for any dependency
#   with a class; the R5 scenario's dependency had only a function); it
#   built only when result.success and result.complete, and skipped failing
#   cycles whose error is None when picking the first failure. Two scenarios
#   pin those exactly and were built against the kept module:
#   ace tdd --feature features/iterative_module_build.feature
#     --impl acezero/cli/iterative_module_build.py
#     --test tests/test_iterative_module_build.py
#     --scenario "A dependency with a class gives the exact context text"
#     --scenario "Only result.success decides the status, and the first failing cycle names the failure"
#     --model openrouter/openai/gpt-6-luna-pro
#   (Its exports are sets rather than lists; scaffold_module sorts them, so
#   the scaffold is the same; left.)
#   After pass 1, by hand (each passes before and after the wiring):
#   tests/test_project_builder.py imports dependency_context from
#   iterative_module_build instead of _render_dependency_context from
#   project_builder, and its two `seen_kwargs == {"use_patch_mode": X}`
#   asserts become `seen_kwargs["use_patch_mode"] is X` and
#   `seen_kwargs.get("protected_shape") is None`.
#   Pass 2, project_builder.py uses it ([R7]):
#   ace tdd --feature features/iterative_module_build.feature
#     --impl acezero/cli/project_builder.py
#     --test tests/test_iterative_module_build_wiring.py
#     --scenario "project_builder builds iterative modules through iterative_module_build"
#     --model openrouter/openai/gpt-6-luna-pro
#
# The iterative path of `ace project` (a module with a .feature file or a
# schema-validated contract: one Gherkin scenario per RED/GREEN/REFACTOR
# cycle through IterativeTDDRunner, issue #59) moves to its own module and
# takes step 4a's ModuleBuildRequest.
#
# Today (checked 2026-11-16 at an earlier commit): in acezero/cli/project_builder.py,
# ProjectBuilder._build_module routes a module with feature_path or
# parsed_contract to self._build_module_iterative(module, impl_path,
# test_path, by_name), which:
#   impl_path.unlink(missing_ok=True); test_path.unlink(missing_ok=True)
#   scaffold = self._try_scaffold_module(module, by_name)
#   if scaffold is not None: source, protected_shape = scaffold; impl_path.write_text(source)
#   else: protected_shape = None
#   src_dir, test_dir = impl_path.parent, test_path.parent
#   if module.feature_path is not None:
#       feature_text = module.feature_path.read_text(encoding="utf-8")
#       spec = GherkinFeatureBridge.parse(module.feature_path)
#   else:
#       spec, feature_text = synthesize_feature_from_contract(module.parsed_contract)
#   dep_context = _render_dependency_context(module, src_dir)
#   if scaffold is not None:
#       runner, orchestrator = self._make_iterative_runner(src_dir, test_dir,
#           use_patch_mode=True, protected_shape=protected_shape)
#   else:
#       runner, orchestrator = self._make_iterative_runner(src_dir, test_dir,
#           use_patch_mode=self._diff_editing)
#   try:
#       result = runner.run(requirement=spec.as_requirement(),
#           gherkin_context=feature_text, gherkin_scenarios=spec.scenarios,
#           test_file=test_path, impl_file=impl_path, dependency_context=dep_context)
#   finally:
#       orchestrator.stop()
#   learned = sum(len(c.learned_bullets or []) for c in result.cycles)
#   if not result.success: FAILED outcome (below); else
#   ModuleOutcome(module.name, ModuleStatus.BUILT, cycles=result.iterations,
#       learned=learned, strategy="iterative")
# The FAILED outcome is ModuleOutcome(module.name, ModuleStatus.FAILED,
# cycles=result.iterations, learned=learned, strategy="iterative", error=
#   f"iterative TDD did not complete all scenarios "
#   f"({len(result.cycles)}/{len(spec.scenarios)} cycles ran, "
#   f"complete={result.complete}); first failure: "
#   f"{failing[0] if failing else 'unknown'}")
# where failing = [c.error for c in result.cycles if not c.success].
# _try_scaffold_module(module, by_name) returns None when
# module.parsed_contract is None; otherwise, for each name in
# module.depends_on whose by_name entry exists and has a parsed_contract,
# dependency_exports[name] = [e.name for e in that parsed_contract.public_api],
# then source = scaffold_module(module.parsed_contract,
# dependency_exports=dependency_exports)
# (acezero.contracts.module_contract_scaffold) and it returns (source,
# extract_protected_shape(source)) (acezero.utils.ast_shape).
# _render_dependency_context(module, src_dir) is a module-level function at
# the end of project_builder.py; tests/test_project_builder.py imports it.
# Its body moves unchanged (rule R5). Imports used:
# acezero.agents.gherkin_feature_bridge.GherkinFeatureBridge,
# acezero.contracts.module_contract_features.synthesize_feature_from_contract,
# acezero.contracts.module_tdd_builder.dep_import_lines and
# upstream_method_cheat_sheet.
#
# acezero/cli/iterative_module_build.py (new) has exactly these public names:
#   build_iterative_module(request: ModuleBuildRequest, *, make_runner, diff_editing: bool) -> ModuleOutcome
#   dependency_context(module: ModuleSpec, src_dir: Path) -> str | None
# ModuleBuildRequest comes from acezero.cli.batch_module_build; ModuleOutcome
# and ModuleStatus from acezero.cli.project_results.
#
# Rules:
#   [R1] build_iterative_module first deletes request.impl_path and
#        request.test_path when they exist, then, for a schema-driven
#        module (request.module.parsed_contract is not None), writes the
#        scaffold (rule R3) to impl_path. A module without parsed_contract
#        has no file written before the run.
#   [R2] It calls make_runner(src_dir, test_dir, use_patch_mode=...,
#        protected_shape=...) once, src_dir and test_dir being impl_path's
#        and test_path's parents, both keywords always present:
#        use_patch_mode True and protected_shape the scaffold's
#        ProtectedShape for a scaffolded module; use_patch_mode=diff_editing
#        and protected_shape=None otherwise. make_runner returns
#        (runner, orchestrator).
#   [R3] The scaffold is _try_scaffold_module's, moved unchanged as a
#        private function taking (module, by_name) where by_name is
#        request.by_name: dependency_exports from each dependency in
#        by_name whose parsed_contract is set (others skipped, not an
#        error), scaffold_module(...), extract_protected_shape(source).
#   [R4] With module.feature_path set, the feature text is that file read
#        as UTF-8 and the scenarios come from
#        GherkinFeatureBridge.parse(feature_path); otherwise both come from
#        synthesize_feature_from_contract(module.parsed_contract), which
#        returns (spec, text). It calls runner.run once with exactly
#        requirement=spec.as_requirement(), gherkin_context=<text>,
#        gherkin_scenarios=spec.scenarios, test_file=request.test_path,
#        impl_file=request.impl_path and
#        dependency_context=dependency_context(module, src_dir), then
#        orchestrator.stop(), which runs even when runner.run raises (the
#        exception then propagates).
#   [R5] dependency_context(module, src_dir) is _render_dependency_context
#        moved unchanged: None when no dependency of module has
#        src_dir/<dep>.py, or when dep_import_lines of their sources is
#        empty; otherwise the "Already-built sibling modules" block with
#        the import lines and, when upstream_method_cheat_sheet gives any,
#        the "These imported classes' own methods" block, joined by a
#        blank line. Its docstring and the two blocks' text are kept as
#        they are.
#   [R6] learned is the total of len(c.learned_bullets or []) over
#        result.cycles. A successful result gives ModuleOutcome(name,
#        ModuleStatus.BUILT, cycles=result.iterations, learned=learned,
#        strategy="iterative"); an unsuccessful one the FAILED outcome
#        above, with its error text exactly as today.
#        request.built_paths, existing_code and entry are not used by this
#        path (as today).
#   [R7] acezero/cli/project_builder.py no longer defines
#        _build_module_iterative, _try_scaffold_module or
#        _render_dependency_context. ProjectBuilder._build_module keeps its
#        signature; it builds the ModuleBuildRequest (as in step 4a) before
#        routing, and for a module with feature_path or parsed_contract
#        returns build_iterative_module(request,
#        make_runner=self._make_iterative_runner,
#        diff_editing=self._diff_editing), importing it with
#        "from acezero.cli.iterative_module_build import build_iterative_module".
#        The batch path and everything else in project_builder.py stay as
#        they are.
#   [R8] iterative_module_build.py imports, at module level, and never
#        defines its own version of: GherkinFeatureBridge
#        (acezero.agents.gherkin_feature_bridge),
#        synthesize_feature_from_contract
#        (acezero.contracts.module_contract_features), scaffold_module
#        (acezero.contracts.module_contract_scaffold),
#        extract_protected_shape (acezero.utils.ast_shape), dep_import_lines
#        and upstream_method_cheat_sheet
#        (acezero.contracts.module_tdd_builder), ModuleBuildRequest
#        (acezero.cli.batch_module_build), ModuleOutcome and ModuleStatus
#        (acezero.cli.project_results). Its only top-level function and
#        class definitions are build_iterative_module, dependency_context
#        and _try_scaffold_module. build_iterative_module's signature is
#        exactly (request, *, make_runner, diff_editing), with no defaults.
#
# Not in scope: _default_iterative_runner (stays in ProjectBuilder),
# passing existing_code to the iterative path, and ProjectBuilder.build.
#
# Testing strategy, pass 1: tmp_path holds src/ and tests/ (create both).
# ModuleSpec and ContractDocument are the real ones; a schema-driven module
# is ModuleSpec(name, f"the {name} module", depends_on=..., feature_path=...,
# contract_yaml=y, parsed_contract=ContractDocument.from_yaml(y)) with y
#   module: widget
#   public_api:
#     - name: Widget
#       kind: frozen_dataclass
#       fields:
#         - name: size
#           type: int
# (ContractDocument from acezero.contracts.module_contract_schema). A
# feature file is written to tmp_path, two scenarios:
#   Feature: widget
#     Scenario: first behavior
#       Given a widget
#       When it is used
#       Then it works
#     Scenario: second behavior
#       Given a widget
#       When it is used twice
#       Then it still works
# Copy FakeIterativeRunner, FakeOrchestrator, _cycle and _iter_result from
# tests/test_project_builder.py (a runner whose run(**kwargs) records kwargs
# and returns SimpleNamespace(success, complete, iterations, cycles), each
# cycle SimpleNamespace(success, error, learned_bullets)). make_runner is a
# function recording (src_dir, test_dir, kwargs) and, at call time, the
# text of impl_path when it exists. Do not patch scaffold_module,
# GherkinFeatureBridge, synthesize_feature_from_contract or
# dependency_context's helpers; assert on their real output where needed
# ("class Widget:" in the scaffold). No LLM, no sandbox.
# Pass 2: tests/test_iterative_module_build_wiring.py checks [R7] by
# attribute absence, by patching
# acezero.cli.project_builder.build_iterative_module with a recorder and
# calling ProjectBuilder(llm_client=object(), iterative_runner_factory=f,
# diff_editing=True)._build_module(ModuleSpec("widget", "the widget
# module", feature_path=<a feature file>), [], src/"widget.py",
# tests/"test_widget.py", {}), and by the source text of project_builder.py.

Feature: ace project's iterative module build takes the same request
  As the maintainer splitting ProjectBuilder
  I want the iterative path in its own module, taking a ModuleBuildRequest
  So that both build paths share one interface and ProjectBuilder only routes

  @rule-R8
  Scenario: The module uses ACE's own helpers and defines nothing else
    Given acezero.cli.iterative_module_build is imported
    Then its GherkinFeatureBridge, synthesize_feature_from_contract, scaffold_module, extract_protected_shape, dep_import_lines, upstream_method_cheat_sheet, ModuleBuildRequest, ModuleOutcome and ModuleStatus are the very objects of the modules named in rule R8 (checked with `is`)
    And the top-level FunctionDef and ClassDef names in its source (ast) are exactly {"build_iterative_module", "dependency_context", "_try_scaffold_module"}
    And inspect.signature(build_iterative_module) is (request, *, make_runner, diff_editing) with no defaults

  @rule-R1
  Scenario: Each build starts from clean files
    Given src/widget.py "OLD = 1\n" and tests/test_widget.py "def test_old(): pass\n" left by an earlier attempt
    And a module "widget" with a feature file and no parsed_contract
    When build_iterative_module runs
    Then at make_runner time src/widget.py does not exist
    And after the run tests/test_widget.py does not exist (the runner double writes nothing)

  @rule-R4
  Scenario: A feature file gives the runner its scenarios, text and paths
    Given a module "widget" whose feature file has two scenarios
    When build_iterative_module runs
    Then runner.run was called once with test_file src's sibling tests/test_widget.py, impl_file src/widget.py, gherkin_context the feature file's text, two gherkin_scenarios named "first behavior" and "second behavior", dependency_context None, and a requirement containing "widget"
    And the keywords passed are exactly requirement, gherkin_context, gherkin_scenarios, test_file, impl_file and dependency_context

  @rule-R2
  Scenario: A module without a scaffold follows the diff-editing setting
    Given a module "widget" with a feature file and no parsed_contract
    When build_iterative_module runs with diff_editing False
    Then make_runner got src_dir src, test_dir tests and exactly {"use_patch_mode": False, "protected_shape": None}
    And with diff_editing True it got exactly {"use_patch_mode": True, "protected_shape": None}

  @rule-R1 @rule-R2 @rule-R3
  Scenario: A schema-driven module is scaffolded, patched and locked
    Given a schema-driven module "widget" with a feature file
    When build_iterative_module runs with diff_editing False
    Then at make_runner time src/widget.py holds the scaffold, containing "class Widget:" and "@dataclass(frozen=True)"
    And make_runner got use_patch_mode True and a protected_shape whose classes include "Widget"

  @rule-R3
  Scenario: A dependency's validated contract is imported by the scaffold
    Given a schema-driven widget built earlier and a schema-driven "gadget" depending on widget, whose contract is
      """
      module: gadget
      depends_on: [widget]
      public_api:
        - name: Gadget
          kind: concrete_class
          constructor:
            params:
              - name: widget
                type: Widget
      """
    And by_name maps "widget" and "gadget" to their specs
    When build_iterative_module runs for gadget
    Then the scaffold written to src/gadget.py contains "from widget import Widget"
    And with a by_name lacking "widget", the scaffold has no "from widget import" line and no error is raised

  @rule-R4
  Scenario: A schema-driven module without a feature file gets one from its contract
    Given a schema-driven module "widget" with no feature_path
    When build_iterative_module runs
    Then runner.run got gherkin_context and gherkin_scenarios equal to what synthesize_feature_from_contract(module.parsed_contract) returns (text second, spec.scenarios first)

  @rule-R5
  Scenario: Built dependencies become the runner's dependency context
    Given src/core.py "def core_fn():\n    return 1\n" and a module "web" depending on "core" with a feature file
    When build_iterative_module runs for web
    Then runner.run's dependency_context starts with "Already-built sibling modules" and contains "from core import core_fn"
    And dependency_context(ModuleSpec("solo", "the solo module"), src) is None, and so is dependency_context for a module whose dependency has no file in src

  @rule-R5
  Scenario: A dependency with a class gives the exact context text
    Given src/core.py "class Core:\n    def ping(self) -> int:\n        return 1\n"
    When dependency_context(ModuleSpec("web", "the web module", depends_on=["core"]), src) is called
    Then it returns exactly "Already-built sibling modules — import what you need, do NOT reimplement their functions:\n```python\nfrom core import Core\n```\n\nThese imported classes' own methods — call them as instance methods, never import a method name as if it were a free function:\n```python\nCore.ping() -> int\n```"

  @rule-R6
  Scenario: Only result.success decides the status, and the first failing cycle names the failure
    Given a runner returning success True, complete False, iterations 2 and one successful cycle
    When build_iterative_module runs for widget
    Then it returns ModuleOutcome("widget", ModuleStatus.BUILT, cycles=2, learned=0, strategy="iterative")
    And with a runner returning success False, complete False, iterations 4 and two failing cycles, the first with error None and the second with error "boom", the error ends "first failure: None"

  @rule-R6
  Scenario: Outcomes report cycles, learned bullets and the first failure
    Given a runner returning success True, iterations 2 and cycles with learned_bullets ["a"] and ["b", "c"]
    When build_iterative_module runs for widget
    Then it returns ModuleOutcome("widget", ModuleStatus.BUILT, cycles=2, learned=3, strategy="iterative")
    And with a runner returning success False, complete False, iterations 3 and one cycle failing with error "boom", it returns ModuleOutcome("widget", ModuleStatus.FAILED, cycles=3, learned=0, strategy="iterative", error="iterative TDD did not complete all scenarios (1/2 cycles ran, complete=False); first failure: boom")
    And with no failing cycle the error ends "first failure: unknown"

  @rule-R4
  Scenario: The sandbox is stopped even when the run raises
    Given a runner whose run raises RuntimeError("sandbox died")
    When build_iterative_module runs
    Then RuntimeError("sandbox died") propagates and the orchestrator was stopped
    And after a normal run the orchestrator was stopped once

  @rule-R7
  Scenario: project_builder builds iterative modules through iterative_module_build
    Given acezero.cli.project_builder and acezero.cli.iterative_module_build are imported
    Then project_builder has no attribute _render_dependency_context, and ProjectBuilder has no attribute _build_module_iterative or _try_scaffold_module
    And with build_iterative_module patched in project_builder to record its arguments, ProjectBuilder(iterative_runner_factory=f, diff_editing=True)._build_module for ModuleSpec("widget", "the widget module", feature_path=<a feature file>) passes ModuleBuildRequest(that spec, src/widget.py, tests/test_widget.py, (), {}, existing_code=None, entry=False), make_runner equal to that builder's _make_iterative_runner and diff_editing True, and returns what it returned
    And the source of acezero/cli/project_builder.py contains "from acezero.cli.iterative_module_build import build_iterative_module"
