# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""ace — CLI entry point for ACEZero."""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

from acezero.utils import git_reader
from acezero.utils.llm_errors import LLMQuotaExhaustedError

logger = logging.getLogger(__name__)

# Distinct from the ordinary "build incomplete" exit 1, so scripts and CI can
# tell "the code failed" from "the provider ran out of quota".
EXIT_QUOTA_EXHAUSTED = 3


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ace",
        description="ACEZero — agentic TDD for your projects",
    )
    from acezero import __version__

    parser.add_argument("--version", action="version", version=f"ace {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # ace tdd
    tdd = sub.add_parser("tdd", help="Build a feature using TDD from a .feature file")
    tdd.add_argument(
        "--project",
        type=Path,
        default=Path("."),
        help="Path to the target project (default: current directory)",
    )
    tdd.add_argument(
        "--feature",
        type=Path,
        default=None,
        help="Path to a .feature file (auto-discovered if omitted)",
    )
    tdd.add_argument(
        "--requirement",
        default=None,
        help="Feature requirement text (extracted from feature file if omitted)",
    )
    tdd.add_argument(
        "--model",
        default=None,
        metavar="PROVIDER/MODEL",
        help=(
            "Override the LLM for this run, e.g. 'openrouter/qwen/qwen3-coder', "
            "'ollama/qwen3-coder:30b', or 'claude-cli' / 'claude-cli/haiku' for the "
            "local Claude Code session (no API key; ~2.5s/call subprocess cost). "
            "Beats .ace/config.yaml candidate_models and the .env default."
        ),
    )
    tdd.add_argument(
        "--playbook-id",
        default=None,
        help="Playbook ID override (default: project directory name)",
    )
    tdd.add_argument(
        "--max-iterations",
        type=int,
        default=None,
        help="Maximum TDD cycles (default from config or 20)",
    )
    tdd.add_argument(
        "--no-learn",
        action="store_true",
        help="Skip the LEARN phase (faster, no playbook updates)",
    )
    tdd.add_argument(
        "--keep-going",
        action="store_true",
        help="When building multiple features, don't stop at the first failure",
    )
    tdd.add_argument(
        "--diff-editing",
        action="store_true",
        help=(
            "Opt in to SEARCH/REPLACE-block GREEN patching instead of always "
            "regenerating the whole file, once an implementation already exists "
            "to patch against (default: off; same as .ace/config.yaml's "
            "diff_editing: true)"
        ),
    )
    tdd.add_argument(
        "--watch",
        action="store_true",
        help=(
            "Open the live mission-control dashboard in this terminal and run "
            "the build as a background worker inside it (requires the "
            "'dashboard' extra: pip install -e .[dashboard]). For a decoupled "
            "sidecar instead, run `ace dashboard` in a separate terminal/pane "
            "and this flag is unnecessary -- the dashboard picks up events from "
            "any ace tdd/ace project run against the same --project."
        ),
    )
    tdd.add_argument(
        "--impl",
        type=Path,
        default=None,
        metavar="FILE",
        help=(
            "Build into this implementation file (existing or new) instead of "
            "<src>/<feature stem>.py -- e.g. to change an existing module. "
            "Relative paths resolve against --project."
        ),
    )
    tdd.add_argument(
        "--test",
        type=Path,
        default=None,
        metavar="FILE",
        help=(
            "Write the tests to this file instead of the default (see "
            "features/build_paths.feature). Relative paths resolve against "
            "--project."
        ),
    )
    tdd.add_argument(
        "--new-module",
        action="store_true",
        help=(
            "Create --impl even though a module with the same file name exists "
            "elsewhere under the source directory"
        ),
    )
    tdd.add_argument(
        "--allow-pinned-text",
        action="store_true",
        help=(
            "Build even when an existing test asserts, with ==, exact text the "
            "spec changes (see features/spec_lint_pinned_text.feature)"
        ),
    )
    tdd.add_argument(
        "--allow-uncovered-rules",
        action="store_true",
        help=(
            "Build even when the spec marks a rule [Rn] that no scenario is "
            "tagged @rule-Rn with (see features/rule_coverage.feature)"
        ),
    )
    tdd.add_argument(
        "--edit",
        type=Path,
        action="append",
        default=[],
        metavar="FILE",
        help=(
            "An existing file GREEN may patch alongside the feature's own "
            "implementation file, in one coordinated multi-file edit. "
            "Repeatable. Relative paths resolve against --project. Implies "
            "--diff-editing; applies from the cycle after the feature's "
            "module first exists."
        ),
    )
    tdd.add_argument(
        "--scenario",
        action="append",
        metavar="NAME",
        help="Build only this scenario (repeatable). Its outcome is merged into the run record.",
    )
    tdd.add_argument(
        "--skip-passed",
        action="store_true",
        help=(
            "Build only the scenarios not recorded as passed in "
            ".ace/runs/<feature>.json: failed ones and ones added since."
        ),
    )
    tdd.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable debug logging",
    )

    # ace project
    proj = sub.add_parser(
        "project",
        help="Decompose a spec into modules and build them in dependency order",
    )
    proj.add_argument(
        "spec", type=Path, nargs="?", default=None,
        help="Path to the project spec file (free text). Omit when using --from-spec-dir.",
    )
    proj.add_argument(
        "--from-spec-dir", type=Path, default=None,
        help="Build from a structured spec directory (contracts/<module>.contract.yml "
             "per module, each stating its own depends_on) instead of a free-text spec "
             "+ LLM decomposition. Mutually exclusive with the positional spec.",
    )
    proj.add_argument(
        "--project", type=Path, default=Path("."),
        help="Target project directory (default: current directory)",
    )
    proj.add_argument(
        "--model", default=None, metavar="PROVIDER/MODEL",
        help=(
            "Override the LLM, e.g. 'openrouter/qwen/qwen3-coder', or 'claude-cli' / "
            "'claude-cli/haiku' for the local Claude Code session (default: .env)"
        ),
    )
    proj.add_argument(
        "--playbook-id",
        default=None,
        help="Playbook to read prior lessons from and write new ones to "
             "(default: project directory name)",
    )
    proj.add_argument(
        "--no-learn",
        action="store_true",
        help="Skip the LEARN phase — no Reflector/Curator, no playbook writes",
    )
    proj.add_argument(
        "--plan-only", action="store_true",
        help="Print the module plan and exit without building",
    )
    proj.add_argument(
        "--yes", "-y", action="store_true",
        help="Skip the 'build these modules?' confirmation prompt",
    )
    proj.add_argument(
        "--resume", action="store_true",
        help="Skip modules that already built successfully; rebuild ones "
             "that previously failed",
    )
    proj.add_argument(
        "--entry", default=None, metavar="MODULE",
        help="The module run as `python MODULE.py` (beats .ace/config.yaml's "
             "entry): it must have a main block, and assembly runs it as a script",
    )
    proj.add_argument(
        "--keep-going", action="store_true",
        help="Don't stop the build at the first module failure",
    )
    proj.add_argument(
        "--diff-editing",
        action="store_true",
        help=(
            "Opt in to SEARCH/REPLACE-block GREEN patching instead of always "
            "regenerating the whole file, once an implementation already exists "
            "to patch against (default: off; same as .ace/config.yaml's "
            "diff_editing: true). A contract-scaffolded module always uses "
            "patch mode regardless of this flag -- its ProtectedShape lock "
            "requires it."
        ),
    )
    proj.add_argument("--verbose", "-v", action="store_true", help="Enable debug logging")

    # ace report
    report = sub.add_parser(
        "report",
        help="Report on recorded build snapshots",
    )
    report.add_argument(
        "--project",
        type=Path,
        default=Path("."),
        help="Path to the target project (default: current directory)",
    )
    report.add_argument(
        "--feature",
        type=Path,
        default=None,
        help="Report only this feature's recorded build",
    )
    report.add_argument(
        "--json",
        action="store_true",
        help="Write reports as a JSON list",
    )

    # ace view
    view = sub.add_parser(
        "view",
        help="Inspect an archived SimulationPod attempt (telemetry, optional video export)",
    )
    view.add_argument(
        "attempt", type=Path,
        help="Path to an archived attempt's .py or .json file (under <src_dir>/attempts/)",
    )
    view.add_argument(
        "--video", action="store_true",
        help="Render a headless .mp4 of this attempt (requires the 'simulation' extra)",
    )
    view.add_argument(
        "--trust-attempt", action="store_true", default=False,
        help="Allow --video to run the archived controller on this machine, outside the sandbox",
    )
    view.add_argument(
        "--output", type=Path, default=None,
        help="Video output path (default: alongside the attempt)",
    )
    view.add_argument(
        "--scenario", default=None,
        help="Override scenario inference (only needed for attempts archived "
             "before telemetry persistence shipped)",
    )
    view.add_argument("--max-steps", type=int, default=None, help="Override the video's step budget")
    view.add_argument(
        "--speed", type=int, default=1,
        help="Capture every Nth step instead of every step (renders roughly "
             "N times faster, accelerated/choppier playback) -- useful for a "
             "long stalled attempt",
    )
    view.add_argument("--verbose", "-v", action="store_true", help="Enable debug logging")

    # ace dashboard
    dash = sub.add_parser(
        "dashboard",
        help="Live mission-control TUI -- sandbox posture, execution stream, "
             "playbook deltas, audit chain (requires the 'dashboard' extra)",
    )
    dash.add_argument(
        "--project", type=Path, default=Path("."),
        help="Project directory to watch for events (default: current directory) "
             "-- must match the --project an ace tdd/ace project run uses",
    )
    dash.add_argument("--verbose", "-v", action="store_true", help="Enable debug logging")

    # ace watch
    watch = sub.add_parser(
        "watch",
        help="Watch builds in a browser: serves this project's build event logs "
             "(.ace/runs/*.events.jsonl) to a page on 127.0.0.1, live or replayed",
    )
    watch.add_argument(
        "--project", type=Path, default=Path("."),
        help="Project whose builds to watch (default: current directory) -- "
             "the --project an ace tdd run uses",
    )
    watch.add_argument(
        "--port", type=int, default=0,
        help="Port on 127.0.0.1 to listen on (default: a free one)",
    )
    watch.add_argument(
        "--no-browser", action="store_true",
        help="Print the page's URL without opening a browser",
    )
    watch.add_argument("--verbose", "-v", action="store_true", help="Enable debug logging")

    # ace interview (features/model_interview.feature, glue)
    interview = sub.add_parser(
        "interview",
        help="Put a model through small tasks, one per skill, and save its profile",
    )
    interview.add_argument("model", nargs="?", help='The model, as "<provider>/<model>"')
    interview.add_argument("--cap", type=float, default=1.0,
                           help="Most to spend, in US dollars (default 1.0)")
    interview.add_argument("--repeat", type=int, default=3,
                           help="Runs of each task, averaged: a model's replies vary (default 3)")
    interview.add_argument("--task", action="append", default=None,
                           help="Run only this task (repeat for more)")
    interview.add_argument("--compare", action="store_true",
                           help="Print the saved profiles side by side, and run nothing")
    interview.add_argument("--verbose", "-v", action="store_true", help="Enable debug logging")

    # ace learn-from-commit
    lfc = sub.add_parser(
        "learn-from-commit",
        help="Package a build's snapshot with the commit that fixed it, for offline learning",
    )
    lfc.add_argument("sha", help="The commit that holds the hand-fixed build output")
    lfc.add_argument(
        "--feature",
        type=Path,
        required=True,
        help="The .feature file the build ran (selects .ace/runs/<stem>.snapshot.json)",
    )
    lfc.add_argument(
        "--project",
        type=Path,
        default=Path("."),
        help="Path to the target project (default: current directory)",
    )
    lfc.add_argument(
        "--out",
        type=Path,
        default=None,
        help=(
            "Directory for the package (default: the project's learning record, "
            "<project>/.ace/ingest/, or ACE_HOME/learning/<playbook_id>/ingest/ "
            "with learning_record: home)"
        ),
    )
    lfc.add_argument(
        "--renamed",
        action="append",
        default=[],
        metavar="OLD=NEW",
        help="Snapshot file OLD is at NEW in the commit; for moves git does not see as renames (repeatable)",
    )
    lfc.add_argument("--verbose", "-v", action="store_true", help="Enable debug logging")

    # ace apply-directive
    apd = sub.add_parser(
        "apply-directive",
        help="Apply a reviewed curation directive to the playbook and write a receipt",
    )
    apd.add_argument(
        "directive", type=Path,
        help=(
            "Path to a <name>.directive.json file (relative paths resolve against --project; "
            "with learning_record: home a bare file name is read from "
            "ACE_HOME/learning/<playbook_id>/directives/)"
        ),
    )
    apd.add_argument(
        "--project",
        type=Path,
        default=Path("."),
        help="Path to the target project (default: current directory)",
    )
    apd.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the planned actions without applying them or writing a receipt",
    )
    apd.add_argument(
        "--yes", "-y",
        action="store_true",
        help="Apply without asking for confirmation",
    )
    apd.add_argument(
        "--expect-sha256",
        default=None,
        metavar="HEX",
        help="Refuse unless the directive file's SHA-256 is HEX, as --dry-run printed it",
    )
    apd.add_argument("--verbose", "-v", action="store_true", help="Enable debug logging")

    # ace setup
    setup = sub.add_parser(
        "setup",
        help="Build the Podman sandbox images ACE runs generated code in "
             "(default: the Python image)",
    )
    for name, what in (
        ("python", "Python projects"),
        ("typescript", "TypeScript projects"),
        ("go", "Go projects"),
        ("rust", "Rust projects"),
        ("simulation", "the PyBullet simulation pod"),
    ):
        setup.add_argument(f"--{name}", action="store_true", help=f"Build the image for {what}")
    setup.add_argument("--all", action="store_true", help="Build every image")
    setup.add_argument(
        "--dry-run", action="store_true",
        help="Check the image definitions and print the podman commands without building",
    )
    setup.add_argument("--verbose", "-v", action="store_true", help="Enable debug logging")

    return parser


def cmd_tdd(args: argparse.Namespace) -> int:
    if getattr(args, "watch", False):
        try:
            from acezero.ui.dashboard import run_dashboard_with_worker
        except ImportError as exc:
            print(
                f"error: --watch requires the 'dashboard' extra "
                f"(pip install -e .[dashboard]): {exc}",
                file=sys.stderr,
            )
            return 1
        return run_dashboard_with_worker(lambda: _run_tdd_build(args), project_root=args.project)
    return _run_tdd_build(args)


def _apply_tdd_paths(args: argparse.Namespace, config, project_root: Path) -> bool:
    """Set --edit, --impl and --test on `config`, resolved against the
    project. False (after printing why) when one is refused."""
    for edit_path in args.edit:
        resolved = (edit_path if edit_path.is_absolute() else project_root / edit_path).resolve()
        if not resolved.is_file():
            print(f"error: --edit file not found: {resolved}", file=sys.stderr)
            return False
        config.edit_files.append(resolved)
    if getattr(args, "impl", None) is not None:
        config.impl_file = (
            args.impl if args.impl.is_absolute() else project_root / args.impl
        ).resolve()
        # features/build_paths.feature part 3: a missing --impl whose file
        # name another module has is usually a wrong path, not a new module.
        if not config.impl_file.exists() and not getattr(args, "new_module", False):
            from acezero.utils.build_paths import impl_refusal

            refusal = impl_refusal(
                config.impl_file, sorted(config.src_dir.rglob("*.py")), project_root
            )
            if refusal is not None:
                print(refusal, file=sys.stderr)
                return False
    if getattr(args, "test", None) is not None:
        config.test_file = (
            args.test if args.test.is_absolute() else project_root / args.test
        ).resolve()
    return True


def _apply_tdd_flags(args: argparse.Namespace, config, project_root: Path) -> bool:
    """Command-line flags beat .ace/config.yaml. False (after printing why)
    when a path flag is refused."""
    if args.playbook_id:
        config.playbook_id = args.playbook_id
    if args.max_iterations:
        config.max_iterations = args.max_iterations
    if args.diff_editing:
        config.diff_editing = True
    if not _apply_tdd_paths(args, config, project_root):
        return False
    if config.edit_files:
        # Multi-file GREEN is SEARCH/REPLACE-only (no whole-file fallback).
        config.diff_editing = True
    return True


def _print_tdd_summary(outcomes: list[tuple[str, bool, int]]) -> None:
    print("\nSummary:")
    for stem, ok, iters in outcomes:
        print(f"  {'✓' if ok else '✗'} {stem}  ({iters} cycle(s))")


def _unknown_scenarios_refused(only_scenarios, features, project_root: Path) -> bool:
    """True (after printing why) when a --scenario name is not in a feature."""
    for feature_path in features if only_scenarios else ():
        names = _scenario_names(feature_path)
        unknown = [name for name in only_scenarios if name not in names]
        if unknown:
            print(f"error: --scenario {', '.join(map(repr, unknown))} not in "
                  f"{_display_path(feature_path, project_root)}; its scenarios are: "
                  f"{', '.join(map(repr, names))}", file=sys.stderr)
            return True
    return False


def _print_tdd_header(args: argparse.Namespace, config, project_root: Path, features) -> None:
    print(f"Project:    {project_root}")
    print(f"Playbook:   {config.playbook_id} ({config.playbook_scope})")
    print(f"Tests →     {config.test_dir.relative_to(project_root)}")
    print(f"Source →    {config.src_dir.relative_to(project_root)}")
    if args.model:
        print(f"Model:      {args.model} (--model override)")
    if config.diff_editing:
        print("Diff edits: on (SEARCH/REPLACE-block GREEN patching)")
    for edit_file in config.edit_files:
        print(f"Also edits: {_display_path(edit_file, project_root)}")
    if len(features) > 1:
        print(f"Features:   {len(features)} — build order: "
              f"{', '.join(f.stem for f in features)}")
    else:
        print(f"Feature:    {_display_path(features[0], project_root)}")
    print()


def _build_tdd_features(
    args: argparse.Namespace, config, project_root: Path, features, only_scenarios, skip_passed,
) -> list[tuple[str, bool, int]]:
    """Build each feature in order; (stem, ok, iterations) per feature built.
    With several features, stops at the first failure unless --keep-going."""
    base_playbook = config.playbook_id
    multi = len(features) > 1
    outcomes: list[tuple[str, bool, int]] = []

    for i, feature_path in enumerate(features, 1):
        if multi:
            print(f"── [{i}/{len(features)}] {_display_path(feature_path, project_root)} ──")
            # Per-feature playbook so learned bullets are scoped to the module.
            config.playbook_id = f"{base_playbook}_{feature_path.stem}"

        ok, iterations = _build_feature(
            config, feature_path,
            # A one-off --requirement override only makes sense for a single build.
            requirement=args.requirement if not multi else None,
            skip_learn=args.no_learn,
            model_ref=args.model,
            only_scenarios=only_scenarios,
            skip_passed=skip_passed,
        )
        outcomes.append((feature_path.stem, ok, iterations))

        if not ok and multi and not args.keep_going:
            print(f"\nstopping: {feature_path.stem} failed "
                  "(use --keep-going to build the rest anyway)", file=sys.stderr)
            break
    return outcomes


def _run_tdd_build(args: argparse.Namespace) -> int:
    """`ace tdd`'s build: settings, checks on the features, then each
    feature's build and a summary."""
    from acezero.cli.config import ProjectConfig

    project_root = args.project.resolve()
    if not project_root.is_dir():
        print(f"error: project directory not found: {project_root}", file=sys.stderr)
        return 1

    from acezero.ui.broadcaster import set_project_root
    set_project_root(project_root)

    config = ProjectConfig.load(project_root)
    if not _apply_tdd_flags(args, config, project_root):
        return 1

    if args.model and not _valid_model_ref(args.model):
        return 1

    # Read with getattr: tests build Namespaces without these.
    only_scenarios = getattr(args, "scenario", None)
    skip_passed = getattr(args, "skip_passed", False)
    if only_scenarios and skip_passed:
        print("error: --scenario and --skip-passed cannot be combined", file=sys.stderr)
        return 1

    features = _resolve_features(args, project_root, config)
    if features is None:
        return 1
    if _refuse_uncovered_rules(features, project_root, getattr(args, "allow_uncovered_rules", False)):
        return 1
    if _refuse_pinned_text(features, project_root, config, getattr(args, "allow_pinned_text", False)):
        return 1
    if _unknown_scenarios_refused(only_scenarios, features, project_root):
        return 1

    _print_tdd_header(args, config, project_root, features)
    outcomes = _build_tdd_features(args, config, project_root, features, only_scenarios, skip_passed)
    if len(features) > 1:
        _print_tdd_summary(outcomes)

    built_all = len(outcomes) == len(features)
    return 0 if built_all and all(ok for _, ok, _ in outcomes) else 1


def _refuse_uncovered_rules(features, project_root: Path, allow: bool) -> bool:
    """features/rule_coverage.feature: True (after printing why) when a
    feature marks a rule [Rn] no scenario is tagged @rule-Rn with, unless
    allow; a rule stated twice is refused either way. A feature without
    markers is never refused."""
    from acezero.utils.rule_coverage import coverage_refusal, rule_coverage

    refused = False
    for feature_path in features:
        shown = _display_path(feature_path, project_root)
        try:
            coverage = rule_coverage(Path(feature_path).read_text(encoding="utf-8"))
        except ValueError as exc:
            print(f"error: {shown}: {exc}", file=sys.stderr)
            refused = True
            continue
        refusal = coverage_refusal(coverage, str(shown))
        if refusal is not None and not allow:
            print(refusal, file=sys.stderr)
            refused = True
    return refused


def _refuse_pinned_text(features, project_root: Path, config, allow: bool) -> bool:
    """features/spec_lint_pinned_text.feature part 2: True (after printing
    why) when an existing test asserts, with ==, exact text a feature
    changes in a module this build targets, unless allow (which prints the
    same text and builds). Hand-written: ACE's sandbox cannot import
    acezero.cli.main."""
    from acezero.utils.spec_lint import (
        module_for_path,
        pinned_text_findings,
        pinned_text_refusal,
    )

    test_files = {}
    for test_path in sorted(config.test_dir.rglob("*.py")):
        try:
            test_files[test_path.resolve().relative_to(project_root).as_posix()] = test_path.read_text(
                encoding="utf-8"
            )
        except (OSError, UnicodeDecodeError, ValueError):
            continue

    refused = False
    for feature_path in features:
        impl_file = config.impl_file or config.src_dir / f"{Path(feature_path).stem}.py"
        modules = []
        for target in [impl_file, *config.edit_files]:
            if not target.is_file():
                continue
            try:
                relative = target.resolve().relative_to(project_root).as_posix()
            except ValueError:
                continue
            module = module_for_path(relative)
            if module is not None and module not in modules:
                modules.append(module)
        if not modules:
            continue

        feature_text = Path(feature_path).read_text(encoding="utf-8")
        findings = []
        for module in modules:
            for finding in pinned_text_findings(feature_text, test_files, module):
                if finding not in findings:
                    findings.append(finding)

        refusal = pinned_text_refusal(findings, str(_display_path(feature_path, project_root)))
        if refusal is not None:
            print(refusal, file=sys.stderr)
            if not allow:
                refused = True
    return refused


def _display_path(path: Path, project_root: Path) -> Path | str:
    """`path` relative to `project_root` for a terminal-friendly display, or
    the absolute path unchanged when it isn't under project_root at all --
    e.g. --feature pointing at a spec file that lives outside --project
    (building into a scratch directory from a real repo's spec). Path.
    relative_to() raises ValueError in that case; this is display-only, not
    worth failing the whole build over."""
    try:
        return path.relative_to(project_root)
    except ValueError:
        return path


def _resolve_features(args, project_root: Path, config) -> list[Path] | None:
    """The ordered list of .feature files to build, or None on a fatal error.

    An explicit --feature is always a single build. Otherwise every discovered
    feature is built, in dependency order (see _order_features).
    """
    if args.feature is not None:
        feature_path = args.feature
        if not feature_path.is_absolute():
            feature_path = project_root / feature_path
        feature_path = feature_path.resolve()
        if not feature_path.exists():
            print(f"error: feature file not found: {feature_path}", file=sys.stderr)
            return None
        return [feature_path]

    candidates = config.discover_features()
    if not candidates:
        print(
            "error: no .feature files found. "
            "Put them in <project>/features/ or pass --feature",
            file=sys.stderr,
        )
        return None
    return _order_features(candidates)


def _order_features(features: list[Path]) -> list[Path] | None:
    """Order features by their `@depends_on(...)` tags (lexical when none)."""
    from acezero.agents.gherkin_feature_bridge import parse_depends_on
    from acezero.utils.topo import DependencyError, topo_order

    by_stem = {f.stem: f for f in features}
    deps = {stem: d for stem, path in by_stem.items() if (d := parse_depends_on(path))}
    if not deps:
        return sorted(features, key=lambda p: p.stem)
    try:
        order = topo_order(sorted(by_stem), deps)
    except DependencyError as exc:
        print(f"error: feature build order — {exc}", file=sys.stderr)
        return None
    return [by_stem[s] for s in order]


def _valid_model_ref(ref: str) -> bool:
    from acezero.cli.factory import _split_model_ref

    try:
        _split_model_ref(ref)
        return True
    except ValueError as exc:
        print(f"error: --model {exc}", file=sys.stderr)
        return False


def _scenario_names(feature_path: Path) -> list[str]:
    from acezero.agents.gherkin_feature_bridge import GherkinFeatureBridge

    return [scenario.name for scenario in GherkinFeatureBridge.parse(feature_path).scenarios]


def _run_record_path(project_root: Path, feature_path: Path) -> Path:
    return project_root / ".ace" / "runs" / f"{feature_path.stem}.json"


def _recorded_statuses(record_path: Path) -> dict[str, str]:
    """Scenario name -> "passed"/"failed" from a run record; {} when the
    record is missing or unreadable."""
    try:
        record = json.loads(record_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    scenarios = record.get("scenarios") if isinstance(record, dict) else None
    return scenarios if isinstance(scenarios, dict) else {}


def _write_run_record(
    project_root: Path, feature_path: Path, outcomes: dict[str, bool], *, lint: list | None = None,
) -> None:
    """Merge this run's scenario outcomes into .ace/runs/<stem>.json: names
    run this time are overwritten, every other name keeps its old status.
    lint, when given, is this build's remaining ruff findings."""
    record_path = _run_record_path(project_root, feature_path)
    scenarios = _recorded_statuses(record_path)
    scenarios.update({name: "passed" if ok else "failed" for name, ok in outcomes.items()})
    record = {
        "feature": Path(_display_path(feature_path, project_root)).as_posix(),
        "scenarios": scenarios,
    }
    if lint is not None:
        record["lint"] = lint
    record_path.parent.mkdir(parents=True, exist_ok=True)
    record_path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")


class _TerminalProgress:
    """IterativeTDDRunner's progress hook for `ace tdd`: a line on stdout as
    each scenario's cycle starts and another as it ends, so a build that is
    working does not look stuck (features/cycle_progress.feature)."""

    def started(self, position: int, total: int | None, name: str) -> None:
        from acezero.cli.progress import cycle_started

        print(cycle_started(position, total, name), flush=True)

    def pre_build(self, result) -> None:
        if result.passed:
            print(f"Pre-build check: passed ({result.output})", flush=True)
        else:
            print(f"Pre-build check: failed\n{result.error}", flush=True)

    def finished(self, outcome: str, *, seconds: float, cycle=None, detail: str | None = None) -> None:
        from acezero.cli.progress import cycle_finished
        from acezero.utils.build_cost import cycle_cost

        usage = cycle_cost(cycle.token_usage) if cycle is not None else {}
        print(cycle_finished(
            outcome,
            seconds=seconds,
            green_attempts=cycle.green_attempts if cycle is not None else 0,
            cost_usd=usage.get("cost_usd"),
            priced_calls=usage.get("priced_calls", 0),
            llm_calls=usage.get("llm_calls", 0),
            detail=detail,
        ), flush=True)


class _LoggedProgress(_TerminalProgress):
    """_TerminalProgress that also writes each scenario's
    start and end to the build event log (build_events.feature's
    scenario_start and scenario_end), so ace watch can show "scenario 3 of
    7" and the passed share."""

    def __init__(self, events) -> None:
        self._events = events
        self._current: tuple[int, int | None, str] | None = None

    def started(self, position: int, total: int | None, name: str) -> None:
        super().started(position, total, name)
        self._current = (position, total, name)
        self._events.emit("scenario_start", scenario=name, data={"position": position, "total": total})

    def finished(self, outcome: str, *, seconds: float, cycle=None, detail: str | None = None) -> None:
        super().finished(outcome, seconds=seconds, cycle=cycle, detail=detail)
        from acezero.utils.build_cost import cycle_cost

        position, total, name = self._current or (None, None, None)
        usage = cycle_cost(cycle.token_usage) if cycle is not None else {}
        self._events.emit("scenario_end", scenario=name, data={
            "position": position,
            "total": total,
            "outcome": outcome,
            "seconds": round(seconds, 3),
            "green_attempts": cycle.green_attempts if cycle is not None else 0,
            "cost_usd": usage.get("cost_usd"),
            "detail": detail,
        })


def _build_step(events, stage: str, step: str, passed: bool | None, detail: str, **fields) -> None:
    """One build_step event (build_events.feature's header)."""
    events.emit("build_step", data={"stage": stage, "step": step, "passed": passed, "detail": detail, **fields})


def _playbook_stats(handle, playbook_id: str | None) -> dict:
    """The build's playbook: rule count, curated rules served and those over
    the curated character budget. Best-effort through the worker GREEN uses
    (the handle exposes no playbook); None values when it cannot be read."""
    stats: dict = {"playbook_id": playbook_id, "rules": None, "curated_served": None, "over_budget": None}
    try:
        from acezero.playbook.manager import rule_view
        from acezero.utils.curated_rules import curated_guidance

        worker = handle.runner._pod._worker
        playbook = worker._playbook_manager.get_playbook(playbook_id)
        bullets = [b for section in playbook.sections.values() for b in section]
        guidance = curated_guidance([rule_view(b) for b in bullets])
        stats.update(
            rules=len(bullets),
            curated_served=len(guidance["served"]),
            over_budget=list(guidance["overflow"]),
        )
    except Exception:  # noqa: BLE001 -- a statistic never stops a build
        pass
    return stats


def _prepare_steps(events, config, handle, feature_path: Path, model_ref, only_scenarios, skipped_passed) -> None:
    """The steps before the first scenario, as build_step
    events. The spec checks ran before the build started; a build they
    refuse writes no log yet."""
    _build_step(events, "prepare", "spec checks", True,
                "every rule has a scenario; no pinned test text changed")
    names = _scenario_names(feature_path)
    to_run = [n for n in names if not only_scenarios or n in only_scenarios]
    _build_step(events, "prepare", "scenarios", None,
                f"{len(to_run)} of {len(names)} to run"
                + (f"; {len(skipped_passed)} passed last run" if skipped_passed else ""),
                all=names, to_run=to_run, skipped_passed=list(skipped_passed))
    routing = handle.routing.summary_line() if handle.routing is not None else None
    _build_step(events, "prepare", "models", None, routing or (model_ref or "default model"))
    stats = _playbook_stats(handle, config.playbook_id)
    over = stats["over_budget"]
    _build_step(events, "prepare", "playbook", None,
                f"{stats['rules']} rules, {stats['curated_served']} curated served"
                + (f", over the curated budget: {', '.join(over)}" if over else "")
                if stats["rules"] is not None else f"{config.playbook_id} (not read)",
                **stats)
    try:
        test_file, impl_file = handle.file_paths_for(feature_path)
        context = handle.collaborator_context(feature_path.read_text(encoding="utf-8"), impl_file)
    except Exception:  # noqa: BLE001 -- a statistic never stops a build
        context = None
    _build_step(events, "prepare", "context", None,
                f"collaborator context {len(context or '')} chars"
                + (f", callers: {', '.join(handle.caller_modules)}" if handle.caller_modules else ""),
                chars=len(context or ""), callers=list(handle.caller_modules))


def _build_feature(
    config, feature_path: Path, *, requirement: str | None, skip_learn: bool,
    model_ref: str | None = None, only_scenarios: list[str] | None = None,
    skip_passed: bool = False,
) -> tuple[bool, int]:
    from acezero.cli.factory import build_agent
    from acezero.utils.commit_delta import now_timestamp

    record_path = _run_record_path(config.project_root, feature_path)
    skipped_passed: list[str] = []
    if skip_passed and record_path.exists():
        recorded = _recorded_statuses(record_path)
        names = _scenario_names(feature_path)
        only_scenarios = [name for name in names if recorded.get(name) != "passed"]
        skipped_passed = [name for name in names if recorded.get(name) == "passed"]
        if not only_scenarios:
            print(f"  Nothing to run: all {len(names)} scenario(s) passed last run")
            return True, 0

    handle = build_agent(config, skip_learn=skip_learn, model_ref=model_ref)
    handle.runner.progress = _TerminalProgress()
    if handle.routing is not None:
        print(handle.routing.summary_line())
    snapshot_files = _snapshot_files(config, handle.file_paths_for(feature_path))
    base_commit = git_reader.head_commit(config.project_root)
    started_at = now_timestamp()
    before = {key: _read_or_none(path) for key, path in snapshot_files.items()}
    events = _open_build_events(
        config, feature_path, handle, model_ref=model_ref, base_commit=base_commit,
        only_scenarios=only_scenarios,
    )
    handle.runner.progress = _LoggedProgress(events)
    _prepare_steps(events, config, handle, feature_path, model_ref, only_scenarios, skipped_passed)
    try:
        # requirement=None lets build_from_feature derive it from the Gherkin
        # file itself (title + scenarios); --requirement overrides that.
        result = handle.build_from_feature(
            feature_path, requirement=requirement, only_scenarios=only_scenarios,
        )
        events.emit("build_end", data={
            "success": bool(result.success), "iterations": result.iterations,
        })
        built = {key: _read_or_none(path) for key, path in snapshot_files.items()}
        # Before the snapshot, so it holds the cleaned files.
        lint = _finish_build_files(
            config, handle.file_paths_for(feature_path), snapshot_files, before=before,
            fix=bool(result.success),
        )
        stamped = sorted(
            key for key, path in snapshot_files.items()
            if built[key] is not None and _read_or_none(path) is not None
            and config.license_header is not None
            and not built[key].startswith(config.license_header[0])
            and _read_or_none(path).startswith(config.license_header[0])
        )
        _build_step(events, "finish", "headers", None,
                    f"stamped {len(stamped)} file(s)" if stamped else "no file needed a header",
                    files=stamped)
        _build_step(events, "finish", "lint", None if lint is None else not lint,
                    "no ruff, or no file to lint" if lint is None else f"{len(lint)} finding(s) left",
                    findings=lint or [])
        # features/mutation_advice.feature (glue): the build's survivors.
        mutation_findings = getattr(handle.runner._pod, "mutation_findings", None)
        if config.mutation_advice and mutation_findings is not None:
            _report_mutations(handle.runner._pod, mutation_findings, events)
        if result.success:
            after_lint = {key: _read_or_none(path) for key, path in snapshot_files.items()}
            lint = _recheck_lint_fixes(
                config, handle, feature_path, snapshot_files, built, lint, before,
            )
            changed = sorted(k for k in snapshot_files if after_lint[k] != built[k])
            reverted = sorted(k for k in changed if _read_or_none(snapshot_files[k]) != after_lint[k])
            _build_step(events, "finish", "recheck", None if not changed else not reverted,
                        "lint changed nothing" if not changed
                        else ("tests pass after the lint fixes" if not reverted
                              else f"lint fixes broke the tests; reverted {len(reverted)} file(s)"),
                        changed=changed, reverted=reverted)
            if config.rule_probes:
                _report_rule_probes(config, handle, feature_path, events)
    except BaseException:
        handle.stop()
        events.close()
        raise
    handle.stop()

    snapshot = {
        "feature": Path(_display_path(feature_path, config.project_root)).as_posix(),
        "base_commit": base_commit,
        "started_at": started_at,
        "finished_at": now_timestamp(),
        "success": bool(result.success),
        "playbook_id": config.playbook_id,
        "model": model_ref,
        "files": {
            key: {"before": before[key], "after": _read_or_none(path)}
            for key, path in snapshot_files.items()
        },
    }
    # features/build_report_cli.feature part 2: the build's cost and attempts,
    # kept with its snapshot so `ace report` has them even without the audit DB.
    from acezero.utils.build_cost import build_totals, format_totals

    snapshot["totals"] = totals = build_totals(_build_cycles(snapshot))
    _write_build_snapshot(config.project_root, feature_path, snapshot)

    # A dict only: the MagicMock results in tests have no real outcomes.
    if isinstance(result.scenario_outcomes, dict):
        _write_run_record(config.project_root, feature_path, result.scenario_outcomes, lint=lint)
    _build_step(events, "finish", "record", None, "build record and snapshot written",
                record=_display_path(record_path, config.project_root).__str__(),
                snapshot=_display_path(_snapshot_path(config.project_root, feature_path),
                                       config.project_root).__str__())
    events.close()

    if isinstance(result.pre_build_error, str) and result.pre_build_error:
        return False, result.iterations

    test_file, impl_file = handle.file_paths_for(feature_path)
    print()
    print(f"  {'Done' if result.success else 'Incomplete'} — {result.iterations} cycle(s)")
    print(f"    test:            {test_file}")
    print(f"    implementation:  {impl_file}")
    print(f"    cost:            {format_totals(totals)}")
    return result.success, result.iterations


def _open_build_events(
    config, feature_path: Path, handle, *, model_ref, base_commit, only_scenarios,
):
    """Open this feature's build event log under the project's
    .ace/runs/, hand it to the runner so every cycle writes its phases and
    code to it (features/cycle_events.feature), and record the build's
    start. The log never raises on a filesystem error; it disables itself."""
    from acezero.ui.build_events import BuildEventLog

    events = BuildEventLog(config.project_root, feature_path.stem)
    handle.runner.event_log = events
    test_file, impl_file = handle.file_paths_for(feature_path)
    events.emit("build_start", data={
        "feature": Path(_display_path(feature_path, config.project_root)).as_posix(),
        "test": Path(_display_path(test_file, config.project_root)).as_posix(),
        "implementation": Path(_display_path(impl_file, config.project_root)).as_posix(),
        "model": model_ref,
        "playbook_id": config.playbook_id,
        "base_commit": base_commit,
        "only_scenarios": only_scenarios,
        "issues": _feature_issue_numbers(feature_path),
        "issue_url": _issue_url_base(config.project_root),
    })
    return events


_ISSUE_REF = re.compile(r"(?<![\w/#])#(\d+)\b")


def _feature_issue_numbers(feature_path: Path) -> list[int]:
    """The issues a feature's header names, as "#7" in its comment
    lines before the Feature: line, in order of first mention. A reference
    to another repository ("other-repo#N") is not counted."""
    try:
        text = feature_path.read_text(encoding="utf-8")
    except OSError:
        return []
    numbers: list[int] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("Feature:"):
            break
        if not stripped.startswith("#"):
            continue
        for match in _ISSUE_REF.finditer(stripped[1:]):
            number = int(match.group(1))
            if number > 0 and number not in numbers:
                numbers.append(number)
    return numbers


def _issue_url_base(project_root: Path) -> str | None:
    """"https://github.com/<owner>/<repo>/issues/" for a GitHub origin
    remote (https or ssh form), so ace watch can link the issue numbers;
    None for any other remote or none."""
    remote = (git_reader._git(project_root, "config", "--get", "remote.origin.url") or "").strip()
    match = re.fullmatch(
        r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
        r"([\w.-]+)/([\w.-]+?)(?:\.git)?/?",
        remote,
    )
    if match is None:
        return None
    return f"https://github.com/{match.group(1)}/{match.group(2)}/issues/"


def _finish_build_files(
    config, build_paths, snapshot_files, before=None, *, fix: bool = True,
) -> list[dict] | None:
    """features/lint_feedback.feature, at the end of every build: the test
    file's star import (the pod's _ensure_test_import, load-bearing during
    the build) becomes explicit names, then ruff's safe fixes are applied to
    the build's files. Before both, when the project sets license_header,
    the .py files the build created or took the header from are stamped
    (before: the files' text when the build started). With
    config.lint_docstrings, the build's implementation files are also
    checked for the docstrings it left missing (part 2). Returns the
    findings left, printed here, or None when the project has no ruff or
    the build left no file to lint."""
    from acezero.utils.license_header import should_stamp, stamp
    from acezero.utils.lint_feedback import (
        DOCSTRING_CODES,
        explicit_imports,
        new_docstring_findings,
    )
    from acezero.utils.ruff_runner import run_ruff

    # features/license_header_stamp.feature: first, so ruff and the
    # snapshot see the stamped files, and even when the project has no ruff.
    stamped = 0
    if before is not None and config.license_header is not None:
        for key, path in snapshot_files.items():
            if not path.is_file():
                continue
            content = path.read_text()
            if should_stamp(key, before.get(key), content, config.license_header):
                path.write_text(stamp(content, config.license_header))
                stamped += 1
    if stamped:
        print(f"  Licence header: stamped {stamped} file(s)")

    test_file, impl_file = (Path(p) for p in build_paths)
    if test_file.is_file() and impl_file.is_file():
        test_code, module_source = test_file.read_text(), impl_file.read_text()
        cleaned = test_code
        for module_name in _module_names(config.project_root, impl_file):
            cleaned = explicit_imports(cleaned, module_name, module_source)
        if cleaned != test_code:
            test_file.write_text(cleaned)

    remaining: list[dict] = []
    linted = 0
    for key, path in snapshot_files.items():
        if not path.is_file():
            continue
        linted += 1
        code = path.read_text()
        result = run_ruff(config.project_root, key, code, fix=fix)
        if result is None:
            return None
        findings, fixed = result
        if fixed and fixed != code:
            path.write_text(fixed)
        if config.lint_docstrings and _is_implementation_file(config, key, path):
            final = path.read_text()
            docs = run_ruff(config.project_root, key, final, select=DOCSTRING_CODES)
            if docs is not None:
                prior = before.get(key) if before is not None else None
                findings = findings + new_docstring_findings(docs[0], prior, final)
        remaining += [
            {"path": key, "line": f["line"], "code": f["code"], "message": f["message"]}
            for f in findings
        ]
    if not linted:
        return None
    print(f"  Lint: {len(remaining)} finding(s) left")
    for f in remaining:
        print(f"    {f['path']}:{f['line']}: {f['code']} {f['message']}")
    return remaining


def _is_implementation_file(config, key: str, path: Path) -> bool:
    """A .py file of the build that is not a test: not under the test
    directory, and not named test_*.py or *_test.py."""
    name = Path(key).name
    if not name.endswith(".py") or name.startswith("test_") or name.endswith("_test.py"):
        return False
    try:
        path.resolve().relative_to(Path(config.test_dir).resolve())
    except ValueError:
        return True
    return False


def _recheck_lint_fixes(
    config, handle, feature_path: Path, snapshot_files, built, lint, before,
) -> list[dict] | None:
    """Recheck lint-changed build files and restore them if the recheck fails."""
    changed = [
        key for key, path in snapshot_files.items()
        if _read_or_none(path) != built[key]
    ]
    if not changed:
        return lint

    test_file, impl_file = handle.file_paths_for(feature_path)
    result = handle.runner.recheck(test_file, impl_file)
    recheck_failed = result is not None and result.passed is False
    if not recheck_failed:
        return lint

    from acezero.utils.license_header import should_stamp, stamp
    from acezero.utils.ruff_runner import run_ruff

    for key in changed:
        path = snapshot_files[key]
        content = built[key]
        if content is None:
            path.unlink(missing_ok=True)
        else:
            path.write_text(content)
            if (
                config.license_header is not None
                and should_stamp(key, before.get(key), content, config.license_header)
            ):
                path.write_text(stamp(content, config.license_header))

    print(
        f"  Lint fixes failed the build's tests; reverted {len(changed)} file(s): "
        f"{', '.join(sorted(changed))}"
    )
    if result.error:
        print(result.error)

    remaining: list[dict] = []
    for key in sorted(snapshot_files):
        path = snapshot_files[key]
        if not path.is_file():
            continue
        lint_result = run_ruff(
            config.project_root, key, path.read_text(), fix=False,
        )
        if lint_result is None:
            return None
        findings, _ = lint_result
        remaining += [
            {"path": key, "line": f["line"], "code": f["code"], "message": f["message"]}
            for f in findings
        ]
    return remaining


def _module_names(project_root: Path, impl_file: Path) -> list[str]:
    """The names _ensure_test_import may have used for impl_file: its dotted
    project-relative path (package layout) and its stem (flat layout)."""
    names = []
    try:
        rel = impl_file.resolve().relative_to(Path(project_root).resolve()).with_suffix("")
        names.append(".".join(rel.parts))
    except ValueError:
        pass
    names.append(impl_file.stem)
    return names


def _snapshot_files(config, build_paths) -> dict[str, Path]:
    """Snapshot key (project-relative posix path, or absolute when outside
    the project) -> absolute path, for the build's test, impl and --edit files."""
    files: dict[str, Path] = {}
    for path in [*build_paths, *config.edit_files]:
        path = Path(path)
        if not path.is_absolute():
            path = config.project_root / path
        files[Path(_display_path(path, config.project_root)).as_posix()] = path
    return dict(sorted(files.items()))


def _read_or_none(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None


def _snapshot_path(project_root: Path, feature_path: Path) -> Path:
    return project_root / ".ace" / "runs" / f"{feature_path.stem}.snapshot.json"


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _write_build_snapshot(project_root: Path, feature_path: Path, snapshot: dict) -> None:
    """Write .ace/runs/<stem>.snapshot.json and .ace/runs/<stem>.patch -- ACE's
    raw output, kept so `ace learn-from-commit` can diff it against the commit."""
    from acezero.utils.commit_delta import generated_patch

    snapshot_path = _snapshot_path(project_root, feature_path)
    _write_json(snapshot_path, snapshot)
    snapshot_path.with_name(f"{feature_path.stem}.patch").write_text(
        generated_patch(snapshot["files"]), encoding="utf-8",
    )


def _build_cycles(snapshot: dict) -> list[dict]:
    """Return completed-cycle payloads for a snapshot, ordered by timestamp."""
    from acezero.audit.local_client import default_local_audit_url
    from acezero.utils.commit_delta import learned_events

    audit_database_path = Path(default_local_audit_url().removeprefix("sqlite:///"))
    if not audit_database_path.exists():
        return []
    events = learned_events(
        str(audit_database_path),
        snapshot["playbook_id"],
        snapshot["started_at"],
        snapshot["finished_at"],
    )

    completed_cycles = []
    for event in events:
        if event.get("event_type") == "CYCLE_COMPLETED":
            completed_cycles.append(event["payload"])
    return completed_cycles


def _snapshot_current_files(snapshot: dict, project_root: Path) -> dict[str, str | None]:
    """Read each snapshotted path, retaining missing files as None."""
    current_files = {}
    for file_name in snapshot["files"]:
        path = Path(file_name)
        if not path.is_absolute():
            path = project_root / path
        current_files[file_name] = path.read_text(encoding="utf-8") if path.exists() else None
    return current_files


def _read_report_snapshot(snapshot_path: Path):
    """Read a report snapshot, printing a path-specific error if it fails."""
    try:
        return True, json.loads(snapshot_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"error: could not read {snapshot_path}: {exc}", file=sys.stderr)
        return False, None


def cmd_report(args: argparse.Namespace) -> int:
    """Print reports for recorded build snapshots."""
    from acezero.utils import build_cost

    project_root = args.project.resolve()
    runs_dir = project_root / ".ace" / "runs"

    if args.feature is not None:
        feature_path = args.feature
        snapshot_path = _snapshot_path(project_root, feature_path)
        if not snapshot_path.exists():
            print(
                f"error: no snapshot for {feature_path} at {snapshot_path}; "
                "run `ace tdd --feature` first",
                file=sys.stderr,
            )
            return 1
        snapshot_paths = [snapshot_path]
    else:
        snapshot_paths = sorted(runs_dir.glob("*.snapshot.json"), key=lambda path: path.name)
        if not snapshot_paths:
            print(f"error: no builds recorded under {runs_dir}", file=sys.stderr)
            return 1

    # build_cost expects a naive timestamp representing UTC.
    report_time = datetime.now(UTC).replace(tzinfo=None)
    reports = []
    for snapshot_path in snapshot_paths:
        loaded, snapshot = _read_report_snapshot(snapshot_path)
        if not loaded:
            return 1
        current_files = _snapshot_current_files(snapshot, project_root)
        reports.append(build_cost.feature_report(
            snapshot, _build_cycles(snapshot), current_files, now=report_time,
        ))

    if args.json:
        print(json.dumps(reports, indent=2))
    else:
        formatted_reports = [build_cost.format_report(report) for report in reports]
        print("\n\n".join(formatted_reports))
    return 0


def _top_imports(source: str) -> str:
    """The module-level import statements of `source`, one a line."""
    import ast

    tree = ast.parse(source)
    return "".join(
        ast.get_source_segment(source, node) + "\n"
        for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom))
    )


def _report_rule_probes(config, handle, feature_path: Path, events) -> None:
    """features/rule_probes.feature (glue): one call to the configured model
    for a probe test per spec rule, run once in the sandbox, and the rules
    whose probe did not pass printed and kept as the "rule probes" finish
    step. Advice only: any failure is logged, and the build is unchanged."""
    from acezero.agents.language_pod import PodSpec
    from acezero.cli.factory import llm_client_from_ref
    from acezero.utils import rule_probes
    from acezero.utils.rule_coverage import parse_rules

    try:
        feature_text = feature_path.read_text()
        rules = parse_rules(feature_text)
        test_file, impl_file = handle.file_paths_for(feature_path)
        if not rules or not impl_file.exists() or not test_file.exists():
            return
        prompt = rule_probes.probe_prompt(
            rules, Path(_display_path(impl_file, config.project_root)).as_posix(), impl_file.read_text(),
            rule_probes.example_inputs(feature_text), _top_imports(test_file.read_text()),
        )
        reply = llm_client_from_ref(config.rule_probes).generate(prompt)["content"]
        probes = rule_probes.parse_probes(reply, [rule["id"] for rule in rules])
        spec = PodSpec(feature_requirement="", test_file=test_file,
                       implementation_file=impl_file, cycle_number=0)
        output = handle.runner._pod.run_rule_probes(spec, probes["source"]) if probes["tests"] else ""
        outcomes = rule_probes.probe_outcomes(output, probes["tests"])
        report = rule_probes.probe_report(outcomes)
        saved = config.project_root / ".ace" / "runs" / f"{feature_path.stem}.probes.py"
        saved.parent.mkdir(parents=True, exist_ok=True)
        saved.write_text(probes["source"])
    except Exception as exc:  # noqa: BLE001 -- advice only, never fails a build
        logger.warning("rule probes failed: %s", exc)
        return
    flagged = len({outcome["rule"] for outcome in outcomes if outcome["outcome"] != "passed"})
    unchecked = [rule["id"] for rule in rules if rule["id"] not in probes["tests"].values()]
    detail = f"{flagged} of {len(rules)} rule(s) may not hold" + (
        f"; no probe for {', '.join(unchecked)}" if unchecked else ""
    )
    print(f"  Rule probes (advice, {config.rule_probes}): {detail}")
    for line in report:
        print(f"    {line}")
    _build_step(events, "finish", "rule probes", not report and not unchecked, detail,
                outcomes=outcomes, unchecked=unchecked,
                probes=Path(_display_path(saved, config.project_root)).as_posix())


def _report_mutations(pod, mutation_findings: list[dict], events) -> None:
    """The build's mutation advice (features/mutation_advice.feature), and
    the recheck of its survivors against the final tests
    (features/mutation_recheck.feature). Both are kept in the "mutation"
    finish step, with their times, while the per-cycle runs are on trial
    ("shadow" mode); the list printed is the recheck's."""
    cycle_seconds = round(getattr(pod, "mutation_seconds", 0.0), 1)
    recheck = None
    recheck_fn = getattr(pod, "recheck_mutations", None)
    if mutation_findings and recheck_fn is not None:
        try:
            recheck = recheck_fn()
        except Exception as exc:  # noqa: BLE001 -- advice only, never fails a build
            logger.warning("mutation recheck failed: %s", exc)
    if recheck is None:
        print(f"  Mutation advice: {len(mutation_findings)} line(s) no test checks")
        for f in mutation_findings:
            print(f"    {f['path']}:{f['line']}: {f['description']} survived")
        _build_step(events, "finish", "mutation", not mutation_findings,
                    f"{len(mutation_findings)} survivor(s)", findings=list(mutation_findings),
                    cycle_seconds=cycle_seconds)
        return
    alive = recheck["findings"]
    print(f"  Mutation advice: {len(mutation_findings)} survivor(s) during the build; "
          f"{len(alive)} still unchecked by the final tests")
    for f in alive:
        print(f"    {f['path']}:{f['line']}: {f['description']} survived")
    _build_step(events, "finish", "mutation", not alive,
                f"{len(alive)} of {len(mutation_findings)} survivor(s) still alive",
                findings=list(alive), cycle_findings=list(mutation_findings),
                killed=recheck["killed"], gone=recheck["gone"], errors=recheck["errors"],
                cycle_seconds=cycle_seconds, recheck_seconds=recheck["seconds"])


def cmd_interview(args: argparse.Namespace) -> int:
    """ace interview: put a model through acezero/interview/tasks and save
    its profile under ACE_HOME/model_profiles, or with --compare print the
    saved profiles side by side (features/model_interview.feature, glue)."""
    from acezero.interview import runner
    from acezero.utils.interview import compare_table

    if args.compare:
        profiles = runner.saved_profiles()
        if not profiles:
            print("No saved interview profiles yet: run `ace interview <model>` first.")
            return 0
        print(compare_table(profiles), end="")
        return 0
    if not args.model:
        print("error: name a model, or pass --compare", file=sys.stderr)
        return 2
    print(f"Interviewing {args.model} ({args.repeat} run(s) of each task, cap ${args.cap:.2f})")
    try:
        record = runner.interview(args.model, cap=args.cap, only=args.task, repeat=args.repeat)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    profile = record["profile"]
    path = runner.save(record)
    print(f"\nScore {profile['score']:.2f}, cost ${profile['cost_usd']:.4f}, {profile['seconds']:.0f}s")
    print(f"  strengths:  {', '.join(profile['strengths']) or '-'}")
    print(f"  weaknesses: {', '.join(profile['weaknesses']) or '-'}")
    if record["skipped"]:
        print(f"  skipped (over the cap): {', '.join(record['skipped'])}")
    print(f"Saved {path}")
    return 0


def cmd_learn_from_commit(args: argparse.Namespace) -> int:
    """Package a build's snapshot with commit SHA's version of its files into
    <out>/<SHA[:12]>_<stem>.json. Packages only: never touches a playbook."""
    from acezero.audit.local_client import default_local_audit_url
    from acezero.utils.commit_delta import build_payload, learned_events

    project_root = args.project.resolve()
    from acezero.cli.config import ProjectConfig
    from acezero.utils.learning_record import record_dir

    try:
        config = ProjectConfig.load(project_root)
        configured_out_dir = record_dir(
            project_root,
            "ingest",
            mode=config.learning_record,
            playbook_id=config.playbook_id,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    sha = args.sha
    snapshot_path = _snapshot_path(project_root, args.feature)
    try:
        snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        print(f"error: no snapshot for {args.feature} at {snapshot_path}; "
              "run `ace tdd --feature` first", file=sys.stderr)
        return 1

    snapshot_files = snapshot["files"]
    explicit_renames = []
    for mapping in args.renamed:
        if "=" not in mapping:
            print(f"error: --renamed needs OLD=NEW, got {mapping!r}", file=sys.stderr)
            return 1
        old_path, new_path = mapping.split("=", 1)
        if not old_path or not new_path:
            print(f"error: --renamed needs OLD=NEW, got {mapping!r}", file=sys.stderr)
            return 1
        if old_path not in snapshot_files:
            print(
                f"error: --renamed OLD {old_path!r} is not one of the build's files: "
                f"{', '.join(sorted(snapshot_files))}",
                file=sys.stderr,
            )
            return 1
        explicit_renames.append((old_path, new_path))

    requested_sha = sha
    full_sha = git_reader.resolve_commit(project_root, sha)
    if full_sha is None:
        print(f"error: unknown commit {sha} in {project_root}", file=sys.stderr)
        return 1
    sha = full_sha

    message = git_reader.commit_message(project_root, sha)
    if message is None:
        print(f"error: unknown commit {requested_sha} in {project_root}", file=sys.stderr)
        return 1

    # Explicit pairs win over git's own rename detection (commit_delta part 5).
    renamed = {**(git_reader.renamed_files(project_root, sha) or {}), **dict(explicit_renames)}
    changed = set(git_reader.changed_files(project_root, sha) or [])
    for _, new_path in explicit_renames:
        if git_reader.show_file(project_root, sha, new_path) is None:
            print(f"error: --renamed NEW {new_path!r} is not in commit {sha}", file=sys.stderr)
            return 1
    # A renamed file counts under its new path too.
    if not changed & (set(snapshot_files) | {renamed.get(path, path) for path in snapshot_files}):
        print(f"error: commit {sha} changes none of the build's files: "
              f"{', '.join(sorted(snapshot_files))}", file=sys.stderr)
        return 1

    db_path = Path(default_local_audit_url().removeprefix("sqlite:///"))
    payload = build_payload(
        snapshot,
        commit=sha,
        commit_parent=git_reader.commit_parent(project_root, sha),
        commit_message=message,
        committed={
            path: git_reader.show_file(project_root, sha, renamed.get(path, path))
            for path in snapshot_files
        },
        changed_in_commit=changed,
        feature_text=git_reader.show_file(project_root, sha, snapshot["feature"]),
        events=learned_events(
            db_path, snapshot["playbook_id"], snapshot["started_at"], snapshot["finished_at"],
        ),
        renamed=renamed,
    )
    out_dir = args.out if args.out is not None else configured_out_dir
    out_path = out_dir / f"{sha[:12]}_{args.feature.stem}.json"
    _write_json(out_path, payload)
    print(out_path)
    return 0


def _directive_writer(project_root: Path):
    """The playbook write path for `ace apply-directive`. Imported lazily:
    PlaybookManager pulls in torch, which ACE's sandbox lacks; tests
    monkeypatch this function instead."""
    from acezero.playbook.directive_writer import DirectiveWriter

    return DirectiveWriter(project_root)


def _receipt_path(directive_path: Path) -> Path:
    name = directive_path.name
    stem = name[: -len(".json")] if name.endswith(".json") else name
    return directive_path.with_name(f"{stem}.applied.json")


_SUMMARY_OUTCOMES = ("deprecated", "added", "stale", "gone", "redundant")


def cmd_apply_directive(args: argparse.Namespace) -> int:
    """Validate, plan and apply a curation directive through the playbook
    writer, then write <name>.directive.applied.json next to it."""
    import hashlib
    from datetime import datetime

    from acezero.cli.config import ProjectConfig
    from acezero.utils import learning_record
    from acezero.utils.curation_directive import (
        ApplyError,
        apply_plan,
        plan_directive,
        validate_directive,
        visible_text,
    )

    project_root = args.project.resolve()
    try:
        config = ProjectConfig.load(project_root)
        directive_path = learning_record.resolve_directive(
            args.directive,
            project_root,
            mode=config.learning_record,
            playbook_id=config.playbook_id,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    receipt_path = _receipt_path(directive_path)
    if receipt_path.exists():
        print(
            f"error: {args.directive} already applied (see {receipt_path.name})",
            file=sys.stderr,
        )
        return 1

    try:
        raw = directive_path.read_bytes()
    except FileNotFoundError:
        print(f"error: directive not found: {directive_path}", file=sys.stderr)
        return 1

    actual_sha256 = hashlib.sha256(raw).hexdigest()
    if args.expect_sha256 is not None and actual_sha256 != args.expect_sha256.lower():
        print(
            f"error: {args.directive} has changed since it was reviewed: "
            f"its sha256 is {actual_sha256}, not {args.expect_sha256}",
            file=sys.stderr,
        )
        return 1

    try:
        directive = json.loads(raw.decode("utf-8"))
    except ValueError as exc:
        print(f"error: directive is not valid JSON: {exc}", file=sys.stderr)
        return 1

    errors = validate_directive(directive)
    if errors:
        print("error: invalid directive:", file=sys.stderr)
        for message in errors:
            print(f"error: {message}", file=sys.stderr)
        return 1

    playbook_id = directive["source"]["playbook_id"]
    project_playbook_id = config.playbook_id
    if playbook_id != project_playbook_id:
        print(
            f"error: directive is for playbook {playbook_id}, but "
            f"{project_root.name} builds playbook {project_playbook_id}; "
            f"run it with --project set to the project that builds {playbook_id}",
            file=sys.stderr,
        )
        return 1

    if directive["status"] == "skipped":
        print("Nothing to apply: " + visible_text(str(directive["reason"])))
        return 0

    writer = _directive_writer(project_root)
    if not writer.has_playbook(playbook_id):
        print(f"error: playbook not found: {playbook_id}", file=sys.stderr)
        return 1
    try:
        plan = plan_directive(directive, bullet_content=writer.bullet_content)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    plan_lines = []
    for entry in plan:
        line = f"  action {entry.get('index')}: {entry.get('op')} -> {entry.get('outcome')}"
        if entry.get("bullet_id"):
            line += f" ({entry.get('bullet_id')})"
        if entry.get("op") == "add":
            line += f" [{entry.get('section')}]"
            if entry.get("curated", False):
                line += " (curated)"
            line += f" {entry.get('content')}"
        if entry.get("why"):
            line += f" — {entry.get('why')}"
        plan_lines.append(line)

    if args.dry_run:
        print(f"Dry run: {_display_path(directive_path, project_root)} (nothing applied)")
        print(f"sha256: {actual_sha256}")
        for line in plan_lines:
            print(visible_text(line))
        return 0

    if not args.yes:
        print(f"Directive: {_display_path(directive_path, project_root)}")
        print(f"sha256: {actual_sha256}")
        for line in plan_lines:
            print(visible_text(line))
        try:
            approved = input(
                f"Apply this directive to playbook {playbook_id}? [y/N] "
            ).strip().lower() in ("y", "yes")
        except EOFError:
            approved = False
        if not approved:
            print("error: not applied; pass --yes to apply without asking", file=sys.stderr)
            return 1

    error = None
    try:
        results = apply_plan(plan, writer=writer)
    except ApplyError as exc:
        results = exc.results
        error = str(exc.error)

    receipt = {
        "directive": Path(_display_path(directive_path, project_root)).as_posix(),
        "directive_sha256": actual_sha256,
        "applied_at": datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S.%f"),
        "error": error,
        "results": results,
    }
    _write_json(receipt_path, receipt)

    for result in results:
        line = f"  action {result.get('index')}: {result.get('op')} -> {result.get('outcome')}"
        if result.get("bullet_id"):
            line += f" ({result.get('bullet_id')})"
        if result.get("why"):
            line += f" — {result.get('why')}"
        print(line)
    if error is not None:
        print(f"error: apply failed: {error}", file=sys.stderr)
    print(f"Receipt: {receipt_path}")
    counts = dict.fromkeys(_SUMMARY_OUTCOMES, 0)
    for result in results:
        if result.get("outcome") in counts:
            counts[result["outcome"]] += 1
    print(", ".join(f"{counts[name]} {name}" for name in _SUMMARY_OUTCOMES))
    return 0 if error is None else 1


def _model_id_for(llm) -> str:
    return f"{llm.provider}/{llm.model}" if getattr(llm, "provider", None) else llm.model


_PROJECT_STATUS_GLYPH = {
    "built": "✓",
    "skipped": "•",
    "failed": "✗",
    "blocked": "–",
}


def _project_spec(args: argparse.Namespace) -> tuple[Path | None, Path | None] | None:
    """(spec_path, spec_dir) for `ace project`, exactly one of them set; None
    (after printing why) when neither or both were given, or it is missing."""
    from_spec_dir = getattr(args, "from_spec_dir", None)
    if bool(args.spec) == bool(from_spec_dir):
        print(
            "error: pass exactly one of a spec file or --from-spec-dir, not both/neither",
            file=sys.stderr,
        )
        return None

    if from_spec_dir is not None:
        spec_dir = from_spec_dir.resolve()
        if not spec_dir.is_dir():
            print(f"error: spec directory not found: {spec_dir}", file=sys.stderr)
            return None
        return None, spec_dir
    spec_path = args.spec if args.spec.is_absolute() else Path.cwd() / args.spec
    spec_path = spec_path.resolve()
    if not spec_path.is_file():
        print(f"error: spec file not found: {spec_path}", file=sys.stderr)
        return None
    return spec_path, None


def _project_role_options(args: argparse.Namespace, config, audit) -> dict:
    """The ProjectOptions fields for each role's client and model id.

    Model routing / role selection. Precedence, highest first:
      1. --model               — overrides architect/worker/repair entirely
      2. config.candidate_models — a single entry is used as `base`;
         2+ go through the model router plugin
      3. ACE's settings default (.env)
    architect/worker each fall back to `base`; repair falls back to worker;
    escalation has no fallback and fires independently of --model — it's an
    orthogonal safety net, not part of "which model does the normal work."
    """
    from acezero.cli.factory import _route_llm, default_llm_client, llm_client_from_ref

    if args.model:
        base = llm_client_from_ref(args.model)
    else:
        routing = _route_llm(config, audit)
        base = llm_client_from_ref(routing.selected_model) if routing is not None else default_llm_client()

    architect_llm = (
        llm_client_from_ref(config.architect_model)
        if config.architect_model and not args.model else base
    )
    worker_llm = (
        llm_client_from_ref(config.worker_model)
        if config.worker_model and not args.model else base
    )
    repair_llm = (
        llm_client_from_ref(config.repair_model)
        if config.repair_model and not args.model else worker_llm
    )
    escalation_llm = (
        llm_client_from_ref(config.escalation_model) if config.escalation_model else None
    )
    return {
        "llm_client": architect_llm, "model_id": _model_id_for(architect_llm),
        "worker_llm": worker_llm, "worker_model_id": _model_id_for(worker_llm),
        "repair_llm": repair_llm, "repair_model_id": _model_id_for(repair_llm),
        "escalation_llm": escalation_llm,
        "escalation_model_id": _model_id_for(escalation_llm) if escalation_llm is not None else None,
    }


def _project_plan(spec_path: Path | None, spec_dir: Path | None, roles: dict, audit, project_root: Path):
    """The plan from a structured spec dir, or from the architect for a spec
    file; None (after printing why) when it cannot be made."""
    from acezero.contracts.project_architect import ProjectArchitect, ProjectPlan, ProjectPlanError

    if spec_dir is not None:
        try:
            return ProjectPlan.from_spec_dir(spec_dir)
        except ProjectPlanError as exc:
            print(f"error: could not load structured spec — {exc}", file=sys.stderr)
            return None
    architect = ProjectArchitect(
        roles["llm_client"], audit_client=audit, model_id=roles["model_id"], project_root=project_root,
    )
    plan_result = architect.plan(spec_path.read_text(encoding="utf-8"))
    if not plan_result.success or plan_result.plan is None:
        print(f"error: could not plan the project — {plan_result.error}", file=sys.stderr)
        return None
    return plan_result.plan


def _project_entry(args: argparse.Namespace, config, plan) -> str | None:
    """The entry module (flag beats config, "" for none); None (after
    printing why) when it is not a module name. Warns when the plan lacks it."""
    entry = getattr(args, "entry", None) or config.entry
    if entry and not entry.isidentifier():
        print(f"error: --entry {entry!r} is not a module name", file=sys.stderr)
        return None
    if entry and entry not in plan.by_name:
        print(f"warning: the plan has no module named {entry}; "
              "the entry-module checks will not run", file=sys.stderr)
    return entry or ""


def _print_project_header(args: argparse.Namespace, config, project_root: Path, spec: Path, plan) -> None:
    print(f"Project:    {project_root}")
    print(f"Spec:       {spec}")
    if not args.no_learn:
        print(f"Playbook:   {config.playbook_id}")
    if config.diff_editing:
        print("Diff edits: on (SEARCH/REPLACE-block GREEN patching)")
    print()
    print(plan.render())
    print()


def _print_project_result(result, project_root: Path, playbook_id: str) -> None:
    print("\nModules:")
    for o in result.outcomes:
        strategy_note = ", iterative" if getattr(o, "strategy", "batch") == "iterative" else ""
        line = f"  {_PROJECT_STATUS_GLYPH.get(o.status.value, '?')} {o.name}  ({o.cycles} cycle(s){strategy_note})"
        if getattr(o, "learned", 0):
            line += f", +{o.learned} bullet(s)"
        if o.error:
            line += f" — {o.error}"
        print(line)

    if result.assembly_passed is not None:
        print(f"\nAssembly suite: {'passed' if result.assembly_passed else 'FAILED'}")
        for failure in result.assembly_failures:
            print(f"  {failure}")

    if result.dependency_graph_path:
        print(f"\nDependency graph: {project_root / result.dependency_graph_path}")

    total_learned = sum(getattr(o, "learned", 0) for o in result.outcomes)
    if total_learned:
        print(f"\nLearned {total_learned} bullet(s) → playbook '{playbook_id}'")


def cmd_project(args: argparse.Namespace) -> int:
    """`ace project`: resolve the spec and settings, plan, confirm, build, report"""
    from acezero.audit.local_client import LocalAuditClient
    from acezero.cli.config import ProjectConfig
    from acezero.cli.factory import build_learn_gate
    from acezero.cli.project_builder import ProjectBuilder
    from acezero.cli.project_options import ProjectOptions

    if args.model and not _valid_model_ref(args.model):
        return 1
    spec = _project_spec(args)
    if spec is None:
        return 1
    spec_path, spec_dir = spec

    project_root = args.project.resolve()
    if not project_root.is_dir():
        print(f"error: project directory not found: {project_root}", file=sys.stderr)
        return 1

    from acezero.ui.broadcaster import set_project_root
    set_project_root(project_root)

    config = ProjectConfig.load(project_root)
    # Command-line flags beat .ace/config.yaml.
    config.playbook_id = args.playbook_id or config.playbook_id
    config.diff_editing = config.diff_editing or bool(args.diff_editing)

    audit = LocalAuditClient()
    roles = _project_role_options(args, config, audit)
    plan = _project_plan(spec_path, spec_dir, roles, audit, project_root)
    if plan is None:
        return 1

    _print_project_header(args, config, project_root, spec_dir or spec_path, plan)

    entry = _project_entry(args, config, plan)
    if entry is None:
        return 1
    if args.plan_only:
        return 0
    if not args.yes and not _confirm(f"Build these {len(plan.modules)} module(s)?"):
        print("aborted.")
        return 1

    options = ProjectOptions(
        **roles,
        playbook_id=config.playbook_id, team_id=config.team_id, skip_learn=args.no_learn,
        cgr3_retrieval=config.cgr3_retrieval, diff_editing=config.diff_editing,
        import_allow=config.import_allow, allowed_packages=config.allowed_packages,
        entry=entry,
    )
    builder = ProjectBuilder(
        options=options, audit_client=audit,
        learn_gate_factory=lambda curator, playbook_manager: build_learn_gate(
            config, curator, playbook_manager, audit,
        ),
    )
    result = builder.build(
        plan, project_root, config.src_dir, config.test_dir,
        resume=args.resume, stop_on_failure=not args.keep_going,
    )
    _print_project_result(result, project_root, config.playbook_id)
    return 0 if result.success else 1


def _print_reflection(reflection: dict) -> None:
    """Render the Reflector diagnosis + Curator bullets persisted
    alongside this attempt's cycle -- previously produced once and
    discarded, now available for `ace view` to show why an attempt
    succeeded/failed and what it taught the playbook."""
    print(f"Reflection (cycle {reflection.get('cycle')}, "
          f"{'success' if reflection.get('success') else 'failure'}):")
    reflector = reflection.get("reflector") or {}
    for label, key in (
        ("Error", "error_identification"),
        ("Root cause", "root_cause"),
        ("Correct approach", "correct_approach"),
        ("Key insight", "key_insight"),
        ("Code invariant", "code_invariant"),
    ):
        value = reflector.get(key)
        if value:
            print(f"  {label}: {value}")

    curator = reflection.get("curator") or {}
    bullets = curator.get("delta_bullets") or []
    if bullets:
        print(f"  Playbook bullets written ({len(bullets)}):")
        for bullet in bullets:
            print(f"    - [{bullet.get('section')}] {bullet.get('content')}")


def cmd_view(args: argparse.Namespace) -> int:
    from acezero.agents.simulation_replay import render_attempt_video, resolve_attempt
    from acezero.agents.simulation_runner import summarize_telemetry

    attempt_path = args.attempt.resolve()
    try:
        attempt = resolve_attempt(attempt_path, scenario_override=args.scenario)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"Attempt:  {attempt.controller_path}")
    print(f"Scenario: {attempt.scenario_name}")
    print()
    if attempt.telemetry is None:
        print(
            "No telemetry recorded for this attempt — archived before telemetry "
            "persistence shipped. Pass --scenario if you want to render a video anyway."
        )
    else:
        print(summarize_telemetry(attempt.telemetry, attempt.invariants))

    if attempt.reflection is not None:
        print()
        _print_reflection(attempt.reflection)

    if args.video:
        if not args.trust_attempt:
            print(
                "error: --video replays the archived controller on this machine, outside the sandbox. "
                "It is model-written code. Pass --trust-attempt to run it anyway.",
                file=sys.stderr,
            )
            return 1
        output_path = args.output or attempt.controller_path.with_suffix(".mp4")
        try:
            render_attempt_video(attempt, output_path, max_steps=args.max_steps, frame_stride=args.speed)
        except ImportError as exc:
            print(
                f"error: --video requires the 'simulation' extra "
                f"(pip install -e .[simulation]): {exc}",
                file=sys.stderr,
            )
            return 1
        print(f"\nVideo:    {output_path}")

    return 0


def cmd_setup(args: argparse.Namespace) -> int:
    """Build the sandbox images from the definitions shipped in the package
    (acezero/agents/harness_images.py)."""
    import subprocess
    import tempfile

    from acezero.agents import harness_images

    names = list(harness_images.IMAGES) if args.all else [
        name for name in harness_images.IMAGES if getattr(args, name)
    ] or ["python"]

    if not args.dry_run and not harness_images._podman_available():
        print(
            "error: podman not found on PATH. ACE runs generated code only inside "
            "rootless Podman containers: https://podman.io/docs/installation",
            file=sys.stderr,
        )
        return 1

    for name in names:
        image = harness_images.IMAGES[name]
        if args.dry_run:
            with tempfile.TemporaryDirectory(prefix="ace-harness-") as tmp:
                harness_images.prepare_context(image, Path(tmp))
            print(" ".join(harness_images.build_command(image, Path("<context>"))))
            continue
        print(f"Building {image.tag} for {image.purpose}...")
        try:
            harness_images.build(name)
        except subprocess.CalledProcessError as exc:
            print(f"error: building {image.tag} failed (podman exited {exc.returncode})",
                  file=sys.stderr)
            return 1
    if not args.dry_run:
        print(f"Done: {', '.join(harness_images.IMAGES[n].tag for n in names)}")
    return 0


def cmd_dashboard(args: argparse.Namespace) -> int:
    project_root = args.project.resolve()
    if not project_root.is_dir():
        print(f"error: project directory not found: {project_root}", file=sys.stderr)
        return 1

    try:
        from acezero.ui.dashboard import run_dashboard
    except ImportError as exc:
        print(
            f"error: ace dashboard requires the 'dashboard' extra "
            f"(pip install -e .[dashboard]): {exc}",
            file=sys.stderr,
        )
        return 1

    return run_dashboard(project_root=project_root)


def cmd_watch(args: argparse.Namespace) -> int:
    """Serve the project's build event logs to a page on this machine.
    The URL carries a random token; the server answers only GET requests to
    127.0.0.1/localhost on its port with that token
    (features/watch_server.feature)."""
    import secrets
    import webbrowser

    from acezero.ui.watch_page import PAGE
    from acezero.ui.watch_server import make_server

    project_root = args.project.resolve()
    if not project_root.is_dir():
        print(f"error: project directory not found: {project_root}", file=sys.stderr)
        return 1
    runs_dir = project_root / ".ace" / "runs"
    server = make_server(
        runs_dir, token=secrets.token_urlsafe(16), page=PAGE.encode("utf-8"), port=args.port,
    )
    print(f"Watching {runs_dir}")
    print(f"Open {server.url}  (Ctrl-C to stop)", flush=True)
    if not args.no_browser:
        webbrowser.open(server.url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def _confirm(question: str) -> bool:
    try:
        return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def _raise_system_exit(signum, frame):
    raise SystemExit(128 + signum)


def _exit_on_termination_signals() -> None:
    """features/sandbox_lifecycle.feature: SIGTERM and SIGHUP (a closed
    terminal) end the process without running finally blocks, leaving the
    sandbox container on sleep infinity. Raising SystemExit runs them, as
    KeyboardInterrupt does for Ctrl+C."""
    import signal
    import threading

    if threading.current_thread() is not threading.main_thread():
        return
    for signum in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(signum, _raise_system_exit)


def main(argv: list[str] | None = None) -> None:
    parser = _build_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if getattr(args, "verbose", False) else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    _exit_on_termination_signals()
    handlers = {
        "tdd": cmd_tdd,
        "interview": cmd_interview,
        "learn-from-commit": cmd_learn_from_commit,
        "apply-directive": cmd_apply_directive,
        "project": cmd_project,
        "report": cmd_report,
        "view": cmd_view,
        "dashboard": cmd_dashboard,
        "watch": cmd_watch,
        "setup": cmd_setup,
    }
    try:
        code = handlers[args.command](args)
    except LLMQuotaExhaustedError as exc:
        # raised from inside any LLM call and passed (as a BaseException)
        # through every best-effort handler in the loop, so nothing after the
        # failing call ran -- no further scenarios, no LEARN on the error.
        print(f"\nHALTED: LLM provider quota/session limit -- {exc}\n"
              "Results from this run are partial; re-run once the limit resets.",
              file=sys.stderr)
        code = EXIT_QUOTA_EXHAUSTED
    sys.exit(code)


if __name__ == "__main__":
    main()
