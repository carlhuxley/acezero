# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""The batch path of `ace project` (issue #118): a module with neither a
.feature file nor a schema-validated contract gets its contract from
ModuleArchitect and is built by ModuleTDDBuilder, from one
ModuleBuildRequest. Moved out of project_builder.py."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from acezero.cli.project_results import ModuleOutcome, ModuleStatus
from acezero.contracts.module_architect import CodebaseContext, extract_context_from_file
from acezero.contracts.module_tdd_builder import render_integration_tests
from acezero.contracts.project_architect import ModuleSpec


@dataclass(frozen=True)
class ModuleBuildRequest:
    """Describe a module and the context needed to build it."""

    module: ModuleSpec
    impl_path: Path
    test_path: Path
    built_paths: tuple[Path, ...] = ()
    by_name: Mapping[str, ModuleSpec] = field(default_factory=dict)
    existing_code: str | None = None
    entry: bool = False


def _transitive_deps(module: ModuleSpec, by_name: Mapping[str, ModuleSpec]) -> set[str]:
    """Return the module's direct and transitive dependency names."""
    dependencies = set()
    seen = {module.name}
    pending = list(module.depends_on)
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        dependencies.add(name)
        dependency = by_name.get(name)
        if dependency is not None:
            pending.extend(dependency.depends_on)
    return dependencies


def _context_from_built(built_paths) -> CodebaseContext | None:
    """Collect codebase context from the supplied built paths."""
    if not built_paths:
        return None

    existing_functions = []
    constants = []
    patterns = []
    for path in built_paths:
        try:
            file_context = extract_context_from_file(str(path))
        except Exception:
            continue
        existing_functions.extend(file_context.existing_functions)
        constants.extend(file_context.constants)
        for pattern in file_context.patterns:
            if pattern not in patterns:
                patterns.append(pattern)

    if not existing_functions and not constants:
        return None
    return CodebaseContext(
        existing_functions=existing_functions,
        constants=constants,
        patterns=patterns,
    )


def build_batch_module(request: ModuleBuildRequest, *, architect, builder) -> ModuleOutcome:
    """Return the outcome of building request.module on the batch path."""
    module = request.module
    contract_result = architect.generate_module_contract(
        requirement=module.description,
        context=_context_from_built(request.built_paths),
        contract_yaml=module.contract_yaml,
        existing_code=request.existing_code,
    )
    if not contract_result.success or contract_result.contract is None:
        return ModuleOutcome(
            module.name,
            ModuleStatus.FAILED,
            error=f"architect: {contract_result.error}",
        )

    contract = contract_result.contract
    # Dependency sources go to the builder transitively (api -> service ->
    # storage), so it imports them instead of reimplementing (#28) and they
    # resolve in its sandbox. Every built module is "known" only so #53's
    # package inference never mistakes a sibling for a PyPI package.
    dependencies = _transitive_deps(module, request.by_name)
    dep_modules = {}
    for path in request.built_paths:
        if path.stem in dependencies:
            try:
                dep_modules[path.stem] = path.read_text()
            except OSError:
                dep_modules[path.stem] = ""
    known_project_modules = {path.stem for path in request.built_paths}
    build_result = builder.build_module(
        contract,
        dep_modules=dep_modules,
        known_project_modules=known_project_modules,
        entry=request.entry,
    )

    module_code = build_result.module_code
    request.impl_path.parent.mkdir(parents=True, exist_ok=True)
    request.test_path.parent.mkdir(parents=True, exist_ok=True)
    request.impl_path.write_text(module_code if module_code is not None else "")
    request.test_path.write_text(
        render_integration_tests(
            contract,
            module.name,
            dep_modules=dep_modules,
        )
    )

    learned_bullets = getattr(build_result, "learned_bullets", None)
    learned = len(learned_bullets) if learned_bullets else 0
    status = (
        ModuleStatus.BUILT if build_result.success else ModuleStatus.FAILED
    )
    return ModuleOutcome(
        module.name,
        status,
        contract_id=contract.id,
        cycles=build_result.total_cycles,
        error=None if build_result.success else build_result.error,
        learned=learned,
    )
