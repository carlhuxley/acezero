# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""ProjectConfig — loads .ace/config.yaml and auto-detects project layout."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore[assignment]

_VALID_SCOPES = {"local", "global", "both"}
_LEARNING_RECORD_MODES = ("project", "home")
_TEST_DIR_CANDIDATES = ["tests", "test"]
_SRC_DIR_CANDIDATES = ["src", "lib"]


@dataclass
class ProjectConfig:
    project_root: Path
    test_dir: Path
    src_dir: Path
    playbook_scope: str = "both"
    playbook_id: str = ""
    promote_threshold: float = 0.85
    max_iterations: int = 20
    team_id: str | None = None
    # "<provider>/<model>" refs. With 2+, build_agent() routes the run to one
    # of them via the model router plugin; with 0 or 1 the
    # single configured model / ACE default is used unchanged.
    candidate_models: list[str] = field(default_factory=list)
    # Per-cycle model routing (features/per_cycle_model_routing.feature):
    # "<provider>/<model>" refs, cheapest first. Each cycle starts on the
    # cheapest rung its task type's history does not rule out and GREEN
    # climbs the ladder as attempts fail. Takes precedence over
    # candidate_models and escalation_model; empty keeps today's behaviour.
    model_ladder: list[str] = field(default_factory=list)
    ladder_attempts_per_rung: int = 2
    ladder_max_attempts: int = 4
    ladder_min_samples: int = 5
    ladder_threshold: float = 0.5
    # features/phase_routing.feature: a ladder per phase, cheapest first.
    # "green" is model_ladder's newer spelling; "red" and "refactor" give
    # those phases their own models. Empty keeps today's behaviour.
    phase_models: dict[str, list[str]] = field(default_factory=dict)
    # How many cycles of one build may use GREEN's top rung; 0 = no cap.
    top_rung_cycles: int = 0
    # Per-role "<provider>/<model>" refs for `ace project`. Empty
    # string means "not configured" -- cmd_project resolves the fallback
    # chain (architect/worker fall back to the routed/default base model,
    # repair falls back to worker_model, escalation has no fallback and
    # simply stays disabled). Deliberately left as plain strings here, not
    # resolved to a client or defaulted to each other -- this dataclass is a
    # literal reflection of the YAML; fallback resolution happens once, at
    # the wiring layer, not duplicated here too.
    architect_model: str = ""
    worker_model: str = ""
    repair_model: str = ""
    escalation_model: str = ""
    # opt-in SEARCH/REPLACE-block GREEN patching (acezero/utils/patcher.py)
    # instead of whole-file regeneration, once an implementation already
    # exists to patch against. Strictly additive -- False preserves today's
    # whole-file-regeneration behavior unchanged.
    diff_editing: bool = False
    # opt-in CGR3 context-aware retrieval (acezero/retrieval/service.py)
    # instead of WorkerAgent dumping every strategies_and_hard_rules bullet
    # into every prompt unconditionally. Off by default -- a real playbook
    # (one of ACE's own, checked 2026-10) already has 99 bullets in that one
    # section, so this is a real cost/latency tradeoff (an embedding-backed
    # retrieval call per generation instead of a plain dict read), not a
    # free win; an operator opts in once their playbook is large enough
    # for it to matter.
    cgr3_retrieval: bool = False
    # features/cognitive_trace.feature: every GREEN reply must open with a
    # checked <cognitive_trace> block, or the attempt fails TRACE_INVALID.
    # False keeps today's prompts and parsing exactly.
    cognitive_trace: bool = False
    # features/lint_feedback.feature: show REFACTOR ruff's findings on the
    # module each cycle (advice only; findings never fail a phase).
    lint_in_cycle: bool = False
    # features/lint_feedback.feature part 2: at the end of a build, report
    # the docstrings (ruff D100-D107) missing on the lines the build wrote
    # in its implementation files. Off by default.
    lint_docstrings: bool = False
    # features/mutation_advice.feature: after each cycle that changed the
    # implementation, run up to mutation_limit mutants of the lines it wrote
    # against the module's own tests and report the survivors (advice only:
    # never fails a cycle). Off by default.
    mutation_advice: bool = False
    mutation_limit: int = 10
    # features/refactor_size.feature: drop a refactor that makes the code
    # bigger, counted in AST nodes. On by default.
    refactor_size_check: bool = True
    # features/module_patching.feature: reject GREEN and REFACTOR code that
    # sets or deletes an attribute on something it imported. On by default.
    module_patch_check: bool = True
    # features/rule_probes.feature: the model that, after a build, probes each
    # spec rule with inputs the examples don't use (advice only). "" is off.
    rule_probes: str = ""
    # features/red_test_view.feature: RED sees the test file with all but the
    # last two test bodies folded. On by default.
    red_test_view: bool = True
    # existing files `ace tdd --edit` lets GREEN patch alongside the
    # feature's own implementation file (PodSpec.extra_target_files).
    # CLI-only, not read from .ace/config.yaml -- which files a coordinated
    # edit touches is a per-build decision, not a project-wide setting.
    edit_files: list[Path] = field(default_factory=list)
    # LEARN-phase routing: "standard" is core's own mode; other modes come
    # from the acezero.curator_modes plugin point and check their own settings.
    # dream_engine is read for a mode that needs an engine import path
    # ("package.module:attr").
    curator_mode: str = "standard"
    dream_engine: str = ""
    # Sandbox staging: "flat" (default) mounts every file by basename;
    # "package" mounts the real source tree (src_dir: src/ unless
    # .ace/config.yaml sets `src_dir:`) under project-relative paths so a
    # package-structured project (src.* or <pkg>.* imports) can run its own
    # tests.
    # sandbox_packages are pip-installed into a cached image layered on the
    # harness base (sandbox_image_builder) -- e.g. ACE's own sqlalchemy.
    sandbox_layout: str = "flat"
    sandbox_packages: list[str] = field(default_factory=list)
    # Installed packages the project builds on but doesn't contain (e.g. one
    # installed editable from another repository): the pod stages their .py
    # files next to the source tree (features/edit_file_staging.feature
    # part 2). Package layout only.
    sandbox_source_packages: list[str] = field(default_factory=list)
    import_allow: list[str] = field(default_factory=list)
    allowed_packages: list[str] = field(default_factory=list)
    # the module run as `python <entry>.py`. When set, `ace
    # project` requires it to have a top-level main block and assembly runs
    # it as a script. Empty: no entry-module checks.
    entry: str = ""
    license_header: list[str] | None = None
    # features/learning_record.feature: where learn-from-commit's packages
    # and the project's directives live. "project" (default) keeps them in
    # <project>/.ace/; "home" puts them under
    # ACE_HOME/learning/<playbook_id>/.
    learning_record: str = "project"
    # CLI-only (`ace tdd --impl`): build into this existing or new file
    # instead of <src_dir>/<feature stem>.py.
    impl_file: Path | None = None
    # CLI-only (`ace tdd --test`): write the tests to this file instead of
    # the default (acezero/utils/build_paths.py test_file_for).
    test_file: Path | None = None

    def discover_features(self) -> list[Path]:
        """Return all .feature files in <project>/features/, falling back to project root."""
        features_dir = self.project_root / "features"
        if features_dir.is_dir():
            return sorted(features_dir.glob("*.feature"))
        return sorted(self.project_root.glob("*.feature"))

    @classmethod
    def load(cls, project_root: Path) -> ProjectConfig:
        raw: dict = {}
        config_file = project_root / ".ace" / "config.yaml"
        if config_file.exists():
            if yaml is None:
                raise RuntimeError("PyYAML is required to read .ace/config.yaml")
            raw = yaml.safe_load(config_file.read_text()) or {}

        scope = raw.get("playbook", "both")
        if scope not in _VALID_SCOPES:
            raise ValueError(
                f"playbook must be one of {_VALID_SCOPES}, got {scope!r}"
            )

        playbook_id = raw.get("playbook_id", project_root.name)

        curator_mode = raw.get("curator_mode", "standard")
        from acezero import plugins

        registered_modes = plugins.curator_modes()
        valid_modes = ("standard", *registered_modes)
        if curator_mode not in valid_modes:
            raise ValueError(
                f"curator_mode must be one of {valid_modes}, got {curator_mode!r}"
            )
        dream_engine = str(raw.get("dream_engine") or "").strip()
        sandbox_layout = raw.get("sandbox_layout", "flat")
        if sandbox_layout not in ("flat", "package"):
            raise ValueError(
                f"sandbox_layout must be 'flat' or 'package', got {sandbox_layout!r}"
            )
        sandbox_source_packages = _str_list(raw.get("sandbox_source_packages"))
        if sandbox_source_packages and sandbox_layout != "package":
            raise ValueError("sandbox_source_packages needs sandbox_layout: package")
        # features/license_header_stamp.feature: stamped onto the .py files
        # a build creates; refused here, not mid-build, when unusable.
        license_header = raw.get("license_header")
        if license_header is not None:
            from acezero.utils.license_header import validate_header

            problems = validate_header(license_header)
            if problems:
                raise ValueError("license_header: " + "; ".join(problems))
            license_header = list(license_header)

        learning_record = raw.get("learning_record", "project")
        if learning_record not in _LEARNING_RECORD_MODES:
            raise ValueError(
                f"learning_record must be one of {_LEARNING_RECORD_MODES}, "
                f"got {learning_record!r}"
            )

        test_dir = _detect_dir(project_root, _TEST_DIR_CANDIDATES, default="tests")
        src_dir = _src_dir(project_root, raw)

        import_allow = _str_list(raw.get("import_allow", []))
        from acezero.agents.import_filter import DEFAULT_BLOCKLIST

        for name in import_allow:
            if name not in DEFAULT_BLOCKLIST:
                raise ValueError(
                    f"import_allow: {name!r} is not in the import blocklist "
                    f"({', '.join(sorted(DEFAULT_BLOCKLIST))})"
                )

        allowed_packages = _str_list(raw.get("allowed_packages", []))
        for name in allowed_packages:
            if not name.isidentifier():
                raise ValueError(
                    f"allowed_packages: {name!r} is not an import name"
                )

        entry = str(raw.get("entry") or "").strip()
        if entry and not entry.isidentifier():
            raise ValueError(f"entry: {entry!r} is not a module name")

        architect_model = _validate_model_ref("architect_model", raw.get("architect_model", ""))
        worker_model = _validate_model_ref("worker_model", raw.get("worker_model", ""))
        repair_model = _validate_model_ref("repair_model", raw.get("repair_model", ""))
        escalation_model = _validate_model_ref("escalation_model", raw.get("escalation_model", ""))
        model_ladder = _str_list(raw.get("model_ladder"))
        phase_models = _phase_models(raw.get("phase_models"))
        if "green" in phase_models:
            if model_ladder:
                raise ValueError(
                    "model_ladder and phase_models.green are the same setting: give one"
                )
            model_ladder = phase_models["green"]
        if model_ladder:
            from acezero.utils.cycle_routing import validate_ladder

            problems = validate_ladder(model_ladder)
            if problems:
                raise ValueError("model_ladder: " + "; ".join(problems))
            for ref in model_ladder:
                _validate_model_ref("model_ladder", ref)

        config = cls(
            project_root=project_root,
            test_dir=test_dir,
            src_dir=src_dir,
            playbook_scope=scope,
            playbook_id=playbook_id,
            promote_threshold=float(raw.get("promote_threshold", 0.85)),
            max_iterations=int(raw.get("max_iterations", 20)),
            team_id=raw.get("team_id"),
            candidate_models=_str_list(raw.get("candidate_models")),
            model_ladder=model_ladder,
            ladder_attempts_per_rung=int(raw.get("ladder_attempts_per_rung", 2)),
            ladder_max_attempts=int(raw.get("ladder_max_attempts", 4)),
            ladder_min_samples=int(raw.get("ladder_min_samples", 5)),
            ladder_threshold=float(raw.get("ladder_threshold", 0.5)),
            phase_models=phase_models,
            top_rung_cycles=_top_rung_cycles(raw.get("top_rung_cycles", 0)),
            architect_model=architect_model,
            worker_model=worker_model,
            repair_model=repair_model,
            escalation_model=escalation_model,
            diff_editing=bool(raw.get("diff_editing", False)),
            cgr3_retrieval=bool(raw.get("cgr3_retrieval", False)),
            cognitive_trace=bool(raw.get("cognitive_trace", False)),
            lint_in_cycle=bool(raw.get("lint_in_cycle", False)),
            lint_docstrings=bool(raw.get("lint_docstrings", False)),
            mutation_advice=bool(raw.get("mutation_advice", False)),
            mutation_limit=_mutation_limit(raw.get("mutation_limit", 10)),
            refactor_size_check=bool(raw.get("refactor_size_check", True)),
            module_patch_check=bool(raw.get("module_patch_check", True)),
            rule_probes=str(raw.get("rule_probes") or ""),
            red_test_view=bool(raw.get("red_test_view", True)),
            curator_mode=curator_mode,
            dream_engine=dream_engine,
            sandbox_layout=sandbox_layout,
            sandbox_packages=_str_list(raw.get("sandbox_packages")),
            sandbox_source_packages=sandbox_source_packages,
            import_allow=import_allow,
            allowed_packages=allowed_packages,
            entry=entry,
            license_header=license_header,
            learning_record=learning_record,
        )

        if curator_mode != "standard":
            mode = registered_modes[curator_mode]
            if hasattr(mode, "validate"):
                mode.validate(config)
        return config


def _phase_models(value: object) -> dict[str, list[str]]:
    """phase_models (features/phase_routing.feature): {} when unset, else
    each phase's ladder, checked as model_ladder is."""
    if value is None or value == {}:
        return {}
    from acezero.utils.phase_routing import validate_phase_models

    problems = validate_phase_models(value)
    if problems:
        raise ValueError("; ".join(problems))
    for phase, ladder in value.items():
        for ref in ladder:
            _validate_model_ref(f"phase_models.{phase}", ref)
    return {phase: list(ladder) for phase, ladder in value.items()}


def _top_rung_cycles(value: object) -> int:
    """top_rung_cycles: a whole number of cycles, 0 for no cap."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"top_rung_cycles: must be a whole number of at least 0, got {value!r}")
    return value


def _mutation_limit(value: object) -> int:
    """mutation_limit: a whole number of mutants per cycle, at least 1."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"mutation_limit: must be a whole number of at least 1, got {value!r}")
    return value


def _validate_model_ref(field_name: str, value: object) -> str:
    """Validate an optional per-role model ref ("<provider>/<model>" or
    "claude-cli[/<model>]"). Empty/unset means "not configured" and is
    always valid -- validation only applies once a ref is actually given.

    _split_model_ref is imported locally, not at module scope: factory.py
    already imports ProjectConfig at module level, so a module-level import
    the other way would be circular.
    """
    ref = str(value).strip() if value else ""
    if not ref:
        return ""
    from acezero.cli.factory import _split_model_ref

    _split_model_ref(ref)  # raises ValueError with its own message on a bad ref
    return ref


def _str_list(value: object) -> list[str]:
    """Coerce a YAML scalar or sequence into a list of non-empty strings."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    raise ValueError(f"expected a string or list of strings, got {type(value).__name__}")


def _src_dir(project_root: Path, raw: dict) -> Path:
    """The project's source root: `src_dir:` from .ace/config.yaml when set
    (a project-relative path, e.g. `acezero` for ACE itself), else the first
    of src/ or lib/ that exists, else src/."""
    if "src_dir" not in raw:
        return _detect_dir(project_root, _SRC_DIR_CANDIDATES, default="src")
    value = str(raw["src_dir"] or "").strip()
    rel = Path(value)
    if not value or rel.is_absolute() or ".." in rel.parts:
        raise ValueError(
            f"src_dir must be a relative path inside the project, got {raw['src_dir']!r}"
        )
    return project_root / rel


def _detect_dir(root: Path, candidates: list[str], default: str) -> Path:
    for name in candidates:
        candidate = root / name
        if candidate.is_dir():
            return candidate
    return root / default
