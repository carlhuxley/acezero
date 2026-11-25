# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""ProjectBuilder — build every module of a ProjectPlan in dependency order.

For each module (topological order from the plan):
  1. `ModuleArchitect` generates a `ModuleContract`, seeded with the
     `CodebaseContext` of everything built so far.
  2. `ModuleTDDBuilder` builds the implementation.
  3. The implementation + a rendered pytest file are written into the project.
Then the whole project test suite is run once as a cross-module assembly check,
and the observed dependency graph of the code just built is persisted into the
target project itself (`.ace/architecture_graph.json`, plus ARCHITECTURE_GRAPH.md in the
project's docs directory) -- see _persist_dependency_graph().

Sandboxed: `ModuleTDDBuilder`'s integration-test validation and the assembly
run both go through the Podman sandbox (`--network none`, `--cap-drop=all`).
No generated code executes on the host.
"""

from __future__ import annotations

import ast
import logging
from dataclasses import replace
from pathlib import Path

from acezero.audit.local_client import LocalAuditClient
from acezero.audit.schemas import AuditEventType
from acezero.cli.batch_module_build import ModuleBuildRequest, build_batch_module
from acezero.cli.iterative_module_build import build_iterative_module
from acezero.cli.module_status_store import load_module_status, save_module_status
from acezero.cli.project_assembly import entry_extra_tests, run_assembly
from acezero.cli.project_options import ProjectOptions
from acezero.cli.project_results import ModuleOutcome, ModuleStatus, ProjectBuildResult
from acezero.contracts.project_architect import ModuleSpec, ProjectPlan
from acezero.utils.ast_shape import ProtectedShape

logger = logging.getLogger(__name__)


class ProjectBuilder:
    """Drives ModuleArchitect + ModuleTDDBuilder over a ProjectPlan."""

    def __init__(
        self,
        options: ProjectOptions,
        *,
        audit_client: LocalAuditClient | None = None,
        architect_factory=None,
        builder_factory=None,
        iterative_runner_factory=None,
        assembler=None,
        learn_gate_factory=None,
    ) -> None:
        """`options` holds the settings (#118 step 5, ProjectOptions):
        `llm_client`/`model_id` are the architect-tier client, also what
        LEARN's Reflector/Curator use (issue #40's scope decision); the
        worker, repair and escalation clients are per-role overrides for the
        module build/repair loop, with the fallbacks ProjectOptions' role
        properties give. The keywords are the test seams and the audit
        client."""
        self._options = options
        self._llm = options.llm_client
        self._audit = audit_client
        self._model_id = options.model_id
        self._worker_llm = options.worker_client
        self._worker_model_id = options.worker_model
        self._repair_llm = options.repair_client
        self._repair_model_id = options.repair_model
        self._escalation_llm = options.escalation_llm
        self._escalation_model_id = options.escalation_model_id
        # #66: opt-in CGR3 retrieval, mirrors acezero/cli/config.py's
        # ProjectConfig.cgr3_retrieval -- see that field's own comment for
        # why this defaults off.
        self._cgr3_retrieval = options.cgr3_retrieval
        # #71: mirrors acezero/cli/config.py's ProjectConfig.diff_editing /
        # `ace tdd --diff-editing` -- today this only reached `ace tdd`'s
        # build_agent(); `ace project` had no flag for it at all and every
        # non-scaffolded iterative-path module always did whole-file
        # regeneration regardless of this setting. #70's scaffolded-module
        # override (use_patch_mode=True, forced -- the lock requires patch
        # mode to mean anything) is untouched and takes precedence over this.
        self._diff_editing = options.diff_editing
        self._import_allow = tuple(options.import_allow)
        self._allowed_packages = tuple(options.allowed_packages)
        # Issue #115: the module run as `python <entry>.py` ("" = none).
        self._entry = options.entry
        # Test seams — default to the real sandboxed components.
        self._make_architect = architect_factory or self._default_architect
        self._make_builder = builder_factory or self._default_builder
        # (src_dir, test_dir) -> (IterativeTDDRunner, ContainerRunner-owning
        # orchestrator to .stop() when done) -- unlike the two factories
        # above, this one needs per-build paths, since IncrementalPlanner/
        # ContextMapBuilder are constructed from them (#59).
        self._make_iterative_runner = iterative_runner_factory or self._default_iterative_runner
        self._assemble = assembler or run_assembly
        # Set by build() -- PythonLanguagePod needs the project root (not
        # just src_dir) to glob already-built sibling modules (#61).
        self._project_root: Path | None = None
        # LEARN wiring (#33): one shared project playbook; a Reflector + Curator
        # unless the caller opted out. Bullets written by each module's build
        # are visible to the modules that follow it and to the next run.
        self._playbook_id = options.playbook_id
        # RetrievalContext signal (acezero#66 gap 2) -- ProjectConfig's
        # own field of the same name; unlike build_agent(), ProjectBuilder had
        # no team_id concept at all before this.
        self._team_id = options.team_id
        self._playbook_manager = None
        self._reflector = None
        self._curator = None
        self._learn_gate = None
        if options.playbook_id and not options.skip_learn:
            try:
                from acezero.core.curator.module import Curator
                from acezero.core.reflector.module import Reflector
                from acezero.playbook.manager import PlaybookManager
                from acezero.playbook.seed import open_playbook

                self._playbook_manager = PlaybookManager()
                open_playbook(self._playbook_manager, options.playbook_id)
                # #98: without CGR3 no bullet gets feedback, so eviction would be blind
                self._playbook_manager.evict_when_full = options.cgr3_retrieval
                self._playbook_manager.audit_client = self._audit
                self._reflector = Reflector(llm_client=self._llm)
                self._curator = Curator(
                    playbook_manager=self._playbook_manager, llm_client=self._llm
                )
            except Exception as exc:  # noqa: BLE001 -- learning is optional
                logger.warning("ProjectBuilder: LEARN wiring unavailable: %s", exc)
            # curator_mode "dream": learn_gate_factory(curator, playbook_manager)
            # -> LearnGate | None (acezero/cli/factory.py::build_learn_gate). Outside
            # the try above: a misconfigured dream engine must fail loudly, not
            # silently fall back to ungated learning.
            if learn_gate_factory is not None and self._curator is not None:
                self._learn_gate = learn_gate_factory(self._curator, self._playbook_manager)
        elif options.playbook_id and options.skip_learn:
            try:
                from acezero.playbook.manager import PlaybookManager
                from acezero.playbook.seed import open_playbook

                self._playbook_manager = PlaybookManager()
                open_playbook(self._playbook_manager, options.playbook_id)
            except Exception as exc:  # noqa: BLE001
                logger.warning("ProjectBuilder: playbook load failed: %s", exc)

    def _default_architect(self):
        from acezero.contracts.module_architect import ModuleArchitect

        return ModuleArchitect(
            self._llm, self._audit, self._model_id,
            playbook_manager=self._playbook_manager,
            playbook_id=self._playbook_id,
            allowed_packages=self._allowed_packages,
        )

    def _default_builder(self):
        from acezero.contracts.module_tdd_builder import ModuleTDDBuilder

        return ModuleTDDBuilder(
            self._worker_llm, self._audit, self._worker_model_id,
            reflector=self._reflector,
            curator=self._curator,
            playbook_manager=self._playbook_manager,
            playbook_id=self._playbook_id,
            learn_gate=self._learn_gate,
            repair_llm_client=self._repair_llm,
            escalation_llm_client=self._escalation_llm,
            escalation_model_id=self._escalation_model_id,
        )

    def _default_iterative_runner(
        self, src_dir: Path, test_dir: Path,
        *, use_patch_mode: bool = False, protected_shape: ProtectedShape | None = None,
    ):
        """Mirrors acezero/cli/factory.py::build_agent's wiring, reusing this
        ProjectBuilder's already-configured LLM clients/playbook/reflector/
        curator instead of constructing a second, separately-scoped set.

        `use_patch_mode`/`protected_shape` are set only for a module
        `_try_scaffold_module` pre-seeded -- every other module keeps
        today's whole-file-regeneration-only behavior."""
        from acezero.agents.incremental_planner import IncrementalPlanner
        from acezero.agents.iterative_tdd_runner import IterativeTDDRunner
        from acezero.agents.podman_orchestrator import PodmanOrchestrator
        from acezero.agents.podman_runner import PodmanRunner
        from acezero.agents.python_language_pod import PythonLanguagePod
        from acezero.agents.redundancy_checker import RedundancyPreChecker
        from acezero.agents.worker_agent import WorkerAgent
        from acezero.utils.context_map import ContextMapBuilder

        context_map = ContextMapBuilder().build(sorted(src_dir.rglob("*.py")))
        retrieval_service = None
        if self._cgr3_retrieval:
            from acezero.retrieval.service import InstitutionalKnowledgeService

            retrieval_service = InstitutionalKnowledgeService(
                playbook_manager=self._playbook_manager, default_playbook_id=self._playbook_id,
            )
        worker = WorkerAgent(
            self._worker_llm, playbook_manager=self._playbook_manager, context_map=context_map,
            retrieval_service=retrieval_service, team_id=self._team_id,
            project_id=self._playbook_id, project_path=str(self._project_root),
            playbook_id=self._playbook_id,
        )
        planner = IncrementalPlanner(
            llm_client=self._worker_llm, test_dir=test_dir, src_dir=src_dir,
            playbook_manager=self._playbook_manager, playbook_id=self._playbook_id,
        )
        orchestrator = PodmanOrchestrator(runner=PodmanRunner())
        pod = PythonLanguagePod(
            worker, self._project_root, orchestrator,
            use_patch_mode=use_patch_mode, protected_shape=protected_shape,
            escalation_llm_client=self._escalation_llm,
            import_allow=self._import_allow,
        )
        runner = IterativeTDDRunner(
            pod=pod,
            planner=planner,
            playbook_id=self._playbook_id or "default",
            reflector=self._reflector,
            curator=self._curator,
            audit_client=self._audit,
            redundancy_checker=RedundancyPreChecker(),
            model_id=f"{self._worker_llm.provider}/{self._worker_llm.model}",
            task_type="python",
            escalation_llm_client=self._escalation_llm,
            escalation_model_id=self._escalation_model_id,
            learn_gate=self._learn_gate,
            # #95: per-bullet feedback only means something when CGR3 selected them
            tag_retrieved_bullets=self._cgr3_retrieval,
        )
        return runner, orchestrator

    # ------------------------------------------------------------------

    def build(
        self,
        plan: ProjectPlan,
        project_root: Path,
        src_dir: Path,
        test_dir: Path,
        *,
        resume: bool = False,
        stop_on_failure: bool = True,
        session_id: str | None = None,
    ) -> ProjectBuildResult:
        src_dir, test_dir = Path(src_dir), Path(test_dir)
        src_dir.mkdir(parents=True, exist_ok=True)
        test_dir.mkdir(parents=True, exist_ok=True)
        self._project_root = Path(project_root)

        module_status = load_module_status(project_root)

        by_name = {m.name: m for m in plan.modules}
        outcomes: list[ModuleOutcome] = []
        failed: set[str] = set()
        stopped_at: int | None = None
        # Only modules produced by THIS run become context for later modules —
        # never pre-existing files in src_dir.
        built_paths: list[Path] = []

        for idx, name in enumerate(plan.build_order):
            module = by_name[name]
            blockers = [d for d in module.depends_on if d in failed]
            if blockers:
                outcomes.append(ModuleOutcome(
                    name, ModuleStatus.BLOCKED,
                    error=f"blocked by failed dependency: {', '.join(blockers)}",
                ))
                failed.add(name)
                continue

            impl_path = src_dir / f"{name}.py"
            outcome = self._build_planned_module(
                module, by_name, built_paths, module_status, src_dir, test_dir,
                resume=resume,
            )

            outcomes.append(outcome)
            if outcome.status in (ModuleStatus.BUILT, ModuleStatus.FAILED):
                module_status[name] = outcome.status.value
                save_module_status(project_root, module_status)
            if outcome.status in (ModuleStatus.BUILT, ModuleStatus.SKIPPED):
                built_paths.append(impl_path)
            if outcome.status is ModuleStatus.FAILED:
                failed.add(name)
                if stop_on_failure:
                    stopped_at = idx
                    break

        if stopped_at is not None:
            for name in plan.build_order[stopped_at + 1:]:
                outcomes.append(ModuleOutcome(
                    name, ModuleStatus.BLOCKED, error="not attempted — an earlier module failed",
                ))

        result = ProjectBuildResult(outcomes=outcomes)

        has_build_output = any(
            outcome.status in (ModuleStatus.BUILT, ModuleStatus.SKIPPED)
            for outcome in outcomes
        )
        self._run_project_assembly(result, src_dir, test_dir)

        if has_build_output:
            self._persist_dependency_graph(project_root, src_dir, result)

        self._emit(plan, result, session_id)
        return result

    def _build_planned_module(
        self,
        module: ModuleSpec,
        by_name: dict[str, ModuleSpec],
        built_paths: list[Path],
        module_status: dict[str, str],
        src_dir: Path,
        test_dir: Path,
        *,
        resume: bool,
    ) -> ModuleOutcome:
        """One module of the plan: the --resume skip, then one build, the
        undeclared-sibling relink and the retry, each at most once (#118
        step 6 moved them out of build's loop)."""
        name = module.name
        impl_path = src_dir / f"{name}.py"
        test_path = test_dir / f"test_{name}.py"
        if resume and impl_path.exists() and test_path.exists():
            # File presence alone isn't proof of success (issue #52) —
            # ModuleTDDBuilder writes both files before it knows whether
            # they pass. Only skip when the last recorded outcome for
            # this module was BUILT; an unrecorded module (pre-existing
            # project, built before this status file existed) is treated
            # as before, since we have no evidence either way.
            if module_status.get(name) != ModuleStatus.FAILED.value:
                return ModuleOutcome(name, ModuleStatus.SKIPPED)
            logger.info(
                "%s previously failed — clearing stale files and rebuilding "
                "despite --resume", name,
            )
            impl_path.unlink(missing_ok=True)
            test_path.unlink(missing_ok=True)

        # #116: an existing module is extended, not replaced -- its
        # architect sees the source from before this build. Read once:
        # a failed attempt overwrites the file, and the retry and relink
        # rebuilds below must still see the original. A module whose
        # last build failed left junk, not code to keep.
        existing_code = (
            _safe_read(impl_path)
            if impl_path.exists() and module_status.get(name) != ModuleStatus.FAILED.value
            else None
        )
        outcome = self._build_module(
            module, built_paths, impl_path, test_path, by_name,
            existing_code=existing_code,
        )

        # The plan may have under-specified the DAG: if the generated module
        # reaches for an already-built sibling it never declared, add that
        # edge and rebuild once so the dependency-import machinery engages
        # instead of the model inlining a copy (issue #30).
        missing = _undeclared_sibling_deps(impl_path, module, by_name, built_paths)
        if missing:
            logger.warning(
                "%s uses undeclared sibling module(s) %s — adding the "
                "dependency edge(s) and rebuilding",
                name, ", ".join(sorted(missing)),
            )
            module = replace(
                module,
                depends_on=tuple(dict.fromkeys((*module.depends_on, *sorted(missing)))),
            )
            by_name[name] = module
            outcome = self._build_module(
                module, built_paths, impl_path, test_path, by_name,
                existing_code=existing_code,
            )

        # A failure already ran Reflector/Curator inside _build_module,
        # writing fresh playbook bullets that diagnose exactly this
        # failure. Retry once, bounded, so that guidance gets used
        # immediately instead of only helping a later, separate run
        # (issue #52).
        if outcome.status is not ModuleStatus.FAILED:
            return outcome

        logger.warning(
            "%s failed — retrying once with the playbook guidance "
            "LEARN just wrote", name,
        )
        return self._build_module(
            module, built_paths, impl_path, test_path, by_name,
            existing_code=existing_code,
        )

    # ------------------------------------------------------------------

    def _run_project_assembly(
        self, result: ProjectBuildResult, src_dir: Path, test_dir: Path
    ) -> None:
        """Run assembly when the build has code and no failed modules."""
        has_code = any(
            outcome.status in (ModuleStatus.BUILT, ModuleStatus.SKIPPED)
            for outcome in result.outcomes
        )
        has_failure = any(
            outcome.status is ModuleStatus.FAILED for outcome in result.outcomes
        )
        if not has_code or has_failure:
            return

        # Issue #115: with an entry module built, assembly also runs it
        # as a script.
        extra_tests = entry_extra_tests(self._entry, src_dir)
        passed, failures = self._assemble(
            test_dir, src_dir, extra_tests=extra_tests
        )
        result.assembly_passed = passed
        result.assembly_failures = failures

    def _build_module(
        self, module: ModuleSpec, built_paths: list[Path], impl_path: Path, test_path: Path,
        by_name: dict[str, ModuleSpec], *, existing_code: str | None = None,
    ) -> ModuleOutcome:
        request = ModuleBuildRequest(
            module=module,
            impl_path=impl_path,
            test_path=test_path,
            built_paths=tuple(built_paths),
            by_name=by_name,
            existing_code=existing_code,
            entry=module.name == self._entry,
        )
        # #59: a companion .feature file routes this module through
        # IterativeTDDRunner (iterative_module_build.py) instead of the batch
        # path below. A schema-driven module (module.parsed_contract set)
        # also always routes there, even with no .feature file: the
        # iterative path synthesizes one from the contract, and that is what
        # gets it scaffolding and the ProtectedShape lock, which the batch
        # path has no concept of. Modules with neither (a plain, schema-less
        # contract.yml) take the batch path.
        if module.feature_path is not None or module.parsed_contract is not None:
            return build_iterative_module(
                request,
                make_runner=self._make_iterative_runner,
                diff_editing=self._diff_editing,
            )
        return build_batch_module(
            request,
            architect=self._make_architect(),
            builder=self._make_builder(),
        )

    def _persist_dependency_graph(
        self, project_root: Path, src_dir: Path, result: ProjectBuildResult
    ) -> None:
        """AST-scan the code this run just built (or resumed) and persist the
        *observed* dependency graph as a deliverable of the target project
        itself -- `<project_root>/.ace/architecture_graph.json` plus a
        rendered `<project_root>/docs/ARCHITECTURE_GRAPH.md` -- not
        acezero's own bookkeeping.

        Reuses acezero/utils/dependency_graph.py wholesale (it's already
        scan-target-agnostic by design, see its module docstring) rather
        than reinventing a build-specific graph model: real import edges of
        real generated files are strictly more trustworthy than a
        self-reported one, and this is the same tool + JSON shape a future
        `ace project` run against this same project, or a plain dev reading
        the repo, already knows how to consume.

        Best-effort: a scan/write failure here must never fail the build
        itself, matching how the audit emit below is also best-effort.
        """
        try:
            from acezero.utils.dependency_graph import (
                MANIFEST_RELPATH,
                has_cycle,
                save,
                scan,
                to_mermaid_flowchart,
            )

            graph = scan(src_dir, repo_root=project_root)
            if not graph.modules:
                return

            manifest_path = project_root / MANIFEST_RELPATH
            save(graph, manifest_path)

            cycle = has_cycle(graph)
            doc_path = project_root / "docs" / "ARCHITECTURE_GRAPH.md"
            doc_path.parent.mkdir(parents=True, exist_ok=True)
            doc_path.write_text(
                "<!-- Generated by `ace project` -- do not edit by hand -->\n\n"
                "# Architecture Dependency Graph\n\n"
                f"{len(graph.modules)} module(s) scanned from `{src_dir.relative_to(project_root)}/`, "
                f"{'a cycle was found: ' + ' -> '.join(cycle) if cycle else 'acyclic'}.\n\n"
                "Deterministically derived from real `import` statements in the code "
                "this build produced (AST-parsed), not hand-maintained or LLM-narrated.\n\n"
                "```mermaid\n"
                f"{to_mermaid_flowchart(graph)}\n"
                "```\n"
            )
            result.dependency_graph_path = str(manifest_path.relative_to(project_root))
        except Exception:  # noqa: BLE001 -- best-effort, like _emit below
            logger.warning("ProjectBuilder: dependency graph persistence failed", exc_info=True)

    def _emit(self, plan: ProjectPlan, result: ProjectBuildResult, session_id: str | None) -> None:
        if self._audit is None:
            return
        try:
            self._audit.emit_simple(
                event_type=AuditEventType.PROJECT_BUILD_COMPLETED,
                actor_id=self._model_id,
                payload={
                    "build_order": list(plan.build_order),
                    **result.to_payload(),
                },
                session_id=session_id,
            )
        except Exception:  # noqa: BLE001 -- audit is best-effort
            logger.debug("project-build audit emit failed", exc_info=True)


def _undeclared_sibling_deps(
    impl_path: Path,
    module: ModuleSpec,
    by_name: dict[str, ModuleSpec],
    built_paths: list[Path],
) -> set[str]:
    """Already-built sibling modules this one calls into or imports from but
    never listed in `depends_on` — a plan that under-specified the DAG (#30).

    Only already-built siblings count, so adding the edge and rebuilding can
    never introduce a cycle.
    """
    try:
        tree = ast.parse(impl_path.read_text())
    except (OSError, SyntaxError):
        return set()

    from acezero.contracts.module_architect import extract_context_from_file

    built_stems = {p.stem: p for p in built_paths if p.stem != module.name}
    provider: dict[str, str] = {}
    for stem, path in built_stems.items():
        try:
            ctx = extract_context_from_file(str(path))
        except Exception:  # noqa: BLE001 -- context extraction is best-effort
            continue
        for fn in ctx.existing_functions:
            provider.setdefault(fn.name, stem)

    referenced = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    imported: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            imported |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module:
            imported.add(n.module.split(".")[0])

    declared = set(module.depends_on)
    missing = {
        owner for sym, owner in provider.items()
        if owner not in declared and sym in referenced
    }
    missing |= (imported & set(built_stems) & set(by_name)) - declared
    missing.discard(module.name)
    return missing


def _safe_read(path: Path) -> str:
    try:
        return path.read_text()
    except OSError:
        return ""
