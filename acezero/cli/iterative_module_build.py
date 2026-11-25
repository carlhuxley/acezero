# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""The iterative path of `ace project` (#118 step 4b): a module with a
.feature file or a schema-validated contract is built one Gherkin scenario
per RED/GREEN/REFACTOR cycle through IterativeTDDRunner (#59), from the
same ModuleBuildRequest as the batch path (batch_module_build.py)."""

from pathlib import Path

from acezero.agents.gherkin_feature_bridge import GherkinFeatureBridge
from acezero.cli.batch_module_build import ModuleBuildRequest
from acezero.cli.project_results import ModuleOutcome, ModuleStatus
from acezero.contracts.module_contract_features import synthesize_feature_from_contract
from acezero.contracts.module_contract_scaffold import scaffold_module
from acezero.contracts.module_tdd_builder import dep_import_lines, upstream_method_cheat_sheet
from acezero.utils.ast_shape import extract_protected_shape


def dependency_context(module, src_dir):
    """#76: `dep_import_lines`/`upstream_method_cheat_sheet` (#73, now public
    in `module_tdd_builder.py` since both the batch and iterative paths use
    them) for every already-built dependency of `module`, read from its real
    source on disk -- topological build order guarantees it already exists
    by the time this module is built (the same guarantee
    `_try_scaffold_module`'s own docstring relies on). Works whether or not
    the dependency was contract-scaffolded, since this reads the real built
    file rather than a parsed contract. WorkerAgent's prompts otherwise
    carry no dependency-API information at all -- the exact #73 failure
    mode (a dependent module hallucinating a method as a free function), just
    with no top-level import hint either.

    None when `module` has no dependencies, or none of them have been built
    yet (not an error -- mirrors `_try_scaffold_module`'s own
    skip-not-error treatment of an unresolved dependency).
    """
    dependency_sources = {}
    for dependency in module.depends_on:
        source_path = Path(src_dir) / f"{dependency}.py"
        if source_path.exists():
            dependency_sources[dependency] = source_path.read_text(encoding="utf-8")
    if not dependency_sources:
        return None

    import_lines = dep_import_lines(dependency_sources)
    if not import_lines:
        return None

    sections = [
        "Already-built sibling modules — import what you need, do NOT "
        "reimplement their functions:\n```python\n"
        + "\n".join(import_lines)
        + "\n```"
    ]
    method_cheat_sheet = upstream_method_cheat_sheet(dependency_sources)
    if method_cheat_sheet:
        sections.append(
            "These imported classes' own methods — call them as instance "
            "methods, never import a method name as if it were a free function:\n"
            "```python\n"
            + "\n".join(method_cheat_sheet)
            + "\n```"
        )
    return "\n\n".join(sections)


def _try_scaffold_module(module, by_name):
    """For a module whose `parsed_contract` validated against the formal
    module contract schema: resolve each name in
    `module.depends_on` to that dependency's own `parsed_contract` (via
    `by_name`) and, for every dependency that ALSO validated, collect its
    `public_api` entry names to import for real -- every dependency is
    already fully built on disk by this point (topological build order),
    and PythonLanguagePod._sibling_files (#61) already pulses its real
    source into the sandbox, so the import genuinely resolves. A
    dependency that didn't validate is skipped, not an error -- its
    types stay unresolved, exactly like today's status quo.

    Returns (scaffold_source, protected_shape); build_iterative_module
    calls it only for a schema-driven module.
    """
    dependency_exports = {}
    for dependency in module.depends_on:
        dependency_module = by_name.get(dependency)
        if dependency_module is None or dependency_module.parsed_contract is None:
            continue
        dependency_exports[dependency] = {
            api.name for api in dependency_module.parsed_contract.public_api
        }
    source = scaffold_module(
        module.parsed_contract, dependency_exports=dependency_exports
    )
    return source, extract_protected_shape(source)


def build_iterative_module(
    request: ModuleBuildRequest, *, make_runner, diff_editing: bool,
) -> ModuleOutcome:
    """#59: drive `request.module.feature_path` through IterativeTDDRunner, one
    Gherkin scenario per RED/GREEN/REFACTOR cycle, instead of
    ModuleTDDBuilder's batch contract synthesis. No contract_id (this
    path never generates a ModuleContract) and no explicit dep_modules
    wiring -- every already-built sibling module already lives on disk
    under src_dir by the time this runs, and PythonLanguagePod resolves
    those for free (#61).

    When `module.parsed_contract` validates against the formal
    module contract schema, this module's implementation file is
    pre-seeded with a deterministic scaffold (type/Protocol/dataclass/
    ABC "corners", cross-module imports resolved via `by_name`) before
    the first cycle, patch mode is forced on for this module specifically
    (so the scaffold gets patched, not silently regenerated whole-file),
    and a ProtectedShape lock rejects any patch that changes a scaffolded
    signature. Every other module is completely unaffected.

    A schema-driven module with no hand-written `.feature` file (the
    common case -- most spec dirs don't author one) never falls back to
    the batch path either: `synthesize_feature_from_contract` builds an
    equivalent `FeatureSpec` directly from the contract's own prose
    (`semantics`/`algorithm`/`preconditions`/`raises`), so it still gets
    the full scaffolding + lock treatment. A real `.feature` file, when
    one exists, always wins -- hand-written scenarios are richer and
    this never overrides them.
    """
    # Unlike the batch path (which unconditionally overwrites impl_path
    # with whatever it just generated), commit_to_disk only writes on a
    # PASSING green -- so a retry's fresh run() call would otherwise
    # leave a previous attempt's partial file sitting there, looking
    # like this attempt's progress when it isn't. Every top-level call
    # here starts clean; within-a-run cycle-to-cycle continuity is
    # IterativeTDDRunner's own concern, not affected by this.
    impl_path = Path(request.impl_path)
    test_path = Path(request.test_path)
    for path in (impl_path, test_path):
        if path.exists():
            path.unlink()

    parsed_contract = request.module.parsed_contract
    scaffold = None
    protected_shape = None
    if parsed_contract is not None:
        scaffold, protected_shape = _try_scaffold_module(
            request.module, request.by_name
        )
        impl_path.write_text(scaffold)

    use_patch_mode = parsed_contract is not None or diff_editing
    runner, orchestrator = make_runner(
        impl_path.parent,
        test_path.parent,
        use_patch_mode=use_patch_mode,
        protected_shape=protected_shape,
    )
    feature_path = request.module.feature_path
    if feature_path is not None:
        spec = GherkinFeatureBridge.parse(feature_path)
        gherkin_context = Path(feature_path).read_text(encoding="utf-8")
    else:
        spec, gherkin_context = synthesize_feature_from_contract(parsed_contract)
    build_dependency_context = dependency_context(request.module, impl_path.parent)

    try:
        result = runner.run(
            requirement=spec.as_requirement(),
            gherkin_context=gherkin_context,
            gherkin_scenarios=spec.scenarios,
            test_file=request.test_path,
            impl_file=request.impl_path,
            dependency_context=build_dependency_context,
        )
    finally:
        orchestrator.stop()

    successful = result.success
    status = ModuleStatus.BUILT if successful else ModuleStatus.FAILED
    learned = sum(len(cycle.learned_bullets or []) for cycle in result.cycles)
    error = None
    if not successful:
        first_failure = next(
            (cycle.error for cycle in result.cycles if not cycle.success),
            "unknown",
        )
        error = (
            "iterative TDD did not complete all scenarios "
            f"({len(result.cycles)}/{len(spec.scenarios)} cycles ran, "
            f"complete={result.complete}); first failure: {first_failure}"
        )
    return ModuleOutcome(
        request.module.name,
        status,
        cycles=result.iterations,
        learned=learned,
        strategy="iterative",
        error=error,
    )
