# Issue #118, step 4a of splitting acezero/cli/project_builder.py (see
# the project builder's behaviour spec, rule "Module routing and
# batch construction"). Build in two passes:
#   Pass 1, the new module ([R1]-[R5]):
#   ace tdd --feature features/batch_module_build.feature
#     --impl acezero/cli/batch_module_build.py
#     --test tests/test_batch_module_build.py
#     --scenario "A build request holds one module's inputs"
#     --scenario "The architect always gets the module's inputs and existing code"
#     --scenario "An architect failure writes nothing"
#     --scenario "The builder always gets the dependency sources and the entry flag"
#     --scenario "A successful build writes the code and the rendered tests"
#     --scenario "A failed build still writes what it generated"
#     --scenario "Dependency sources are transitive; known modules are every built one"
#     --scenario "Earlier modules become the architect's context"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 1 built 6 of 8 (2026-11-16, $0.18). Review: the tests built
#   contracts as SimpleNamespace, though the strategy asked for a real
#   ModuleContract, and GREEN added `if not hasattr(contract,
#   "shared_state"): contract.shared_state = []` to make them render; "The
#   builder always gets..." failed on the same AttributeError and "A
#   successful build..." on RED guessing FunctionSpec(description=...). The
#   strategy now gives the contract's exact constructor and rule R3 forbids
#   changing the contract; the hack and the two tests using SimpleNamespace
#   contracts were removed by hand, and these four were rebuilt with
#   --scenario: "The builder always gets the dependency sources and the
#   entry flag", "A successful build writes the code and the rendered
#   tests", "A failed build still writes what it generated", "Dependency
#   sources are transitive; known modules are every built one". The
#   rebuild (2026-11-16, $0.04) found all four already satisfied, with
#   exact assertions on real contracts. Hand changes after it: the module
#   docstring and type hints. GREEN rewrote _transitive_deps (it takes the
#   ModuleSpec, not its name) and makes the files' parent directories;
#   both behave as before for ProjectBuilder, and are left.
#   Pass 2 (below) built 1 of 1 (2026-11-16, $0.02). Review: GREEN dropped
#   the #28/#53 comments on dep_modules and known_project_modules; their
#   gist was added to batch_module_build.py by hand.
#   Pass 2, project_builder.py uses it ([R6]):
#   ace tdd --feature features/batch_module_build.feature
#     --impl acezero/cli/project_builder.py
#     --test tests/test_batch_module_build_wiring.py
#     --scenario "project_builder builds batch modules through batch_module_build"
#     --model openrouter/openai/gpt-6-luna-pro
#   Before pass 2, by hand (each passes before and after the wiring): the
#   architect and builder doubles in tests/test_project_builder.py take
#   existing_code=None and entry=False, and
#   tests/test_project_builder_existing_module.py checks
#   architect.calls["web"].get("existing_code") is None instead of
#   "existing_code" not in architect.calls["web"].
#
# The batch path of `ace project` (a module with neither a .feature file
# nor a schema-validated contract: ModuleArchitect writes its contract,
# ModuleTDDBuilder builds it) moves to its own module, and takes one
# request object instead of a growing list of arguments. Its two "passed
# only when set, so test doubles keep working" branches go: the architect
# always gets existing_code and the builder always gets entry.
#
# Today (checked 2026-11-16 at an earlier commit): ProjectBuilder._build_module(
# module, built_paths, impl_path, test_path, by_name, *, existing_code=None)
# in acezero/cli/project_builder.py routes a module with feature_path or
# parsed_contract to _build_module_iterative, and otherwise:
#   context = _context_from_built(built_paths)
#   dep_names = _transitive_deps(module.name, by_name)
#   dep_modules = {p.stem: _safe_read(p) for p in built_paths if p.stem in dep_names}
#   known_project_modules = {p.stem for p in built_paths}
#   architect = self._make_architect()
#   architect_kwargs = {"requirement": module.description, "context": context,
#                       "contract_yaml": module.contract_yaml}
#   if existing_code is not None: architect_kwargs["existing_code"] = existing_code
#   arch = architect.generate_module_contract(**architect_kwargs)
#   if not arch.success or arch.contract is None:
#       return ModuleOutcome(module.name, ModuleStatus.FAILED, error=f"architect: {arch.error}")
#   contract = arch.contract
#   entry_kw = {"entry": True} if module.name == self._entry else {}
#   build = self._make_builder().build_module(contract, dep_modules=dep_modules,
#       known_project_modules=known_project_modules, **entry_kw)
#   impl_path.write_text(build.module_code or "")
#   test_path.write_text(render_integration_tests(contract, module.name, dep_modules=dep_modules))
#   learned = len(getattr(build, "learned_bullets", []) or [])
#   FAILED outcome (contract_id, cycles=build.total_cycles, error=build.error,
#   learned) when not build.success, else BUILT (contract_id, cycles, learned).
# _transitive_deps(name, by_name) and _context_from_built(built_paths) are
# module-level private functions at the end of project_builder.py, used only
# here; _safe_read(path) returns the file's text, "" on OSError, and stays
# in project_builder (ProjectBuilder uses it elsewhere).
# The real ModuleArchitect.generate_module_contract takes
# existing_code: str | None = None and ModuleTDDBuilder.build_module takes
# entry: bool = False, so passing the defaults changes nothing for them.
#
# acezero/cli/batch_module_build.py (new) has exactly these public names:
#   ModuleBuildRequest
#   build_batch_module(request: ModuleBuildRequest, *, architect, builder) -> ModuleOutcome
#
# Rules:
#   [R1] ModuleBuildRequest is a frozen dataclass with, in this order:
#          module: ModuleSpec
#          impl_path: Path
#          test_path: Path
#          built_paths: tuple[Path, ...] = ()
#          by_name: Mapping[str, ModuleSpec] = field(default_factory=dict)
#          existing_code: str | None = None
#          entry: bool = False
#        (ModuleSpec from acezero.contracts.project_architect, Mapping from
#        collections.abc.) built_paths are the modules built earlier in this
#        run, in build order; by_name maps every planned module's name to
#        its spec; entry is True only for the project's entry module.
#   [R2] build_batch_module calls architect.generate_module_contract once,
#        with exactly the keywords requirement=module.description,
#        context=<[R5]'s context>, contract_yaml=module.contract_yaml and
#        existing_code=request.existing_code, existing_code always present
#        (None when the request has none). When the result's success is
#        false or its contract is None, it returns
#        ModuleOutcome(module.name, ModuleStatus.FAILED,
#        error=f"architect: {arch.error}"), calls no builder and writes no
#        file.
#   [R3] Otherwise it calls builder.build_module(contract,
#        dep_modules=<[R4]>, known_project_modules=<[R4]>,
#        entry=request.entry) once, entry always present. Then, success or
#        not, it writes impl_path with build.module_code (or "" when that is
#        None) and test_path with
#        acezero.contracts.module_tdd_builder.render_integration_tests(
#        contract, module.name, dep_modules=<[R4]'s dep_modules>), the real
#        function. learned is len(build.learned_bullets) when the build has
#        that attribute and it is truthy, else 0. A failed build returns
#        ModuleOutcome(module.name, ModuleStatus.FAILED,
#        contract_id=contract.id, cycles=build.total_cycles,
#        error=build.error, learned=learned); a successful one
#        ModuleOutcome(module.name, ModuleStatus.BUILT,
#        contract_id=contract.id, cycles=build.total_cycles,
#        learned=learned). strategy stays the default "batch".
#        build_batch_module never changes the contract or the build result
#        (no attribute is set or added on either).
#   [R4] dep_modules maps p.stem to p's text (or "" when it cannot be read,
#        OSError) for each p in built_paths whose stem is among the
#        module's dependencies, direct or transitive through by_name (api
#        -> service -> storage gives service and storage); a dependency
#        missing from by_name ends that branch. known_project_modules is
#        {p.stem for p in built_paths}. _transitive_deps moves here
#        unchanged, private.
#   [R5] context is None when built_paths is empty. Otherwise it is a
#        CodebaseContext (acezero.contracts.module_architect) holding, from
#        extract_context_from_file(str(p)) for each built path, every
#        existing_function and constant, and each pattern once; a path whose
#        extraction raises is skipped; and it is None when it ends with no
#        functions and no constants. _context_from_built moves here
#        unchanged, private, taking built_paths as given (tuple or list).
#   [R6] acezero/cli/project_builder.py no longer defines _transitive_deps
#        or _context_from_built, and no longer imports
#        render_integration_tests. ProjectBuilder._build_module keeps its
#        signature and its routing to _build_module_iterative; for the batch
#        path it returns
#          build_batch_module(
#              ModuleBuildRequest(module, impl_path, test_path,
#                                 tuple(built_paths), by_name,
#                                 existing_code=existing_code,
#                                 entry=module.name == self._entry),
#              architect=self._make_architect(), builder=self._make_builder())
#        importing both names with
#        "from acezero.cli.batch_module_build import ModuleBuildRequest, build_batch_module".
#        Nothing else in project_builder.py changes.
#
# Not in scope: the iterative path (step 4b), ProjectBuilder.build's retry
# and relink loop, and _build_module's own signature (step 6).
#
# Testing strategy, pass 1: tmp_path holds src/ and tests/. ModuleSpec is
# the real one. The architect double is a small class whose
# generate_module_contract(**kwargs) records kwargs and returns
# SimpleNamespace(success=..., contract=..., error=...). The contract is
# always a real ModuleContract, never a SimpleNamespace
# (render_integration_tests reads its shared_state, functions and
# integration_tests), built exactly as tests/test_project_builder.py's
# _contract does:
#   ModuleContract(id=f"{name}-1", name=name, description=f"the {name} module",
#       shared_state="", functions=[FunctionSpec(f"{name}_fn", "() -> int", "does a thing")],
#       integration_tests=[IntegrationTest(f"{name}_works", "", [f"{name}_fn()"], "True")],
#       complexity=1)
# (FunctionSpec fields are name, signature, docstring; IntegrationTest's are
# name, setup, steps, assertion; all from acezero.contracts.module_architect).
# The builder double's build_module(contract, **kwargs) records kwargs and
# returns SimpleNamespace(success=..., module_code=..., total_cycles=...,
# error=..., learned_bullets=[...]). render_integration_tests is not
# patched; assert test_path's text equals render_integration_tests(contract,
# name, dep_modules=...) called in the test. For [R5], built paths are real
# files holding real Python ("def f(x):\n    return x\n", "LIMIT = 3\n").
# Assert exact keyword dicts. No LLM, no sandbox.
# Pass 2: tests/test_batch_module_build_wiring.py imports both modules and
# checks [R6] by attribute absence, by patching
# acezero.cli.project_builder.build_batch_module with a recorder and calling
# ProjectBuilder(llm_client=object(), architect_factory=..., builder_factory=...,
# entry="cli")._build_module(ModuleSpec("cli", "the cli module"), [],
# src/"cli.py", tests/"test_cli.py", {}, existing_code="X = 1\n"), and by
# the source text of project_builder.py.

Feature: ace project's batch module build takes one request
  As the maintainer splitting ProjectBuilder
  I want the batch path in its own module, taking one ModuleBuildRequest
  So that a new per-module setting is one field, not another keyword through every layer

  @rule-R1
  Scenario: A build request holds one module's inputs
    Given ModuleBuildRequest(ModuleSpec("db", "the db module"), Path("src/db.py"), Path("tests/test_db.py"))
    Then its built_paths is (), its by_name is {}, its existing_code is None and its entry is False
    And assigning its entry raises dataclasses.FrozenInstanceError
    And its field names in order are module, impl_path, test_path, built_paths, by_name, existing_code, entry

  @rule-R2
  Scenario: The architect always gets the module's inputs and existing code
    Given a request for ModuleSpec("db", "the db module", contract_yaml="name: db") with no built paths and no existing code
    And an architect returning a db contract and a builder that succeeds
    When build_batch_module runs
    Then the architect was called once with exactly {"requirement": "the db module", "context": None, "contract_yaml": "name: db", "existing_code": None}
    And with existing_code "def db_fn():\n    return 0\n" in the request, it is called with that existing_code

  @rule-R2
  Scenario: An architect failure writes nothing
    Given an architect returning success False, contract None and error "architect boom"
    When build_batch_module runs for db
    Then it returns ModuleOutcome("db", ModuleStatus.FAILED, error="architect: architect boom")
    And the builder was not called and neither src/db.py nor tests/test_db.py exists

  @rule-R3
  Scenario: The builder always gets the dependency sources and the entry flag
    Given a request for ModuleSpec("cli", "the cli module") with entry False and no built paths
    When build_batch_module runs with an architect returning a cli contract
    Then the builder was called once with that contract and exactly {"dep_modules": {}, "known_project_modules": set(), "entry": False}
    And with entry True in the request, the builder gets entry True

  @rule-R3
  Scenario: A successful build writes the code and the rendered tests
    Given an architect returning contract id "db-1" and a builder returning success True, module_code "def db_fn():\n    return 1\n", total_cycles 2 and learned_bullets ["b1", "b2"]
    When build_batch_module runs for db
    Then src/db.py holds "def db_fn():\n    return 1\n"
    And tests/test_db.py holds render_integration_tests(that contract, "db", dep_modules={})
    And it returns ModuleOutcome("db", ModuleStatus.BUILT, contract_id="db-1", cycles=2, learned=2) with strategy "batch"

  @rule-R3
  Scenario: A failed build still writes what it generated
    Given a builder returning success False, module_code "partial", total_cycles 1, error "green failed" and no learned_bullets attribute
    When build_batch_module runs for db
    Then src/db.py holds "partial" and tests/test_db.py holds the rendered tests
    And it returns ModuleOutcome("db", ModuleStatus.FAILED, contract_id="db-1", cycles=1, error="green failed", learned=0)
    And with module_code None, src/db.py holds ""

  @rule-R4
  Scenario: Dependency sources are transitive; known modules are every built one
    Given src/storage.py "S = 1\n", src/service.py "V = 2\n" and src/other.py "O = 3\n" built earlier, in that order
    And by_name has storage, service depending on storage, other, and api depending on service
    When build_batch_module runs for api
    Then the builder gets dep_modules {"storage": "S = 1\n", "service": "V = 2\n"} and known_project_modules {"storage", "service", "other"}
    And tests/test_api.py holds render_integration_tests(the contract, "api", dep_modules={"storage": "S = 1\n", "service": "V = 2\n"})

  @rule-R5
  Scenario: Earlier modules become the architect's context
    Given src/core.py "LIMIT = 3\n\ndef core_fn(x):\n    return x\n" built earlier
    When build_batch_module runs for web
    Then the architect's context is a CodebaseContext whose existing_functions name core_fn and whose constants include LIMIT
    And with only a built path whose extraction finds no functions and no constants ("\n"), the context is None

  @rule-R6
  Scenario: project_builder builds batch modules through batch_module_build
    Given acezero.cli.project_builder and acezero.cli.batch_module_build are imported
    Then project_builder has no attribute _transitive_deps, _context_from_built or render_integration_tests
    And with build_batch_module patched in project_builder to record its arguments, ProjectBuilder(entry="cli")._build_module for ModuleSpec("cli", "the cli module") with existing_code "X = 1\n" passes ModuleBuildRequest(that spec, src/cli.py, tests/test_cli.py, (), {}, existing_code="X = 1\n", entry=True), architect and builder from the factories, and returns what it returned
    And the source of acezero/cli/project_builder.py contains "from acezero.cli.batch_module_build import ModuleBuildRequest, build_batch_module"
