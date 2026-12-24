# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Build a sandboxed IterativeTDDRunner wired to a target project.

RED/GREEN/REFACTOR execute
inside a rootless Podman container via PythonLanguagePod. Generated code is
committed to config.src_dir / config.test_dir only after it passes inside the
sandbox (pod.commit_to_disk() is gated on the in-container pulse result) --
`ace tdd` never writes or runs LLM-generated code directly on the host.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from acezero.agents.gherkin_feature_bridge import GherkinFeatureBridge
from acezero.agents.iterative_tdd_runner import IterativeResult, IterativeTDDRunner
from acezero.agents.podman_orchestrator import PodmanOrchestrator
from acezero.cli.config import ProjectConfig
from acezero.config.settings import settings
from acezero.plugins import ModelRoutingDecision
from acezero.utils.build_paths import test_file_for
from acezero.utils.llm_client import LLMClient

logger = logging.getLogger(__name__)

# GREEN attempts per cycle when one model does them all (`--model`, or no
# ladder): IterativeTDDRunner's long-standing default, passed explicitly so
# a pinned build's attempt plan has the same length.
_MAX_GREEN_ATTEMPTS = 3

# Characters of rendered collaborator signatures handed to every RED/GREEN
# prompt. Lower-priority modules that would overflow it are dropped.
_COLLABORATOR_CONTEXT_BUDGET = 16_000


@dataclass
class TDDRunHandle:
    """Owns the sandbox container lifecycle for one `ace tdd` invocation."""

    runner: IterativeTDDRunner
    orchestrator: PodmanOrchestrator
    test_dir: Path
    src_dir: Path
    # Set when config.candidate_models had 2+ entries and the model router
    # picked which one runs this build; None when a single fixed model is used.
    routing: ModelRoutingDecision | None = None
    # `ace tdd --impl`: overrides <src_dir>/<stem>.py as the build target.
    impl_file: Path | None = None
    # Used to resolve collaborator modules for the RED prompt.
    project_root: Path | None = None
    edit_files: tuple[Path, ...] = ()
    package_layout: bool = False
    # `ace tdd --test`: overrides the test file test_file_for would choose.
    test_file: Path | None = None
    # features/cognitive_trace.feature part 3: the callers the last
    # collaborator_context rendered, repo-relative, for GREEN's trace.
    caller_modules: list[str] = field(default_factory=list)

    def build_from_feature(
        self, feature_path: Path, requirement: str | None = None, only_scenarios=None,
    ) -> IterativeResult:
        """Run the Gherkin-driven TDD loop for one .feature file.

        Mirrors IterativeTDDRunner.run_from_feature(), except an explicit
        `requirement` (e.g. from --requirement) overrides the one derived
        from the feature file instead of being silently ignored.
        """
        feature_path = Path(feature_path)
        spec = GherkinFeatureBridge.parse(feature_path)
        stem = feature_path.stem
        feature_text = feature_path.read_text(encoding="utf-8")
        impl_file = self.impl_file or self.src_dir / f"{stem}.py"
        dependency_context = self.collaborator_context(feature_text, impl_file)
        return self.runner.run(
            requirement=requirement or spec.as_requirement(),
            gherkin_context=feature_text,
            gherkin_scenarios=spec.scenarios,
            test_file=self._test_file(feature_path),
            impl_file=impl_file,
            dependency_context=dependency_context,
            only_scenarios=only_scenarios,
            caller_modules=list(self.caller_modules),
        )

    def collaborator_context(self, feature_text: str, impl_file: Path) -> str | None:
        """Real constructor/field/method shapes of every project module
        the build touches -- the target, the --edit files, their
        project-local imports, and modules named in the .feature's own
        import lines -- so RED builds collaborator fixtures from the real
        signatures instead of guessing (it has no tools to look them up).
        None when nothing resolves to a project file."""
        from acezero.utils.collaborator_summary import collaborator_modules, summarize_collaborators
        from acezero.utils.test_setup_context import test_setup_context

        owned = [impl_file, *self.edit_files]
        sources = [p.read_text(encoding="utf-8") for p in owned if p.exists()]
        # Priority order under the budget: what the spec names, then the
        # files being edited, then whatever else they import.
        names: list[str] = []
        for group in (
            collaborator_modules([], feature_text, prefix=""),
            [n for p in owned if (n := self._module_name(p)) is not None],
            collaborator_modules(sources, "", prefix=""),
        ):
            names.extend(n for n in group if n not in names)

        resolved: dict[str, str] = {}
        used = 0
        for name in names:
            path = self._module_path(name)
            if path is None or not path.exists():
                continue
            rendered = summarize_collaborators({name: path.read_text(encoding="utf-8")})
            if resolved and used + len(rendered) > _COLLABORATOR_CONTEXT_BUDGET:
                continue
            resolved[name] = path.read_text(encoding="utf-8")
            used += len(rendered)
        summary = summarize_collaborators(resolved) if resolved else ""

        # features/dependency_graph.feature: the modules that import the
        # target, last and within the same budget, so GREEN sees the call
        # sites a change must keep working.
        callers: dict[str, str] = {}
        self.caller_modules = []
        for path in self._callers(impl_file):
            name = self._module_name(path)
            if name is None or name in resolved:
                continue
            source = path.read_text(encoding="utf-8")
            rendered = summarize_collaborators({name: source})
            if used + len(rendered) > _COLLABORATOR_CONTEXT_BUDGET:
                continue
            callers[name] = source
            self.caller_modules.append(self._display(path))
            used += len(rendered)
        caller_summary = summarize_collaborators(callers) if callers else ""

        modules: list[str] = []
        for path in owned:
            if not path.exists():
                continue
            name = self._module_name(path)
            if name is not None and name not in modules:
                modules.append(name)

        test_files: dict[str, str] = {}
        test_root = self.project_root or self.test_dir.parent
        for path in sorted(self.test_dir.rglob("*.py")):
            try:
                relative = path.relative_to(test_root).as_posix()
                test_files[relative] = path.read_text(encoding="utf-8")
            except (OSError, UnicodeError, ValueError):
                continue

        setup_context = test_setup_context(modules, test_files, feature_text)

        blocks = []
        if summary.strip():
            blocks.append(
                "Real API of the project modules this build touches (bodies elided). "
                "Construct every object in your tests EXACTLY as these signatures and "
                "fields require -- every field without a default is required:\n"
                f"```python\n{summary}\n```"
            )
        if caller_summary.strip():
            blocks.append(
                f"Modules that import {self._display(impl_file)} "
                "(their uses must keep working):\n"
                f"```python\n{caller_summary}\n```"
            )
        if setup_context:
            blocks.append(setup_context)
        return "\n\n".join(blocks) or None

    def _callers(self, impl_file: Path) -> list[Path]:
        """The project files importing impl_file directly, from a live scan;
        [] when the scan fails or impl_file is outside the project."""
        from acezero.utils.dependency_graph import neighbourhood, scan

        root = self.project_root or self.src_dir.parent
        try:
            target = impl_file.resolve().relative_to(root.resolve()).as_posix()
            graph = scan(self.src_dir, repo_root=root)
        except (ValueError, OSError):
            return []
        return [
            root / entry["path"]
            for entry in neighbourhood(graph, target, max_depth=1)
            if entry["reason"] == "caller"
        ]

    def _display(self, path: Path) -> str:
        root = self.project_root or self.src_dir.parent
        try:
            return path.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            return path.name

    def _module_name(self, path: Path) -> str | None:
        """Dotted import name of a project file, in this build's layout."""
        try:
            if self.package_layout and self.project_root is not None:
                return ".".join(path.resolve().relative_to(self.project_root.resolve()).with_suffix("").parts)
            return ".".join(path.resolve().relative_to(self.src_dir.resolve()).with_suffix("").parts)
        except ValueError:
            return None

    def _module_path(self, dotted: str) -> Path | None:
        root = self.project_root if self.package_layout else self.src_dir
        if root is None:
            return None
        return root.joinpath(*dotted.split(".")).with_suffix(".py")

    def file_paths_for(self, feature_path: Path) -> tuple[Path, Path]:
        stem = Path(feature_path).stem
        return self._test_file(feature_path), self.impl_file or self.src_dir / f"{stem}.py"

    def _test_file(self, feature_path: Path) -> Path:
        # features/build_paths.feature: one rule for the build, the snapshot
        # and the printed plan. A feature with a run record was built before
        # (part 4), so tests named after its module are its own.
        built_before = self.project_root is not None and (
            self.project_root / ".ace" / "runs" / f"{Path(feature_path).stem}.json"
        ).exists()
        return test_file_for(
            self.test_dir, feature_path, self.impl_file,
            test_file=self.test_file, built_before=built_before,
        )

    def stop(self) -> None:
        self.orchestrator.stop()

    # features/sandbox_lifecycle.feature: `with build_agent(...) as handle:`
    # stops the sandbox however the block ends; exceptions propagate.
    def __enter__(self) -> TDDRunHandle:
        return self

    def __exit__(self, *exc_info) -> None:
        self.stop()


def build_agent(
    config: ProjectConfig,
    skip_learn: bool = False,
    model_ref: str | None = None,
) -> TDDRunHandle:
    """Construct a fully-wired, sandboxed TDDRunHandle for the given project config.

    Model selection, highest precedence first:
      1. model_ref  — an explicit "<provider>/<model>" (the `ace tdd --model` flag),
         pinned for every GREEN attempt; cycles still record their task type
         and attribution
      2. config.model_ladder  — chosen per cycle and climbed within it
         (features/per_cycle_model_routing.feature)
      3. config.candidate_models  — used directly if one, model router plugin if 2+
      4. ACE's settings default (.env)

    The playbook_id comes from config, scoping learned patterns to this project.
    skip_learn=True omits the Reflector/Curator LEARN phase (the old --no-learn).

    Also wires the audit trail, redundancy pre-check, and AST context map --
    capabilities AutonomousTDDAgent had natively that IterativeTDDRunner needs
    handed in explicitly (see tdd_cycle_runner.py's audit_client and
    iterative_tdd_runner.py's redundancy_checker params).

    config.diff_editing (.ace/config.yaml `diff_editing: true`, or `ace tdd
    --diff-editing`) turns on PythonLanguagePod's opt-in SEARCH/REPLACE-block
    GREEN patching instead of always regenerating the whole file --
    default False, unchanged whole-file-regeneration behavior.
    """
    from acezero.agents.cycle_router import CycleRouter, audit_stats_fn
    from acezero.agents.incremental_planner import IncrementalPlanner
    from acezero.agents.podman_runner import PodmanRunner
    from acezero.agents.python_language_pod import PythonLanguagePod
    from acezero.agents.redundancy_checker import RedundancyPreChecker
    from acezero.agents.worker_agent import WorkerAgent
    from acezero.audit.local_client import LocalAuditClient
    from acezero.core.curator.module import Curator
    from acezero.core.reflector.module import Reflector
    from acezero.playbook.manager import PlaybookManager
    from acezero.playbook.seed import open_playbook
    from acezero.utils.context_map import ContextMapBuilder

    audit_client = LocalAuditClient()

    # One client per ref across every ladder (features/phase_routing.feature):
    # a model on two phases' ladders shares its client and its usage meter.
    built_clients: dict[str, object] = {}

    def _client(ref: str):
        if ref not in built_clients:
            built_clients[ref] = llm_client_from_ref(ref)
        return built_clients[ref]

    routing = None
    cycle_router = None
    if model_ref:
        llm_client = llm_client_from_ref(model_ref)
        cycle_router = CycleRouter.pinned(
            _model_id(llm_client), llm_client, attempts=_MAX_GREEN_ATTEMPTS,
        )
    elif config.model_ladder:
        from acezero.audit.local_client import default_local_audit_url

        if config.escalation_model:
            logger.warning(
                "model_ladder is set, so escalation_model %s is not used by ace tdd",
                config.escalation_model,
            )
        # Keyed by the same "<provider>/<model>" id every audit event already
        # uses as actor_id (claude-cli/opus is "claude-cli/claude-cli:opus"),
        # so a rung's history includes its pinned (--model) builds.
        ladder_clients = [_client(ref) for ref in config.model_ladder]
        ladder = [_model_id(client) for client in ladder_clients]
        clients = dict(zip(ladder, ladder_clients, strict=True))
        # The cheapest rung is the build's base client: the planner,
        # Reflector and Curator keep using it.
        llm_client = ladder_clients[0]
        cycle_router = CycleRouter(
            ladder, clients,
            stats_fn=audit_stats_fn(default_local_audit_url().removeprefix("sqlite:///")),
            attempts_per_rung=config.ladder_attempts_per_rung,
            max_attempts=config.ladder_max_attempts,
            min_samples=config.ladder_min_samples,
            threshold=config.ladder_threshold,
            audit_client=audit_client,
            playbook_id=config.playbook_id or None,
            top_rung_cycles=config.top_rung_cycles,
        )
        _print_trace_warnings(config)
    else:
        routing = _route_llm(config, audit_client)
        if routing is not None:
            llm_client = llm_client_from_ref(routing.selected_model)
        elif config.candidate_models:
            # Only without the model router: one candidate is used as-is.
            llm_client = llm_client_from_ref(config.candidate_models[0])
        else:
            llm_client = default_llm_client()

    phase_routing = None
    red_refs = config.phase_models.get("red", [])
    refactor_refs = config.phase_models.get("refactor", [])
    if not model_ref and (red_refs or refactor_refs):
        # `--model` pins every phase; otherwise RED and REFACTOR get their own
        # ladders, keyed by the same "<provider>/<model>" ids as GREEN's.
        base_model = _model_id(llm_client)
        phase_clients = {base_model: llm_client}
        for ref in [*red_refs, *refactor_refs]:
            client = _client(ref)
            phase_clients[_model_id(client)] = client
        phase_routing = {
            "red_ladder": [_model_id(_client(ref)) for ref in red_refs],
            "refactor_ladder": [_model_id(_client(ref)) for ref in refactor_refs],
            "phase_clients": phase_clients,
            "base_model": base_model,
        }

    playbook_manager = PlaybookManager()
    # features/seed_playbook.feature: a new playbook starts from the seed.
    open_playbook(playbook_manager, config.playbook_id)
    # without CGR3 no bullet gets feedback, so eviction would be blind
    playbook_manager.evict_when_full = config.cgr3_retrieval
    playbook_manager.audit_client = audit_client

    # Compact AST signatures of the project's existing source, so GREEN-phase
    # prompts reference relevant functions without pasting whole files.
    context_map = ContextMapBuilder().build(sorted(config.src_dir.rglob("*.py")))

    # opt-in CGR3 retrieval instead of WorkerAgent dumping every
    # strategies_and_hard_rules bullet into every prompt unconditionally.
    retrieval_service = None
    if config.cgr3_retrieval:
        from acezero.retrieval.service import InstitutionalKnowledgeService

        retrieval_service = InstitutionalKnowledgeService(
            playbook_manager=playbook_manager, default_playbook_id=config.playbook_id,
        )

    worker = WorkerAgent(
        llm_client, playbook_manager=playbook_manager, context_map=context_map,
        retrieval_service=retrieval_service, team_id=config.team_id,
        project_id=config.playbook_id, project_path=str(config.project_root),
        playbook_id=config.playbook_id, cognitive_trace=config.cognitive_trace,
        refactor_size_check=config.refactor_size_check,
        red_test_view=config.red_test_view,
    )
    planner = IncrementalPlanner(
        llm_client=llm_client,
        test_dir=config.test_dir,
        src_dir=config.src_dir,
        playbook_manager=playbook_manager,
        playbook_id=config.playbook_id,
        focus_files=list(config.edit_files),
    )
    runner_kwargs = {}
    if config.sandbox_packages:
        from acezero.agents.sandbox_image_builder import ensure_image_with_packages

        runner_kwargs["image"] = ensure_image_with_packages(set(config.sandbox_packages))
    orchestrator = PodmanOrchestrator(runner=PodmanRunner(**runner_kwargs))
    pod = PythonLanguagePod(
        worker, config.project_root, orchestrator, use_patch_mode=config.diff_editing,
        package_layout=config.sandbox_layout == "package", lint_in_cycle=config.lint_in_cycle,
        lint_docstrings=config.lint_docstrings,
        mutation_advice=config.mutation_advice, mutation_limit=config.mutation_limit,
        refactor_size_check=config.refactor_size_check,
        module_patch_check=config.module_patch_check,
        src_dir=config.src_dir, import_allow=tuple(config.import_allow),
        source_packages=_source_package_dirs(config.sandbox_source_packages),
    )

    reflector = curator = learn_gate = None
    if not skip_learn:
        reflector = Reflector(llm_client=llm_client)
        curator = Curator(playbook_manager=playbook_manager, llm_client=llm_client)
        learn_gate = build_learn_gate(config, curator, playbook_manager, audit_client)

    runner = IterativeTDDRunner(
        pod=pod,
        planner=planner,
        max_iterations=config.max_iterations,
        max_green_attempts=_MAX_GREEN_ATTEMPTS,
        playbook_id=config.playbook_id,
        reflector=reflector,
        curator=curator,
        audit_client=audit_client,
        redundancy_checker=RedundancyPreChecker(),
        team_id=config.team_id,
        model_id=_model_id(llm_client),
        task_type="python",
        extra_target_files=config.edit_files,
        learn_gate=learn_gate,
        # per-bullet feedback only means something when CGR3 selected them
        tag_retrieved_bullets=config.cgr3_retrieval,
        cycle_router=cycle_router,
        phase_routing=phase_routing,
    )
    return TDDRunHandle(
        runner=runner,
        orchestrator=orchestrator,
        test_dir=config.test_dir,
        src_dir=config.src_dir,
        routing=routing,
        impl_file=config.impl_file,
        project_root=config.project_root,
        edit_files=tuple(config.edit_files),
        package_layout=config.sandbox_layout == "package",
        test_file=config.test_file,
    )


def _source_package_dirs(names: list[str]) -> list[Path]:
    """Each sandbox_source_packages name's installed package directory
    (features/edit_file_staging.feature part 2)."""
    import importlib

    dirs: list[Path] = []
    for name in names:
        try:
            package = importlib.import_module(name)
        except ImportError:
            package = None
        locations = list(getattr(package, "__path__", None) or [])
        if not locations:
            raise ValueError(f"sandbox_source_packages: {name!r} is not an installed package")
        dirs.append(Path(locations[0]))
    return dirs


def build_learn_gate(config: ProjectConfig, curator, playbook_manager, audit_client):
    """Return the registered curator-mode factory result, or None for standard mode."""
    if config.curator_mode == "standard":
        return None

    from acezero import plugins

    registered_modes = plugins.curator_modes()
    curator_mode = config.curator_mode
    if curator_mode not in registered_modes:
        valid = ("standard", *registered_modes)
        raise ValueError(
            f"curator_mode must be one of {valid}, got {curator_mode!r}"
        )
    factory = registered_modes[curator_mode]
    return factory(config, curator, playbook_manager, audit_client)


# Mirrors the Literal in acezero/config/settings.py::Settings.default_llm_provider.
_VALID_PROVIDERS = frozenset(
    {"ollama", "vllm", "deepseek", "togetherai", "openrouter", "openai", "anthropic"}
)


def _split_model_ref(ref: str) -> tuple[str, str]:
    """Split a "<provider>/<model>" ref. The model half may itself contain
    slashes (e.g. "openrouter/qwen/qwen3-coder:free"). Also accepts the
    special value "claude-cli" (optionally "claude-cli/haiku" etc.) for the
    local Claude Code CLI backend."""
    if ref == "claude-cli" or ref.startswith("claude-cli/"):
        _, _, sub = ref.partition("/")
        return "claude-cli", sub
    provider, sep, model = ref.partition("/")
    if not sep or not model:
        raise ValueError(
            f"model {ref!r} must be '<provider>/<model>' "
            "(e.g. 'openrouter/qwen/qwen3-coder', 'ollama/qwen3-coder:30b', "
            "'claude-cli', 'claude-cli/haiku')"
        )
    if provider not in _VALID_PROVIDERS:
        raise ValueError(
            f"unknown provider {provider!r} in {ref!r} — expected one of: "
            + ", ".join([*sorted(_VALID_PROVIDERS), "claude-cli"])
        )
    return provider, model


def llm_client_from_ref(ref: str):
    """Build an LLM client from a model ref: `<provider>/<model>`, or
    `claude-cli[/<model>]` for the local Claude Code CLI (no API key)."""
    provider, model = _split_model_ref(ref)
    if provider == "claude-cli":
        from acezero.utils.claude_cli_client import ClaudeCliClient

        return ClaudeCliClient(model=model or None)
    return LLMClient(provider=provider, model=model)


def _print_trace_warnings(config: ProjectConfig) -> None:
    """With cognitive_trace on, name the GREEN rungs whose interview failed
    trace_format (features/phase_routing.feature): advice, never a refusal."""
    if not config.cognitive_trace:
        return
    from acezero.interview.runner import saved_profiles
    from acezero.utils.phase_routing import trace_warnings

    try:
        profiles = saved_profiles()
    except Exception as exc:  # noqa: BLE001 -- advice only, never blocks a build
        logger.warning("could not read interview profiles: %s", exc)
        return
    for warning in trace_warnings(config.model_ladder, profiles, trace=True):
        print(f"  warning: {warning}")


def _model_id(llm_client) -> str:
    """The "<provider>/<model>" id a client's audit events are attributed to."""
    return f"{llm_client.provider}/{llm_client.model}"


def _route_llm(config: ProjectConfig, audit_client) -> ModelRoutingDecision | None:
    """Route this run to one of config.candidate_models via the model router plugin.

    Returns None (caller uses the ACE default model) when no candidates are
    configured; a single candidate is selected as-is. Emits a ROUTING_DECISION
    audit event so the choice is visible in the trail, consistent with the
    broker's "humans see everything" design.

    The router is optional and looked up only here. Without it,
    one candidate returns None (the caller uses that candidate directly) and
    two or more raise ValueError: choosing between them needs the router.
    """
    candidates = list(config.candidate_models)
    if not candidates:
        return None

    from acezero import plugins

    router = plugins.model_router()
    if router is None:
        if len(candidates) == 1:
            return None
        raise ValueError(
            f"candidate_models lists {len(candidates)} models; list one, "
            "name one with --model, or use model_ladder"
        )

    from acezero.audit.local_client import default_local_audit_url
    from acezero.audit.schemas import AuditEventType

    decision = router.route(
        candidates,
        task_type="python",
        audit_database_url=default_local_audit_url(),
    )
    try:
        audit_client.emit_simple(
            event_type=AuditEventType.ROUTING_DECISION,
            actor_id=decision.selected_model,
            payload=decision.to_payload(),
            playbook_id=config.playbook_id or None,
        )
    except Exception:  # noqa: BLE001 -- audit is best-effort, never blocks a build
        pass
    return decision


def default_llm_client() -> LLMClient:
    """The LLM client ACE uses when nothing more specific is chosen: provider
    from settings.default_llm_provider, model from that provider's default."""
    provider = settings.default_llm_provider
    return LLMClient(provider=provider, model=_default_model(provider))


def _default_model(provider: str) -> str:
    model_map = {
        "ollama": settings.ollama_default_model,
        "openrouter": settings.openrouter_default_model,
        "anthropic": settings.anthropic_default_model,
        "openai": settings.openai_default_model,
        "deepseek": settings.deepseek_default_model,
        "togetherai": settings.togetherai_default_model,
    }
    return model_map.get(provider, settings.ollama_default_model)
