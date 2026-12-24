# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""
PythonLanguagePod — LanguagePod implementation for Python TDD cycles.

Uses WorkerAgent for code generation and PodmanOrchestrator for isolated execution.
"""
import dataclasses
import difflib
import hashlib
import inspect
import json
import logging
import os
import sys
import time
from collections.abc import Iterable
from pathlib import Path

from acezero.agents.import_filter import DEFAULT_BLOCKLIST, ForbiddenImportError, ImportFilter
from acezero.agents.language_pod import (
    PhaseResult,
    PodSpec,
    commit_to_disk,
    is_security_failure,
)
from acezero.agents.podman_orchestrator import PodmanOrchestrator, SecurityBreachError
from acezero.agents.red_failure_classifier import classify_red_failure
from acezero.agents.usage_meter import UsageMeter
from acezero.agents.worker_agent import NO_REFACTOR_CHANGES
from acezero.analytics.token_efficiency import TokenUsage
from acezero.utils.ast_shape import ProtectedShape, diff_protected_shapes, extract_protected_shape
from acezero.utils.call_trace import failed_test_ids, functions_run
from acezero.utils.cognitive_trace import check_reply, split_reply
from acezero.utils.missing_imports import add_missing_imports, add_spec_imports, spec_imports
from acezero.utils.module_patching import new_module_patches
from acezero.utils.mutants import changed_lines, line_mutants, mutation_report, recheck_plan
from acezero.utils.patcher import apply_multi_file_patch, apply_patch
from acezero.utils.pytest_digest import failure_digest
from acezero.utils.red_append import merge_red_reply
from acezero.utils.red_guard import check_red, red_rejection
from acezero.utils.refactor_scope import changed_units, out_of_scope_changes
from acezero.utils.refactor_size import refactor_growth
from acezero.utils.rule_coverage import scenario_spec_rules

logger = logging.getLogger(__name__)


def _read_guard_baseline_entries(path: Path) -> dict[str, object]:
    """Read valid persisted entries, or return an empty cache."""
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(data, dict) or data.get("version") != 1:
        return {}
    entries = data.get("entries")
    return entries if isinstance(entries, dict) else {}


def _recent_guard_baseline_entries(entries: dict[str, object]) -> dict[str, object]:
    """Keep the 20 most recently saved baseline entries."""
    return dict(sorted(
        entries.items(),
        key=lambda item: item[1].get("saved", 0.0)
        if isinstance(item[1], dict) else 0.0,
        reverse=True,
    )[:20])


class PythonLanguagePod:
    """
    LanguagePod implementation for Python TDD cycles.

    Delegates code generation to WorkerAgent and test execution to
    PodmanOrchestrator. File I/O uses atomic writes via commit_to_disk.
    """

    def __init__(
        self,
        worker_agent,
        project_root,
        orchestrator: PodmanOrchestrator,
        *,
        use_patch_mode: bool = False,
        patch_escalation_threshold: int = 2,
        protected_shape: ProtectedShape | None = None,
        escalation_llm_client=None,
        package_layout: bool = False,
        lint_in_cycle: bool = False,
        lint_docstrings: bool = False,
        mutation_advice: bool = False,
        mutation_limit: int = 10,
        refactor_size_check: bool = False,
        module_patch_check: bool = False,
        src_dir: Path | None = None,
        import_allow: Iterable[str] = (),
        source_packages: Iterable[Path] = (),
    ) -> None:
        self.last_phase_files: dict[str, str] | None = None
        self.last_gates: list[dict[str, object]] = []
        self._worker = worker_agent
        self.event_sink = None
        self._worker.event_sink = None
        self._import_filter = ImportFilter(
            blocklist=DEFAULT_BLOCKLIST - frozenset(import_allow)
        )
        self._lint_in_cycle = lint_in_cycle
        self._lint_docstrings = lint_docstrings
        # features/refactor_size.feature R4: off unless asked; the config turns it on.
        self._refactor_size_check = refactor_size_check
        # features/module_patching.feature R6: off unless asked; the config turns it on.
        self._module_patch_check = module_patch_check
        self._docstring_baselines: dict[str, str | None] = {}
        # features/mutation_advice.feature (glue): off unless configured;
        # survivors collect here for the end-of-build report.
        self._mutation_advice = mutation_advice
        self._mutation_limit = mutation_limit
        self.mutation_findings: list[dict[str, object]] = []
        # features/mutation_recheck.feature: the last cycle's spec per
        # implementation file, so the end-of-build recheck can run its tests.
        self._mutation_specs: dict[str, PodSpec] = {}
        # Seconds all the per-cycle mutant runs took, beside the recheck's.
        self.mutation_seconds = 0.0
        # Package layout (.ace/config.yaml `sandbox_layout: package`): stage
        # every file under its project-relative path instead of a flat
        # basename namespace, so a package-structured project (src.* imports,
        # colliding basenames -- e.g. ACE's own acezero/) can run in the
        # sandbox. src_dir is the package tree staged and scanned (the
        # project's configured source root); defaults to <project>/src.
        self._package_layout = package_layout
        self._src_dir = Path(src_dir) if src_dir is not None else Path(project_root) / "src"
        self._source_packages = tuple(Path(path) for path in source_packages)
        self._orchestrator = orchestrator
        self._project_root = project_root
        # Every LLM client this pod uses is wrapped by one meter
        # (features/usage_meter.feature): tokens, calls, cost and model.
        self._usage = UsageMeter()
        # Diff-based GREEN (search/replace patching instead of whole-file
        # rewrite), opt-in -- off by default so existing behavior/tests are
        # unaffected. Only used when there's an existing implementation to
        # patch against; the very first GREEN for a file always writes it
        # fresh. After `patch_escalation_threshold` patch failures on the
        # same file in one cycle, GREEN returns GREEN_PATCH_ESCALATED instead
        # of patching again; an existing file is never regenerated whole
        # (features/green_no_whole_file.feature).
        self._use_patch_mode = use_patch_mode
        self._patch_escalation_threshold = patch_escalation_threshold
        self._patch_failure_counts: dict[str, int] = {}
        self._patch_failure_cycles: dict[str, int] = {}
        self._patch_last_error: dict[str, str] = {}
        self._green_attempt_diffs: dict[str, list[str]] = {}
        # Multi-file GREEN bookkeeping: the cycle each target set's
        # failure count belongs to, and its last PATCH_APPLY_FAILED reason.
        self._multi_file_cycle: dict[str, int] = {}
        self._multi_file_last_error: dict[str, str] = {}
        # features/call_trace.feature: the tests RED left failing, per cycle;
        # each multi-file target set's GREEN attempts this cycle; and its
        # trace (None: not traced, or the trace failed), run at most once.
        self._red_failed_ids: dict[int, list[str]] = {}
        self._multi_file_attempts: dict[str, int] = {}
        self._ran_by_file: dict[str, dict[str, set[str]] | None] = {}
        # Set only for a module pre-seeded by module_contract_scaffold's
        # scaffold_module -- locks that scaffold's signatures against being
        # silently rewritten by a SEARCH/REPLACE patch (see apply_patch's
        # own protected_shape parameter). None everywhere else, unchanged
        # behavior.
        self._protected_shape = protected_shape
        # Repair-ceiling escalation, extended to this path: set only
        # when a caller configured a stronger fallback model. TDDCycleRunner
        # threads escalate=True into run_green exactly once, after its own
        # normal GREEN retry budget is exhausted -- mirrors
        # ModuleTDDBuilder's own one-shot escalation on the batch path.
        self._escalation_llm_client = escalation_llm_client
        # other test files guarding the target module, keyed by the
        # target set; resolved once per build (see _guard_tests).
        self._guard_cache: dict[tuple[str, ...], dict[str, str]] = {}
        self._guard_summary: dict[tuple[str, ...], tuple[int, int]] = {}
        self.last_guard_selection: dict[str, object] | None = None
        # Implementation source at the start of each cycle's GREEN, keyed by
        # (file, cycle), so REFACTOR can be limited to what GREEN changed.
        self._cycle_start_impl: dict[tuple[str, int], str] = {}
        self._usage.wrap(self._worker.llm_client)

    def _key(self, path: Path) -> str:
        """Pulse/patch key for `path`: its basename in the flat layout, its
        project-relative POSIX path in the package layout."""
        if not self._package_layout:
            return path.name
        return Path(path).resolve().relative_to(Path(self._project_root).resolve()).as_posix()

    def _with_import_path(self, spec: PodSpec) -> PodSpec:
        if not self._package_layout or spec.module_import_path:
            return spec
        dotted = ".".join(Path(self._key(spec.implementation_file)).with_suffix("").parts)
        return dataclasses.replace(spec, module_import_path=dotted)

    def pre_build_check(self, spec: PodSpec) -> PhaseResult:
        """Return the result of checking existing tests against current files."""
        if not spec.test_file.exists():
            return PhaseResult(passed=True, output="No existing test file; pre-build check skipped")

        self._guard_tests(spec)
        guard_count, skipped_count = self._guard_summary.get(
            tuple(sorted(self._key(t) for t in [spec.implementation_file, *spec.extra_target_files])),
            (0, 0),
        )
        guard_report = (
            f"guarding with {guard_count} test file(s), "
            f"{skipped_count} skipped: fail at baseline"
        )

        files = self._sibling_files(spec)
        files[self._key(spec.test_file)] = spec.test_file.read_text()
        for target in [spec.implementation_file, *spec.extra_target_files]:
            if target.exists():
                files[self._key(target)] = target.read_text()

        try:
            result = self._sandbox_run("pre-build check", self._orchestrator.pulse, files)
        except Exception as exc:
            return PhaseResult(
                passed=False,
                output="",
                error=f"PRE_BUILD_FAILED: could not run the sandbox: {exc}",
            )

        if result.passed:
            result = dataclasses.replace(result, output=guard_report)
        if not result.passed:
            digest = failure_digest(result.output, 2000)
            return PhaseResult(
                passed=False,
                output=result.output,
                error=(
                    f"PRE_BUILD_FAILED: {spec.test_file.name} fails before this build "
                    f"changes anything\n{digest}"
                ),
            )
        return result

    def recheck(self, spec: PodSpec) -> PhaseResult:
        """Return the result of pulsing the current on-disk files and guards."""
        files = self._sibling_files(spec)
        files.update(self._guard_tests(spec))
        files[self._key(spec.test_file)] = spec.test_file.read_text()
        files[self._key(spec.implementation_file)] = spec.implementation_file.read_text()
        for target in spec.extra_target_files:
            if target.exists():
                files[self._key(target)] = target.read_text()
        try:
            result = self._sandbox_run("recheck", self._orchestrator.pulse, files)
        except Exception as exc:
            return PhaseResult(
                passed=False,
                output="",
                error=f"RECHECK_FAILED: could not run the sandbox: {exc}",
            )
        if not result.passed:
            digest = failure_digest(result.output, 2000)
            return PhaseResult(
                passed=False,
                output=result.output,
                error=(
                    f"RECHECK_FAILED: {spec.test_file.name} fails after the end-of-build lint fixes\n"
                    f"{digest}"
                ),
                formatted_files=result.formatted_files,
                retrieved_bullet_ids=result.retrieved_bullet_ids,
                cognitive_trace=result.cognitive_trace,
            )
        return result

    def _with_test_imports(self, spec: PodSpec, code: str) -> str:
        """features/missing_test_imports.feature (ACEZero #1): the merged
        test file imports what it reads but never binds itself, so GREEN is
        never pushed to supply a test's names through the implementation.
        The star import stays as the fallback for names no module defines
        yet and for a file add_missing_imports leaves unchanged.

        Part 2: a name one of the spec's own import lines binds gets
        that line first, so a module or an alias the spec chose is imported
        the way the spec says, not as a same-named sibling function."""
        module_name = spec.module_import_path or spec.implementation_file.stem
        implementation = spec.implementation_file
        code = add_spec_imports(code, spec_imports(spec.gherkin_context or ""))

        module_source = implementation.read_text() if implementation.exists() else ""
        sibling_modules = _sibling_modules(self._sibling_files(spec))
        importable_modules = frozenset(sys.stdlib_module_names) | {"pytest"}
        code = add_missing_imports(
            code, module_name, module_source, sibling_modules, importable_modules,
        )
        return _ensure_test_import(code, module_name)

    def run_red(self, spec: PodSpec) -> PhaseResult:
        self.last_gates = []
        spec = self._with_import_path(spec)
        self._record_docstring_baseline(spec)
        try:
            existing = spec.test_file.read_text() if spec.test_file.exists() else ""
            code = self._worker.generate_test(spec, existing_code=existing)
            unparseable = _unparseable_reply(code)
            if unparseable is not None:
                return self._failed_attempt(spec, "model reply", unparseable)
            # features/red_append.feature: RED replies with only what it adds,
            # appended here, so a large file is never retyped (a whole-file
            # reply is still used as it is).
            code = merge_red_reply(existing, code)
            code = self._with_test_imports(spec, code)
        except Exception as exc:
            return self._failed_attempt(spec, "model reply", str(exc))
        self._record_gate("model reply", True)

        # baseline: imports already on disk were written by a human or
        # passed the filter before, so only newly added ones are judged.
        try:
            self._import_filter.check(code, baseline=existing)
        except ForbiddenImportError as exc:
            error = f"ForbiddenImport: {exc}"
            return self._failed_attempt(spec, "import filter", error)
        except Exception as exc:
            return self._failed_attempt(spec, "import filter", str(exc))
        self._record_gate("import filter", True)

        # features/red_guard.feature: the merged test file
        # must add exactly one test and keep every existing one unchanged. A
        # reply with no new test passed the old tests and was counted
        # "already satisfied"; an edited one could weaken a test.
        guard = check_red(code, existing)
        if guard["errors"]:
            error = red_rejection(guard["errors"])
            return self._failed_attempt(spec, "red guard", error)
        self._record_gate("red guard", True)

        # Include existing targets so the workspace-clear in send_pulse
        # doesn't break imports when files already exist from a prior cycle.
        pulse_files: dict[str, str] = self._sibling_files(spec)
        pulse_files[self._key(spec.test_file)] = code
        for target in [spec.implementation_file, *spec.extra_target_files]:
            if target.exists():
                pulse_files[self._key(target)] = target.read_text()

        try:
            result = self._sandbox_run("RED test", self._orchestrator.pulse, pulse_files)
        except SecurityBreachError as exc:
            self._record_sandbox_gates()
            return self._failed_attempt(spec, "sandbox", f"SecurityBreach: {exc}")
        self._record_sandbox_gates()

        if not is_security_failure(result):
            rejected = self._reject_broken_red(result, code, guard["new"], spec)
            self._record_gate(
                "fails for the right reason",
                rejected is None,
                rejected.error if rejected is not None else "",
            )
            if rejected is not None:
                self._record_usage(spec.cycle_number)
                return rejected
            commit_to_disk(code, spec.test_file)
            if not result.passed:
                self._red_failed_ids[spec.cycle_number] = failed_test_ids(result.output or "")

        self._record_usage(spec.cycle_number)
        return result

    def _reject_broken_red(
        self, result: PhaseResult, code: str, new_tests: list[str], spec: PodSpec
    ) -> PhaseResult | None:
        """A RED test that fails building its own fixtures (e.g. a
        collaborator's pydantic ValidationError) never reaches the module
        under construction, and GREEN -- which may only change the
        implementation -- can never pass it. Reject it uncommitted with
        output="" so TDDCycleRunner retries RED with the reason, instead of
        committing a test that sinks every later cycle."""
        if result.passed:
            return None
        # check_red found exactly one new test, unless the file did not parse.
        if not new_tests:
            return None
        name = new_tests[-1]
        source = _test_source(code, name)
        target = spec.implementation_file.read_text() if spec.implementation_file.exists() else ""
        verdict = classify_red_failure(
            result.output or "", name, target,
            test_file=spec.test_file.name, target_file=spec.implementation_file.name,
            test_source=code,
        )
        if verdict.valid:
            return None
        logger.warning("PythonLanguagePod: RED rejected %s -- %s", name, verdict.reason)
        return PhaseResult(
            passed=False,
            output="",
            error=f"RED_INVALID: {verdict.reason}\nRejected test:\n{source}",
        )

    def _record_docstring_baseline(self, spec: PodSpec) -> None:
        """Record the implementation source at the first phase that sees it."""
        key = self._key(spec.implementation_file)
        if key not in self._docstring_baselines:
            path = spec.implementation_file
            self._docstring_baselines[key] = path.read_text() if path.exists() else None

    def _lint_feedback(self, spec: PodSpec, current_code: str) -> str:
        """features/lint_feedback.feature: ruff's findings on the module as
        REFACTOR advice, when lint_in_cycle is on, then the docstrings the
        build would leave missing, when lint_docstrings is on; "" otherwise,
        when the module is empty or clean, or when the project has no ruff."""
        if not current_code or not (self._lint_in_cycle or self._lint_docstrings):
            return ""
        from acezero.utils.lint_feedback import (
            DOCSTRING_CODES,
            lint_prompt,
            new_docstring_findings,
        )
        from acezero.utils.ruff_runner import run_ruff

        try:
            rel = Path(spec.implementation_file).resolve().relative_to(Path(self._project_root).resolve())
        except ValueError:
            rel = Path(spec.implementation_file.name)

        findings = []
        if self._lint_in_cycle:
            result = run_ruff(self._project_root, rel.as_posix(), current_code)
            if result is not None:
                # With lint_docstrings on, docstring findings come only from
                # the filtered run below, so a project that selects D rules
                # sees each once, and none on code the build left alone.
                findings.extend(
                    f for f in result[0]
                    if not (self._lint_docstrings and f["code"] in DOCSTRING_CODES)
                )

        if self._lint_docstrings:
            result = run_ruff(
                self._project_root, rel.as_posix(), current_code, select=DOCSTRING_CODES,
            )
            if result is not None:
                # The refactor scope gate rejects edits to units this cycle's
                # GREEN did not change, so advise only on this cycle's change
                # when GREEN ran; otherwise on the build's whole change.
                baseline = self._cycle_start_impl.get(
                    (str(spec.implementation_file), spec.cycle_number),
                    self._docstring_baselines.get(self._key(spec.implementation_file)),
                )
                findings.extend(new_docstring_findings(result[0], baseline, current_code))

        return lint_prompt(findings) if findings else ""

    def run_green(self, spec: PodSpec, *, escalate: bool = False) -> PhaseResult:
        self.last_gates = []
        self.last_phase_files = None
        spec = self._with_import_path(spec)
        self._record_docstring_baseline(spec)
        # Repair-ceiling escalation: exactly one call per cycle sets
        # escalate=True, always after the normal GREEN retry budget is
        # already exhausted (TDDCycleRunner's own concern, not this
        # method's). Swap in the stronger client for just this call, wrapped by
        # the pod's meter; wrap is a no-op for a client it already wraps, so
        # a second escalation does not count its calls twice.
        original_llm_client = None
        if escalate and self._escalation_llm_client is not None:
            original_llm_client = self._worker.llm_client
            self._worker.llm_client = self._escalation_llm_client
            self._usage.wrap(self._escalation_llm_client)
            # By the time escalation fires, this file's patch-failure count
            # has already reached patch_escalation_threshold from the
            # exhausted normal attempts -- left alone, that forces
            # use_patch below to False and sends the escalation model
            # straight into whole-file regeneration on its one try. Reset
            # so it gets a normal shot at a surgical patch first, like any
            # other file. Deliberately not restored in `finally` below --
            # it reflects this file's real, current state.
            self._patch_failure_counts[str(spec.implementation_file)] = 0

        try:
            return self._run_green_impl(spec)
        finally:
            if original_llm_client is not None:
                self._worker.llm_client = original_llm_client

    def _previous_attempts_kwargs(self, file_key: str) -> dict[str, list[str]]:
        """Return a detached previous-attempt list, if any diffs were recorded."""
        attempts_for_file = self._green_attempt_diffs.get(file_key, [])
        if not attempts_for_file:
            return {}
        return {"previous_attempts": list(attempts_for_file)}

    def _record_green_attempt(
        self, spec: PodSpec, file_key: str, existing_impl: str,
        impl_code: str, result: PhaseResult,
    ) -> None:
        """Clear the file's failed attempts when GREEN passes, else record this one's diff."""
        if result.passed:
            self._green_attempt_diffs.pop(file_key, None)
            return
        filename = spec.implementation_file.name
        # Every line ends in "\n": replies are stripped but files on disk end
        # with a newline, and a last line without one would show as changed.
        original_lines = [line + "\n" for line in existing_impl.splitlines()]
        proposed_lines = [line + "\n" for line in impl_code.splitlines()]
        failed_diff = "".join(
            difflib.unified_diff(
                original_lines,
                proposed_lines,
                fromfile=f"a/{filename}",
                tofile=f"b/{filename}",
            )
        )
        self._green_attempt_diffs.setdefault(file_key, []).append(failed_diff)

    def _patch_mode_for_cycle(self, spec: PodSpec, existing_impl: str) -> tuple[str, bool]:
        """Reset the per-file failure budget for a new cycle and select its GREEN mode."""
        file_key = str(spec.implementation_file)
        if self._patch_failure_cycles.get(file_key) != spec.cycle_number:
            self._patch_failure_cycles[file_key] = spec.cycle_number
            self._patch_failure_counts[file_key] = 0
            self._patch_last_error.pop(file_key, None)
            self._green_attempt_diffs.pop(file_key, None)

        use_patch = (
            self._use_patch_mode
            and bool(existing_impl)
            and self._patch_failure_counts.get(file_key, 0) < self._patch_escalation_threshold
        )
        return file_key, use_patch

    def _run_green_impl(self, spec: PodSpec) -> PhaseResult:
        test_code = spec.test_file.read_text() if spec.test_file.exists() else ""
        # The impl file holds the last committed (passing) implementation — from
        # earlier scenarios in a Gherkin-driven run. Hand it to GREEN so it
        # extends that code instead of regenerating the module from scratch and
        # losing previously-passing behaviour.
        existing_impl = (
            spec.implementation_file.read_text()
            if spec.implementation_file.exists()
            else ""
        )
        self._cycle_start_impl.setdefault(
            (str(spec.implementation_file), spec.cycle_number), existing_impl
        )

        if spec.extra_target_files:
            return self._run_multi_file_green(spec, test_code, existing_impl)

        file_key, use_patch = self._patch_mode_for_cycle(spec, existing_impl)

        patch_failures = self._patch_failure_counts.get(file_key, 0)
        patch_escalated = (
            self._use_patch_mode
            and bool(existing_impl)
            and patch_failures >= self._patch_escalation_threshold
        )
        if patch_escalated:
            last_error = self._patch_last_error.get(file_key)
            return PhaseResult(
                passed=False,
                output="",
                error=(
                    f"GREEN_PATCH_ESCALATED: {patch_failures} patch failure(s) on {file_key} "
                    f"in cycle {spec.cycle_number} -- GREEN does not regenerate an "
                    f"existing file whole."
                    + (f" Last patch failure: {last_error}" if last_error else "")
                ),
            )

        if use_patch:
            try:
                patch_text = self._worker.generate_patch(
                    spec,
                    existing_code=existing_impl,
                    error_output=spec.error_output,
                    test_code=test_code,
                    **self._previous_attempts_kwargs(file_key),
                )
            except Exception as exc:
                return self._failed_attempt(spec, "model reply", str(exc))
            self._record_gate("model reply", True)
            trace, rejection = self._check_trace(spec)
            if rejection is not None:
                return rejection
            patch_result = apply_patch(existing_impl, patch_text, protected_shape=self._protected_shape)
            if not patch_result.success:
                # Deterministic, host-side rejection -- never reaches the
                # sandbox. Counted toward escalation and fed back as normal
                # retry feedback (TDDCycleRunner threads PhaseResult.error
                # into the next attempt's spec.error_output), so the worker
                # sees exactly which SEARCH block failed and why.
                self._patch_failure_counts[file_key] = self._patch_failure_counts.get(file_key, 0) + 1
                self._patch_last_error[file_key] = str(patch_result.error)
                return self._failed_attempt(
                    spec, "patch applied", f"PATCH_APPLY_FAILED: {patch_result.error}"
                )
            self._record_gate("patch applied", True)
            impl_code = patch_result.code
        else:
            try:
                impl_code = self._worker.generate_implementation(
                    spec,
                    error_output=spec.error_output,
                    failing_test_ids=[str(spec.test_file)],
                    test_code=test_code,
                    existing_code=existing_impl,
                    **self._previous_attempts_kwargs(file_key),
                )
            except Exception as exc:
                return self._failed_attempt(spec, "model reply", str(exc))
            self._record_gate("model reply", True)
            trace, rejection = self._check_trace(spec)
            if rejection is not None:
                return rejection

            # Whole-file generation now runs only for a new (or empty) file or
            # with patch mode off; reaching the patch-failure threshold
            # escalates instead (features/green_no_whole_file.feature). The
            # protected_shape check stays because apply_patch's own check
            # never runs for a whole-file write.
            if self._protected_shape is not None:
                try:
                    violations = diff_protected_shapes(self._protected_shape, extract_protected_shape(impl_code))
                except SyntaxError:
                    violations = []  # surfaces as a normal test/sandbox failure instead
                if violations:
                    error = "PROTECTED_SIGNATURE_CHANGED: " + "; ".join(violations)
                    return self._failed_attempt(spec, "protected signatures", error)
                self._record_gate("protected signatures", True)

        # getattr, not a direct attribute access: not every LanguagePod's
        # worker is a real WorkerAgent (e.g. hand-rolled test doubles), so
        # bullet tracking is optional, not guaranteed.
        retrieved_bullet_ids = list(getattr(self._worker, "last_retrieved_bullet_ids", None) or [])

        try:
            self._import_filter.check(impl_code, baseline=existing_impl)
        except Exception as exc:
            error = f"ForbiddenImport: {exc}" if isinstance(exc, ForbiddenImportError) else str(exc)
            return self._failed_attempt(spec, "import filter", error, retrieved_bullet_ids)
        self._record_gate("import filter", True)
        if rejected := self._reject_module_patches(spec, {"": existing_impl}, {"": impl_code}, retrieved_bullet_ids):
            return rejected
        files = {**self._sibling_files(spec), **self._guard_tests(spec)}
        files[self._key(spec.test_file)] = test_code
        files[self._key(spec.implementation_file)] = impl_code

        try:
            self.last_phase_files = {str(spec.implementation_file): impl_code}
            result = self._sandbox_run("GREEN", self._orchestrator.pulse, files)
        except SecurityBreachError as exc:
            self._record_sandbox_gates()
            return self._failed_attempt(
                spec, "sandbox", f"SecurityBreach: {exc}", retrieved_bullet_ids
            )
        self._record_green_attempt(spec, file_key, existing_impl, impl_code, result)
        self._record_sandbox_gates()

        if result.passed:
            commit_to_disk(impl_code, spec.implementation_file)
            self._patch_failure_counts[file_key] = 0
        self._record_usage(spec.cycle_number)
        result.retrieved_bullet_ids = retrieved_bullet_ids
        result.cognitive_trace = trace
        return result

    def _reject_module_patches(
        self, spec: PodSpec, existing: dict[str, str], proposed: dict[str, str],
        retrieved_bullet_ids: list[str],
    ) -> PhaseResult | None:
        """features/module_patching.feature R4: the failed attempt when a
        proposed file newly changes another module, else None."""
        if not self._module_patch_check:
            return None
        for filename, code in proposed.items():
            patches = new_module_patches(existing.get(filename, ""), code)
            if patches:
                error = (
                    f"MODULE_PATCHED: this code changes another module: {', '.join(patches)}. "
                    "Change only this file's own code. If the test can't pass without this, "
                    "the test is wrong."
                )
                return self._failed_attempt(spec, "module patching", error, retrieved_bullet_ids)
        self._record_gate("module patching", True)
        return None

    def _run_multi_file_green(self, spec: PodSpec, test_code: str, existing_impl: str) -> PhaseResult:
        """Coordinated GREEN across implementation_file + extra_target_files
        in one atomic patch -- e.g. an enum added in one
        module and a method using it in another. Patch-mode only (a brand
        new file always fits the single-file whole-file path above) and
        every target file must already exist -- this edits existing files,
        it doesn't create new ones. REFACTOR still only touches
        implementation_file; multi-file refactor is out of scope for now.
        """
        all_targets = [spec.implementation_file, *spec.extra_target_files]

        if not self._use_patch_mode:
            return PhaseResult(
                passed=False, output="",
                error="MULTI_FILE_GREEN_REQUIRES_PATCH_MODE: spec.extra_target_files is "
                      "set but use_patch_mode=False; multi-file GREEN only supports "
                      "coordinated SEARCH/REPLACE edits to existing files.",
            )
        missing = [str(p) for p in all_targets if not p.exists()]
        if missing:
            return PhaseResult(
                passed=False, output="",
                error=f"MULTI_FILE_GREEN_MISSING_FILES: target file(s) don't exist yet: "
                      f"{', '.join(missing)} -- multi-file GREEN edits existing files.",
            )

        file_key = "|".join(str(p) for p in all_targets)
        # The failure budget is per cycle: with no whole-file fallback, a
        # count carried over from an earlier cycle's exhausted attempts
        # would escalate every later cycle before a single patch attempt.
        if self._multi_file_cycle.get(file_key) != spec.cycle_number:
            self._multi_file_cycle[file_key] = spec.cycle_number
            self._patch_failure_counts[file_key] = 0
            self._multi_file_last_error.pop(file_key, None)
            self._multi_file_attempts[file_key] = 0
            self._ran_by_file.pop(file_key, None)
        if self._patch_failure_counts.get(file_key, 0) >= self._patch_escalation_threshold:
            last_error = self._multi_file_last_error.get(file_key)
            return PhaseResult(
                passed=False, output="",
                error="MULTI_FILE_GREEN_ESCALATED: repeated patch failures across these "
                      "files -- multi-file GREEN has no whole-file fallback."
                      + (f" Last patch failure: {last_error}" if last_error else ""),
            )

        existing_by_file: dict[str, str] = {self._key(spec.implementation_file): existing_impl}
        for extra in spec.extra_target_files:
            existing_by_file[self._key(extra)] = extra.read_text()

        attempt = self._multi_file_attempts.get(file_key, 0) + 1
        self._multi_file_attempts[file_key] = attempt
        ran_by_file = self._trace_for_retry(spec, file_key, attempt, test_code, existing_by_file)
        trace_kwargs = {"ran_by_file": ran_by_file} if ran_by_file is not None else {}

        try:
            patch_text = self._worker.generate_multi_file_patch(
                spec, existing_by_file=existing_by_file,
                error_output=spec.error_output, test_code=test_code,
                **trace_kwargs,
            )
        except Exception as exc:
            return self._failed_attempt(spec, "model reply", str(exc))
        self._record_gate("model reply", True)
        trace, rejection = self._check_trace(spec)
        if rejection is not None:
            return rejection

        protected_shapes = (
            {self._key(spec.implementation_file): self._protected_shape}
            if self._protected_shape is not None
            else None
        )
        # Unmarked blocks (no "### FILE:" line) go to the primary module.
        patch_result = apply_multi_file_patch(
            existing_by_file, patch_text, protected_shapes=protected_shapes,
            default_file=self._key(spec.implementation_file),
        )
        if not patch_result.success:
            self._patch_failure_counts[file_key] = self._patch_failure_counts.get(file_key, 0) + 1
            self._multi_file_last_error[file_key] = str(patch_result.error)
            logger.warning(f"PythonLanguagePod: multi-file patch failed to apply: {patch_result.error}")
            return self._failed_attempt(
                spec, "patch applied", f"PATCH_APPLY_FAILED: {patch_result.error}"
            )
        self._record_gate("patch applied", True)

        retrieved_bullet_ids = list(getattr(self._worker, "last_retrieved_bullet_ids", None) or [])

        for filename, code in patch_result.patched.items():
            try:
                self._import_filter.check(code, baseline=existing_by_file.get(filename))
            except Exception as exc:
                error = f"ForbiddenImport ({filename}): {exc}" if isinstance(exc, ForbiddenImportError) else f"{filename}: {exc}"
                return self._failed_attempt(spec, "import filter", error, retrieved_bullet_ids)
        self._record_gate("import filter", True)
        if rejected := self._reject_module_patches(spec, existing_by_file, patch_result.patched, retrieved_bullet_ids):
            return rejected

        files = self._sibling_files(spec, exclude={self._key(p) for p in all_targets})
        files.update(self._guard_tests(spec))
        files[self._key(spec.test_file)] = test_code
        files.update(patch_result.patched)

        try:
            self.last_phase_files = {
                str(target): patch_result.patched[self._key(target)]
                for target in all_targets
            }
            result = self._sandbox_run("GREEN", self._orchestrator.pulse, files)
        except SecurityBreachError as exc:
            self._record_sandbox_gates()
            return self._failed_attempt(
                spec, "sandbox", f"SecurityBreach: {exc}", retrieved_bullet_ids
            )
        self._record_sandbox_gates()

        if result.passed:
            for target in all_targets:
                commit_to_disk(patch_result.patched[self._key(target)], target)
            self._patch_failure_counts[file_key] = 0
        self._record_usage(spec.cycle_number)
        result.retrieved_bullet_ids = retrieved_bullet_ids
        result.cognitive_trace = trace
        return result

    def _trace_for_retry(
        self, spec: PodSpec, file_key: str, attempt: int, test_code: str,
        existing_by_file: dict[str, str],
    ) -> dict[str, set[str]] | None:
        """Which defs in the target files the failing tests ran, for
        multi-file GREEN (features/call_trace.feature, glue). An escalation
        step: never on a cycle's first attempt; on the first later one,
        when RED left failing tests, one trace of those tests against the
        files that attempt sends, before its patch; later attempts reuse it.
        None when not traced or the trace fails: tracing never fails GREEN.
        Skipped while the worker cannot take ran_by_file
        (features/worker_agent.feature [R3] adds it), so no trace is paid
        for that nothing would read."""
        if attempt < 2:
            return None
        if file_key in self._ran_by_file:
            return self._ran_by_file[file_key]
        self._ran_by_file[file_key] = None
        test_ids = self._red_failed_ids.get(spec.cycle_number) or []
        if not test_ids or not _accepts_keyword(self._worker.generate_multi_file_patch, "ran_by_file"):
            return None
        targets = list(existing_by_file)
        try:
            files = self._sibling_files(spec, exclude=set(targets))
            files.update(self._guard_tests(spec))
            files[self._key(spec.test_file)] = test_code
            files.update(existing_by_file)
            started = time.monotonic()
            output = self._sandbox_run(
                "call trace", self._orchestrator.trace_functions, files, test_ids, targets
            )
            seconds = time.monotonic() - started
            ran = functions_run(output) if isinstance(output, str) and output else None
        except Exception as exc:
            logger.warning("PythonLanguagePod: call trace failed, GREEN goes on without it: %s", exc)
            return None
        if not ran:
            logger.info(
                "PythonLanguagePod: call trace of %d failing test(s) found nothing in %.1fs",
                len(test_ids), seconds,
            )
            return None
        logger.info(
            "PythonLanguagePod: traced %d failing test(s) in %.1fs: %d def(s) ran in %d file(s)",
            len(test_ids), seconds, sum(len(names) for names in ran.values()), len(ran),
        )
        self._ran_by_file[file_key] = ran
        return ran

    def _check_trace(self, spec: PodSpec) -> tuple[str | None, PhaseResult | None]:
        """features/cognitive_trace.feature: check the raw GREEN reply's trace
        against the curated ids served this attempt, before any fence or
        patch is applied. Returns (accepted trace text, None), or (None, the
        TRACE_INVALID failure) -- a failed attempt like any other, never
        counted as a patch failure. (None, None) when the trace is off."""
        # getattr and `is not True`: a test-double worker need not know about
        # the trace, and a MagicMock's auto-attribute must not turn it on.
        if getattr(self._worker, "cognitive_trace", False) is not True:
            return None, None
        reply = self._worker.last_reply
        checked = check_reply(
            reply, curated_ids=list(self._worker.last_curated_ids), callers=list(spec.caller_modules),
            # features/cognitive_trace_spec_rules.feature part 2: each [Rn]
            # rule the scenario is tagged with must be stated by id.
            spec_rule_ids=[
                rule["id"]
                for rule in scenario_spec_rules(spec.gherkin_context, spec.scenario_name)
            ],
        )
        if not checked["ok"]:
            error = "TRACE_INVALID: " + "; ".join(checked["errors"])
            self._record_gate("trace", False, error)
            self._record_usage(spec.cycle_number)
            return None, PhaseResult(
                passed=False, output="",
                error=error,
                retrieved_bullet_ids=list(self._worker.last_retrieved_bullet_ids),
            )
        # features/cognitive_trace.feature R11: unacknowledged curated rules
        # pass, and show as the gate's detail.
        self._record_gate("trace", True, "; ".join(checked["warnings"]))
        return split_reply(reply)["trace"], None

    def run_refactor(self, spec: PodSpec) -> PhaseResult:
        self.last_gates = []
        self.last_phase_files = None
        spec = self._with_import_path(spec)
        self._record_docstring_baseline(spec)
        test_code = spec.test_file.read_text() if spec.test_file.exists() else ""
        current_code = spec.implementation_file.read_text() if spec.implementation_file.exists() else ""
        lint = self._lint_feedback(spec, current_code)
        refactored_code, early_result = self._prepare_refactor(spec, current_code, lint)
        if early_result is not None:
            return early_result
        return self._finish_refactor(spec, test_code, current_code, refactored_code)

    def _prepare_refactor(
        self, spec: PodSpec, current_code: str, lint: str,
    ) -> tuple[str | None, PhaseResult | None]:
        """Generate and validate the proposed REFACTOR code, recording its gates."""
        spec = self._with_refactor_scope(spec, current_code)
        try:
            if self._use_patch_mode and current_code:
                # SEARCH/REPLACE blocks, not a whole-file regeneration
                # that a large module's response can truncate.
                patch_text = self._worker.generate_refactor_patch(
                    spec, current_code=current_code, lint=lint,
                )
                self._record_gate("model reply", True)
                if patch_text.strip() == NO_REFACTOR_CHANGES:
                    self._record_usage(spec.cycle_number)
                    return None, PhaseResult(passed=True, output="REFACTOR: no changes proposed")
                patch = apply_patch(current_code, patch_text, protected_shape=self._protected_shape)
                self._record_gate("patch applied", patch.success, patch.error or "")
                if not patch.success:
                    return None, self._refactor_skipped(spec, f"patch did not apply: {patch.error}")
                refactored_code = patch.code
            else:
                refactored_code = self._worker.generate_refactor(
                    spec, current_code=current_code, lint=lint,
                )
                self._record_gate("model reply", True)
                syntax_error = self._record_refactor_syntax_gate(refactored_code)
                if syntax_error is not None:
                    # Typically a truncated response on a large module.
                    return None, self._refactor_skipped(
                        spec, f"output is not valid Python: {syntax_error}"
                    )
        except Exception as exc:
            last_gate = self.last_gates[-1]["gate"] if self.last_gates else None
            model_reply_failed = last_gate != "model reply"
            if model_reply_failed:
                self._record_gate("model reply", False, str(exc))
            if isinstance(exc, ForbiddenImportError):
                self._record_usage(spec.cycle_number)
                return None, PhaseResult(passed=False, output="", error=f"ForbiddenImport: {exc}")
            if model_reply_failed:
                return None, self._refactor_skipped(spec, f"model reply failed: {exc}")
            self._record_usage(spec.cycle_number)
            return None, PhaseResult(passed=False, output="", error=str(exc))
        return refactored_code, None

    def _with_refactor_scope(self, spec: PodSpec, current_code: str) -> PodSpec:
        """`spec` with refactor_scope set to the units this cycle's GREEN
        changed, the ones the "refactor scope" gate allows, so REFACTOR's
        prompt can name them (features/refactor_scope_prompt.feature, glue).
        Unchanged when the cycle start is unknown or either source doesn't
        parse: the prompt then carries no note."""
        cycle_start = self._cycle_start_impl.get((str(spec.implementation_file), spec.cycle_number))
        if cycle_start is None:
            return spec
        try:
            scope = sorted(changed_units(cycle_start, current_code))
        except SyntaxError:
            return spec
        return dataclasses.replace(spec, refactor_scope=scope)

    def _record_refactor_syntax_gate(self, code: str) -> str | None:
        """Validate generated REFACTOR code and record the syntax gate."""
        error = _syntax_error(code)
        self._record_gate("valid Python", error is None, error or "")
        return error

    def _finish_refactor(
        self, spec: PodSpec, test_code: str, current_code: str, refactored_code: str,
    ) -> PhaseResult:
        """Apply REFACTOR checks, pulse the proposal, and commit only on success."""
        try:
            self._import_filter.check(refactored_code, baseline=current_code)
        except Exception as exc:
            self._record_gate("import filter", False, str(exc))
            self._record_usage(spec.cycle_number)
            if isinstance(exc, ForbiddenImportError):
                return PhaseResult(passed=False, output="", error=f"ForbiddenImport: {exc}")
            return PhaseResult(passed=False, output="", error=str(exc))
        self._record_gate("import filter", True)

        if self._module_patch_check:  # features/module_patching.feature R5
            patches = new_module_patches(current_code, refactored_code)
            detail = f"changes another module: {', '.join(patches)}" if patches else ""
            self._record_gate("module patching", not patches, detail)
            if patches:
                return self._refactor_skipped(spec, detail)

        cycle_start = self._cycle_start_impl.get((str(spec.implementation_file), spec.cycle_number))
        if cycle_start is not None:
            try:
                outside = out_of_scope_changes(cycle_start, current_code, refactored_code)
            except SyntaxError:
                outside = []  # the pulse reports the real error
            detail = f"touched code outside this cycle's change: {', '.join(outside)}" if outside else ""
            self._record_gate("refactor scope", not outside, detail)
            if outside:
                return self._refactor_skipped(spec, detail)

        if self._refactor_size_check:  # features/refactor_size.feature R3
            growth = refactor_growth(current_code, refactored_code)
            if growth is not None:
                before, after = growth
                detail = f"made the code bigger: {before} to {after} code nodes"
                self._record_gate("refactor size", False, detail)
                return self._refactor_skipped(spec, detail)
            self._record_gate("refactor size", True)

        files = self._sibling_files(spec)
        files.update(self._guard_tests(spec))
        for target in spec.extra_target_files:
            if target.exists():
                files[self._key(target)] = target.read_text()
        files[self._key(spec.test_file)] = test_code
        files[self._key(spec.implementation_file)] = refactored_code
        self.last_phase_files = {str(spec.implementation_file): refactored_code}
        try:
            result = self._sandbox_run("REFACTOR", self._orchestrator.pulse, files)
        except SecurityBreachError as exc:
            self._record_sandbox_gates()
            self._record_usage(spec.cycle_number)
            return PhaseResult(passed=False, output="", error=f"SecurityBreach: {exc}")
        self._record_sandbox_gates()

        # Only keep the refactor if it didn't break the tests — a failed
        # refactor must not clobber a working implementation on disk.
        if result.passed:
            commit_to_disk(refactored_code, spec.implementation_file)
        self._record_usage(spec.cycle_number)
        return result

    def mutation_advice(self, spec: PodSpec) -> dict | None:
        """features/mutation_advice.feature (glue): mutants of the lines this
        cycle wrote, each run in the sandbox against the module's own test
        file. A mutant whose run passes survived: no test checks that line.
        Advice only -- it never changes the cycle's outcome or its files.
        None when off, or when the cycle left the implementation unchanged.
        The guard tests of other modules are not run, to keep each mutant
        to one short test run. "seconds" is the time all the mutants took."""
        if not self._mutation_advice or not spec.implementation_file.exists():
            return None
        start = self._cycle_start_impl.get((str(spec.implementation_file), spec.cycle_number))
        final = spec.implementation_file.read_text()
        if start is None or final == start:
            return None
        mutants = line_mutants(final, changed_lines(start, final), limit=self._mutation_limit)
        impl_key = self._key(spec.implementation_file)
        files = self._sibling_files(spec)
        if spec.test_file.exists():
            files[self._key(spec.test_file)] = spec.test_file.read_text()
        started = time.monotonic()
        outcomes = self._mutant_outcomes(spec, files, impl_key, final, mutants)
        seconds = round(time.monotonic() - started, 3)
        self.mutation_seconds += seconds
        if outcomes is None:
            logger.warning("PythonLanguagePod: mutation advice skipped: the tests fail without a mutant")
            return {
                "mutants": len(mutants), "killed": 0, "errors": 0, "survivors": [],
                "seconds": seconds, "skipped": "the tests fail without a mutant",
                "gate": {"gate": "mutation", "passed": True, "detail": ""},
            }
        survivors = [
            {"line": mutant["line"], "description": mutant["description"]}
            for mutant, outcome in zip(mutants, outcomes, strict=True)
            if outcome == "survived"
        ]
        errors = outcomes.count("error")
        report = mutation_report(impl_key, survivors)
        # "text": the survivor's line as this cycle left it, so the recheck
        # can find it again after later cycles move it.
        final_lines = final.splitlines()
        self.mutation_findings.extend(
            {"path": impl_key, **survivor, "text": final_lines[survivor["line"] - 1]}
            for survivor in survivors
        )
        self._mutation_specs[impl_key] = spec
        return {
            "mutants": len(mutants),
            "killed": outcomes.count("killed"),
            "errors": errors,
            "survivors": survivors,
            "seconds": seconds,
            "gate": {"gate": "mutation", "passed": not survivors, "detail": report},
        }

    def run_rule_probes(self, spec: PodSpec, source: str) -> str:
        """features/rule_probes.feature (glue): the probe file, run once in
        the sandbox beside the implementation and its siblings, without the
        build's own tests. Returns pytest's output, for probe_outcomes."""
        files = self._sibling_files(spec)
        files[self._key(spec.implementation_file)] = spec.implementation_file.read_text()
        files[self._key(spec.test_file.with_name("test_ace_rule_probes.py"))] = source
        result = self._orchestrator.pulse(files)
        return f"{result.output}\n{result.error or ''}"

    def recheck_mutations(self) -> dict | None:
        """features/mutation_recheck.feature (glue): each finding's mutant
        made again in its file's final code and run against that file's
        final tests, in one session per file. Returns {"findings": the
        survivors still alive, with their line in the final code,
        "killed", "gone" (the line was rewritten), "errors", "seconds"};
        None when there are no findings. Advice only, like the per-cycle
        runs."""
        if not self.mutation_findings:
            return None
        started = time.monotonic()
        alive: list[dict] = []
        killed = gone = errors = 0
        by_path: dict[str, list[dict]] = {}
        for finding in self.mutation_findings:
            by_path.setdefault(str(finding["path"]), []).append(finding)
        for impl_key, findings in by_path.items():
            spec = self._mutation_specs.get(impl_key)
            if spec is None or not spec.implementation_file.exists():
                errors += len(findings)
                continue
            final = spec.implementation_file.read_text()
            plan = recheck_plan(final, findings)
            runnable = [entry for entry in plan if entry["source"] is not None]
            gone += len(plan) - len(runnable)
            files = self._sibling_files(spec)
            if spec.test_file.exists():
                files[self._key(spec.test_file)] = spec.test_file.read_text()
            outcomes = self._mutant_outcomes(spec, files, impl_key, final, runnable)
            if outcomes is None:
                logger.warning("PythonLanguagePod: mutation recheck skipped: the final tests fail")
                errors += len(runnable)
                continue
            for entry, outcome in zip(runnable, outcomes, strict=True):
                if outcome == "survived":
                    alive.append({"path": impl_key, "line": entry["line"],
                                  "description": entry["description"], "text": entry["text"]})
                elif outcome == "killed":
                    killed += 1
                else:
                    errors += 1
        return {"findings": alive, "killed": killed, "gone": gone, "errors": errors,
                "seconds": round(time.monotonic() - started, 3)}

    def _mutant_outcomes(
        self, spec: PodSpec, files: dict[str, str], impl_key: str, final: str, mutants: list[dict],
    ) -> list[str] | None:
        """One outcome per mutant ("survived", "killed" or "error"), or None
        when the tests fail without a mutant. All in one sandbox session
        when the orchestrator can (run_mutants); otherwise one pulse each."""
        if not mutants:
            return []
        test_ids = [self._key(spec.test_file)] if spec.test_file.exists() else []
        module = impl_key.removesuffix(".py").replace("/", ".").removesuffix(".__init__")
        try:
            outcomes = self._orchestrator.run_mutants(
                {**files, impl_key: final}, test_ids, module, [m["source"] for m in mutants],
            )
        except NotImplementedError:
            outcomes = False
        except Exception as exc:  # a session that can't run kills nothing
            logger.warning("PythonLanguagePod: mutant session failed: %s", exc)
            return ["error"] * len(mutants)
        if outcomes is None or (isinstance(outcomes, list) and len(outcomes) == len(mutants)):
            return outcomes
        result: list[str] = []
        for mutant in mutants:
            try:
                pulse = self._sandbox_run(
                    "mutation", self._orchestrator.pulse, {**files, impl_key: mutant["source"]},
                )
            except Exception as exc:  # a run that can't finish kills nothing
                logger.warning("PythonLanguagePod: mutant run failed: %s", exc)
                result.append("error")
                continue
            result.append("survived" if pulse.passed else "killed")
        return result

    def _refactor_skipped(self, spec: PodSpec, reason: str) -> PhaseResult:
        """REFACTOR produced nothing usable. The GREEN code already on
        disk passed and is untouched, so the cycle stands; nothing was
        pulsed. A refactor that applies but breaks tests is still a failure."""
        logger.warning("PythonLanguagePod: REFACTOR skipped, keeping GREEN code -- %s", reason)
        self._record_usage(spec.cycle_number)
        return PhaseResult(passed=True, output=f"REFACTOR skipped ({reason}); GREEN code kept")

    def _sandbox_run(self, purpose: str, operation, files: dict[str, str], *args):
        """Run one sandbox operation and best-effort emit its start and end events."""
        sink = self.event_sink

        def emit(event: dict[str, object]) -> None:
            if sink is None:
                return
            try:
                sink("pulse", event)
            except Exception as exc:  # noqa: BLE001 -- a sink never breaks a run
                if not getattr(self, "_sink_warned", False):
                    self._sink_warned = True
                    logger.warning("PythonLanguagePod: event sink failed: %s", exc)

        if sink is not None:
            describe = getattr(self._orchestrator, "describe", None)
            try:
                sandbox = describe() if callable(describe) else None
            except Exception:
                sandbox = None
            if not isinstance(sandbox, dict):
                sandbox = None
            start = {
                "stage": "start",
                "purpose": purpose,
                "files": len(files),
                "tests": sorted(key for key in files if Path(key).name.startswith("test_")),
                "sandbox": sandbox,
            }
            emit(start)

        started = time.monotonic()
        try:
            result = operation(files, *args)
        except BaseException as exc:
            seconds = round(time.monotonic() - started, 3)
            gates = getattr(self._orchestrator, "last_gates", None)
            end = {
                "stage": "end",
                "purpose": purpose,
                "passed": False,
                "seconds": seconds,
                "error": f"{type(exc).__name__}: {exc}",
                "output": "",
                "gates": list(gates) if isinstance(gates, list) and purpose != "call trace" else [],
            }
            emit(end)
            raise

        seconds = round(time.monotonic() - started, 3)
        gates = getattr(self._orchestrator, "last_gates", None)
        is_trace = purpose == "call trace"
        end = {
            "stage": "end",
            "purpose": purpose,
            "passed": True if is_trace else result.passed is True,
            "seconds": seconds,
            "error": None if is_trace else result.error,
            "output": (result if is_trace else result.output)[-2000:],
            "gates": [] if is_trace or not isinstance(gates, list) else list(gates),
        }
        emit(end)
        return result

    def set_event_sink(self, sink) -> None:
        """Set or clear the event sink shared with the worker."""
        if sink is not None and not callable(sink):
            raise TypeError(f"event sink must be callable or None, got {type(sink).__name__}")
        self.event_sink = sink
        self._worker.event_sink = sink

    def token_usage(self) -> list[TokenUsage]:
        return self._usage.log()

    def protected_symbols(self) -> list[str] | None:
        """Sorted names of every protected top-level class/function from
        `module_contract_scaffold`, or None if this file isn't schema-driven
        (`self._protected_shape` unset). Read defensively by
        `TDDCycleRunner._learn()` (via `getattr(pod, "protected_symbols",
        lambda: None)()` -- not every `LanguagePod` implements this) to tell
        the Reflector these types are fixed by contract, not ordinary
        negotiable code."""
        if self._protected_shape is None:
            return None
        return sorted({*self._protected_shape.classes, *self._protected_shape.functions})

    def use_llm_client(self, client) -> None:
        """Per-cycle model routing (features/per_cycle_model_routing.feature):
        make `client` the worker's model for the calls that follow. Unlike
        run_green's one-call escalation swap, it stays until the next call."""
        self._worker.llm_client = client
        self._usage.wrap(client)

    def _sibling_files(self, spec: PodSpec, exclude: set[str] | None = None) -> dict[str, str]:
        """Already-built sibling project modules to pulse alongside the
        target module, so `from <sibling> import ...` resolves during
        RED/GREEN/REFACTOR instead of failing at collection every cycle
        -- mirrors module_architect.validate_module's `extra_files`
        mechanism for the batch `ace project` path, which this
        iterative path never had. Keyed by filename, matching the flat
        namespace PodmanRunner mounts pulsed files into; excludes `exclude`
        (defaults to just the target module's own implementation file --
        multi-file GREEN passes every target file's name
        here too), whose freshly generated/patched content the caller sets
        separately and must win over any stale on-disk copy this glob would
        otherwise pick up.
        """
        if exclude is None:
            exclude = {self._key(spec.implementation_file)}
        if self._package_layout:
            return self._package_files(exclude)
        src_dir = self._project_root / "src"
        if not src_dir.is_dir():
            src_dir = self._project_root / "lib"
        if not src_dir.is_dir():
            src_dir = self._project_root
        files: dict[str, str] = {}
        for path in sorted(src_dir.rglob("*.py")):
            if path.name in exclude:
                continue
            files[path.name] = path.read_text()
        return files

    def _guard_tests(self, spec: PodSpec) -> dict[str, str]:
        """Other test files that import the target module or an --edit file
       , to run alongside the feature's own test in every GREEN and
        REFACTOR pulse -- otherwise a change that breaks them still
        "passes" (seen live: a REFACTOR broke 10 of another feature's tests
        in the same module and the build reported Done).

        Best-effort: each candidate must pass once against the code as it
        stands before this build changes it, so a file that can't run in
        the sandbox (a package the image lacks) or was already failing
        never blocks a pulse. Resolved once per target set, so the cost is
        one or two extra pulses per build, no LLM calls. {} for a module
        that doesn't exist yet -- nothing else can depend on it.
        """
        targets = [spec.implementation_file, *spec.extra_target_files]
        cache_key = tuple(sorted(self._key(t) for t in targets))
        if cache_key in self._guard_cache:
            return self._guard_cache[cache_key]
        guards, selection, candidate_count, cached = self._resolve_guard_selection(spec, targets)
        self.last_guard_selection = selection
        self._guard_cache[cache_key] = guards
        self._guard_summary[cache_key] = (len(guards), candidate_count - len(guards))
        if candidate_count:
            suffix = " (baseline cached)" if cached else ""
            logger.info(
                "PythonLanguagePod: guarding %s with %d other test file(s)%s%s",
                self._key(spec.implementation_file), len(guards),
                f" ({candidate_count - len(guards)} skipped: fail at baseline)"
                if len(guards) < candidate_count else "",
                suffix,
            )
        return guards

    def _resolve_guard_selection(
        self, spec: PodSpec, targets: list[Path],
    ) -> tuple[dict[str, str], dict[str, object], int, bool]:
        """Resolve guard candidates from the persistent baseline cache or pulses."""
        candidates: dict[str, str] = {}
        found_by: dict[str, list[dict[str, str]]] = {}
        if spec.implementation_file.exists():
            candidates = self._guard_candidates(spec, targets)
            found_by = self._guard_import_matches(candidates, targets)

        if not candidates:
            selection = self._make_guard_selection(spec, candidates, {}, found_by, [])
            return {}, selection, 0, False

        combined_files = {**self._baseline_files(spec, targets), **candidates}
        digest = self._guard_cache_digest(targets, combined_files)
        cached_selection = self._read_guard_cache(digest, candidates)
        if cached_selection is not None:
            guards = {key: candidates[key] for key in cached_selection["guards"]}
            selection = self._make_guard_selection(
                spec, candidates, guards, cached_selection["found_by"],
                cached_selection["skipped"],
            )
            return guards, selection, len(candidates), True

        guards, skipped = self._baseline_passing(spec, targets, candidates)
        selection = self._make_guard_selection(spec, candidates, guards, found_by, skipped)
        self._write_guard_cache(digest, selection)
        return guards, selection, len(candidates), False

    def _make_guard_selection(
        self, spec: PodSpec, candidates: dict[str, str], guards: dict[str, str],
        found_by: dict[str, list[dict[str, str]]], skipped: list[dict[str, str | None]],
    ) -> dict[str, object]:
        """Return the stable five-field guard selection record."""
        return {
            "target": self._key(spec.implementation_file),
            "candidates": sorted(candidates),
            "guards": sorted(guards),
            "found_by": found_by,
            "skipped": sorted(skipped, key=lambda item: item["path"] or ""),
        }

    def _guard_cache_digest(
        self, targets: list[Path], files: dict[str, str],
    ) -> str:
        """Digest target keys, staged baseline inputs, and sandbox identity."""
        describe = getattr(self._orchestrator, "describe", None)
        try:
            sandbox = describe() if callable(describe) else None
        except Exception:
            sandbox = None
        if not isinstance(sandbox, dict):
            sandbox = None
        return _guard_digest([self._key(target) for target in targets], files, sandbox)

    def _read_guard_cache(
        self, digest: str, candidates: dict[str, str],
    ) -> dict[str, object] | None:
        """Return a validated persisted selection for this candidate set, if present."""
        path = Path(self._project_root) / ".ace" / "runs" / "cache" / "guard_baseline.json"
        return _load_guard_selection(path, digest, candidates)

    def _write_guard_cache(self, digest: str, selection: dict[str, object]) -> None:
        """Persist a resolved selection and retain the 20 newest cache entries."""
        path = Path(self._project_root) / ".ace" / "runs" / "cache" / "guard_baseline.json"
        entries = _read_guard_baseline_entries(path)
        entries[digest] = {"selection": selection, "saved": float(time.time())}
        entries = _recent_guard_baseline_entries(entries)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_text(json.dumps({"version": 1, "entries": entries}, sort_keys=True))
            os.replace(tmp, path)
        except OSError:
            logger.warning("PythonLanguagePod: could not write guard-baseline cache")

    def _guard_import_matches(
        self, candidates: dict[str, str], targets: list[Path],
    ) -> dict[str, list[dict[str, str]]]:
        """Record which target or caller modules each candidate imports."""
        target_modules = {self._module_name(target) for target in targets}
        caller_modules = {
            self._module_name(path) for path in self._callers_of(targets)
        }
        module_roles = sorted(
            {(module, "target") for module in target_modules}
            | {(module, "caller") for module in caller_modules}
        )
        return {
            key: [
                {"module": module, "role": role}
                for module, role in module_roles
                if _imports_any(source, {module})
            ]
            for key, source in candidates.items()
        }

    def _guard_candidates(self, spec: PodSpec, targets: list[Path]) -> dict[str, str]:
        """test_*.py files beside spec.test_file whose imports name a target
        or a 1-degree caller of one (cognitive_trace.feature part 3)."""
        modules = {self._module_name(t) for t in [*targets, *self._callers_of(targets)]}
        test_dir = spec.test_file.parent
        if not test_dir.is_dir():
            return {}
        own = spec.test_file.resolve()
        found: dict[str, str] = {}
        for path in sorted(test_dir.glob("test_*.py")):
            if path.resolve() == own:
                continue
            source = path.read_text(encoding="utf-8")
            if _imports_any(source, modules):
                found[self._key(path)] = source
        return found

    def _callers_of(self, targets: list[Path]) -> list[Path]:
        """Every project file importing a target directly, from a live scan
        of the source root (not only the callers the prompt had room for);
        [] when the scan fails or there is no source root."""
        from acezero.utils.dependency_graph import neighbourhood, scan

        root = Path(self._project_root).resolve()
        src_root = self._src_dir.resolve()
        if not src_root.is_dir():
            return []
        try:
            graph = scan(src_root, repo_root=root)
            relative = [Path(t).resolve().relative_to(root).as_posix() for t in targets]
        except (ValueError, OSError):
            return []
        callers: list[Path] = []
        for target in relative:
            for entry in neighbourhood(graph, target, max_depth=1):
                path = root / entry["path"]
                if entry["reason"] == "caller" and path not in callers:
                    callers.append(path)
        return callers

    def _module_name(self, path: Path) -> str:
        """Import name of a project file: its stem (flat layout) or its
        dotted project-relative path (package layout)."""
        return ".".join(Path(self._key(path)).with_suffix("").parts)

    def _baseline_passing(
        self, spec: PodSpec, targets: list[Path], candidates: dict[str, str],
    ) -> tuple[dict[str, str], list[dict[str, str | None]]]:
        """The candidates that pass against the current on-disk code: all of
        them in one pulse when possible, else each checked on its own. Also
        returns the ones that failed, each with its own pulse's error and
        output tail (for last_guard_selection)."""
        return self._baseline_guard_results(self._baseline_files(spec, targets), candidates)

    def _baseline_files(self, spec: PodSpec, targets: list[Path]) -> dict[str, str]:
        """The files every baseline run holds: the source tree and each existing target."""
        baseline_files = self._sibling_files(spec, exclude=set())
        for target in targets:
            if target.exists():
                baseline_files[self._key(target)] = target.read_text()
        return baseline_files

    def _baseline_guard_results(
        self, baseline_files: dict[str, str], candidates: dict[str, str],
    ) -> tuple[dict[str, str], list[dict[str, str | None]]]:
        """Return candidates that pass the baseline pulse and record individual failures."""
        try:
            combined_result = self._sandbox_run(
                "guard baseline", self._orchestrator.pulse, {**baseline_files, **candidates}
            )
        except Exception as exc:  # noqa: BLE001 -- best-effort; never block the build
            logger.warning("PythonLanguagePod: guard-test baseline pulse failed: %s", exc)
        else:
            if combined_result.passed:
                return candidates, []
            if not is_security_failure(combined_result):
                failures = _named_failures(combined_result.output or "", candidates)
                if failures:
                    return self._baseline_named_rechecks(
                        baseline_files, candidates, failures, combined_result.error,
                        combined_result.output or "",
                    )

        return self._baseline_each(baseline_files, candidates)

    def _baseline_named_rechecks(
        self, baseline_files: dict[str, str], candidates: dict[str, str],
        failures: dict[str, list[str]], error: str | None, output: str,
    ) -> tuple[dict[str, str], list[dict[str, str | None]]]:
        """Drop named baseline failures, recheck remaining candidates, then fall back individually."""
        pending_candidates = dict(candidates)
        skipped: list[dict[str, str | None]] = []

        def record_named_failures(
            named: dict[str, list[str]], run_error: str | None, run_output: str
        ) -> None:
            for key in list(pending_candidates):
                lines = named.get(key)
                if lines:
                    skipped.append({
                        "path": key, "error": run_error, "output": "".join(lines)[-2000:],
                    })
                    del pending_candidates[key]

        record_named_failures(failures, error, output)
        for recheck_number in range(1, 4):
            if not pending_candidates:
                return {}, skipped
            try:
                result = self._sandbox_run(
                    f"guard baseline: recheck {recheck_number}", self._orchestrator.pulse,
                    {**baseline_files, **pending_candidates},
                )
            except Exception as exc:  # noqa: BLE001 -- best-effort; never block the build
                logger.warning("PythonLanguagePod: guard-test baseline pulse failed: %s", exc)
                break
            if result.passed:
                return pending_candidates, skipped
            if is_security_failure(result):
                break
            failures = _named_failures(result.output or "", pending_candidates)
            if not failures:
                break
            record_named_failures(failures, result.error, result.output or "")
        guards, individual_skipped = self._baseline_each(baseline_files, pending_candidates)
        return guards, skipped + individual_skipped

    def _baseline_each(
        self, baseline_files: dict[str, str], candidates: dict[str, str],
    ) -> tuple[dict[str, str], list[dict[str, str | None]]]:
        """Return candidates that pass individual baseline pulses and their skipped records."""
        guards: dict[str, str] = {}
        skipped: list[dict[str, str | None]] = []
        for key in sorted(candidates):
            try:
                result = self._sandbox_run(
                    f"guard baseline: {key}", self._orchestrator.pulse,
                    {**baseline_files, key: candidates[key]},
                )
            except Exception as exc:  # noqa: BLE001 -- best-effort; never block the build
                logger.warning("PythonLanguagePod: guard-test baseline pulse failed: %s", exc)
                error = f"{type(exc).__name__}: {exc}"
                output = ""
            else:
                if result.passed:
                    guards[key] = candidates[key]
                    continue
                error = result.error
                output = result.output[-2000:]

            skipped.append({"path": key, "error": error, "output": output})
        return guards, skipped

    def _package_files(self, exclude: set[str]) -> dict[str, str]:
        """Package layout: the whole source-root tree (every .py, __init__.py
        included, so `src.*` / `<pkg>.*` imports resolve) plus
        tests/conftest.py, keyed by project-relative path, and each of
        source_packages under its own name (features/edit_file_staging.feature
        part 2); a project file wins a clash. Attempt archives and caches are
        skipped."""
        root = Path(self._project_root)
        files: dict[str, str] = {}
        for package_dir in self._source_packages:
            for path in sorted(package_dir.rglob("*.py")):
                if "__pycache__" in path.parts or "attempts" in path.parts:
                    continue
                key = f"{package_dir.name}/{path.relative_to(package_dir).as_posix()}"
                if key not in exclude:
                    files.setdefault(key, path.read_text())

        candidates = sorted(self._src_dir.rglob("*.py")) if self._src_dir.is_dir() else []
        for extra in ("tests/conftest.py", "tests/__init__.py"):
            if (root / extra).is_file():
                candidates.append(root / extra)
        for path in candidates:
            if "__pycache__" in path.parts or "attempts" in path.parts:
                continue
            key = self._key(path)
            if key not in exclude:
                files[key] = path.read_text()
        return files

    def _failed_attempt(
        self, spec: PodSpec, gate: str, error: str,
        retrieved_bullet_ids: list[str] | None = None,
    ) -> PhaseResult:
        """Record one failed phase attempt and return its unchanged result."""
        self._record_usage(spec.cycle_number)
        self._record_gate(gate, False, error)
        return PhaseResult(
            passed=False, output="", error=error,
            retrieved_bullet_ids=retrieved_bullet_ids,
        )

    def _record_gate(self, name: str, passed: bool, detail: str = "") -> None:
        """Append one phase check to the ordered gate record."""
        self.last_gates.append({"gate": name, "passed": passed, "detail": detail})

    def _record_sandbox_gates(self) -> None:
        """Append the orchestrator's gate records when it exposes a list."""
        gates = getattr(self._orchestrator, "last_gates", None)
        if isinstance(gates, list):
            self.last_gates.extend(list(gates))

    def _record_usage(self, cycle_number: int) -> None:
        self._usage.record(cycle_number)


def _named_failures(output: str, keys: Iterable[str]) -> dict[str, list[str]]:
    """Return matching FAILED and ERROR output lines grouped by path."""
    allowed = set(keys)
    failures: dict[str, list[str]] = {}
    for line in output.splitlines():
        if not line.startswith(("FAILED ", "ERROR ")):
            continue
        path = _failure_path(line)
        if path in allowed:
            failures.setdefault(path, []).append(line + "\n")
    return failures


def _failure_path(line: str) -> str:
    """Extract a workspace-relative test path from a FAILED or ERROR line."""
    remainder = line.split(" ", 1)[1]
    path_end = len(remainder)
    for delimiter in ("::", " - "):
        delimiter_index = remainder.find(delimiter)
        if delimiter_index >= 0:
            path_end = min(path_end, delimiter_index)
    path = remainder[:path_end].strip()
    if path.startswith("/workspace/"):
        path = path[len("/workspace/"):]
    return path


def _test_source(code: str, qualified_name: str) -> str:
    """The source of test `qualified_name` ("test_x" or "TestCls.test_x") in
    code, for the RED_INVALID message; the name itself if it is not found."""
    import ast

    tree = ast.parse(code)
    *class_name, name = qualified_name.split(".")
    body = tree.body
    if class_name:
        classes = [n for n in body if isinstance(n, ast.ClassDef) and n.name == class_name[0]]
        body = classes[-1].body if classes else []
    defs = [n for n in body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name]
    return (ast.get_source_segment(code, defs[-1]) if defs else None) or qualified_name


def _sibling_modules(files: dict[str, str]) -> dict[str, str]:
    """_sibling_files' {key: source} as {importable module name: source} for
    add_missing_imports: "x.py" -> "x" (flat layout), "pkg/sub/x.py" ->
    "pkg.sub.x" and "pkg/__init__.py" -> "pkg" (package layout). Files
    under tests/ (conftest.py, __init__.py) are not modules a test imports
    names from, so they are left out."""
    modules: dict[str, str] = {}
    for key, source in files.items():
        parts = Path(key).with_suffix("").parts
        if not parts or parts[0] == "tests":
            continue
        if parts[-1] == "__init__":
            parts = parts[:-1]
        if parts:
            modules[".".join(parts)] = source
    return modules


def _ensure_test_import(code: str, module_name: str) -> str:
    """Prepend 'from <module_name> import *' if the module isn't imported at all."""
    import ast
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code
    # A dotted (package-layout) module must be imported by its full path --
    # matching only the first component ("src") would accept any src.* import.
    def _imports_it(name: str) -> bool:
        if "." in module_name:
            return name == module_name or name.startswith(module_name + ".")
        return name.split(".")[0] == module_name

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _imports_it(alias.name):
                    return code
        elif isinstance(node, ast.ImportFrom):
            if _imports_it(node.module or ""):
                return code
    return f"from {module_name} import *\n" + code


def _imports_any(source: str, modules: set[str]) -> bool:
    """True if `source` imports one of `modules` (`import m`, `from m import
    x`, or `from pkg import m` for a dotted m). Static AST scan -- the test
    file is never executed on the host."""
    import ast

    try:
        tree = ast.parse(source)
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(alias.name in modules for alias in node.names):
                return True
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            if node.module in modules:
                return True
            if any(f"{node.module}.{alias.name}" in modules for alias in node.names):
                return True
    return False


def _unparseable_reply(code: str) -> str | None:
    """RED's error for a reply that isn't Python at all (typically the
    model answering in prose), or None if `code` parses.

    Returned as a non-RED_INVALID error with output="", so TDDCycleRunner
    retries RED with it but never feeds it to the Reflector: it's output
    formatting noise, not a test-writing lesson. The bare SyntaxError used to
    reach the retry as "fix this problem in the new test", which sent the
    model to rewrite a test it never wrote; and nobody could see the reply.
    """
    error = _syntax_error(code)
    if error is None:
        return None
    opening = code.strip()[:200]
    logger.warning("PythonLanguagePod: RED reply is not Python (%s): %r", error, opening)
    return (
        f"RED_UNPARSEABLE: your reply was not valid Python ({error}). It began:\n"
        f"{opening}\n"
        "Reply with ONLY the complete test file inside a single ```python block "
        "-- no explanation before or after it."
    )


def _syntax_error(code: str) -> str | None:
    """`code`'s SyntaxError message, or None if it parses."""
    import ast

    try:
        ast.parse(code)
    except SyntaxError as exc:
        return f"{exc.msg} (line {exc.lineno})"
    return None


def _accepts_keyword(func, name: str) -> bool:
    """Whether func can be called with keyword `name` (by name or **kwargs)."""
    try:
        parameters = inspect.signature(func).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(
        parameter.name == name or parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters
    )


def _guard_digest(targets: list[str], files: dict[str, str], sandbox: dict | None) -> str:
    """Return the SHA-256 digest of the normalized guard inputs."""
    file_digests = {
        path: hashlib.sha256(content.encode("utf-8")).hexdigest()
        for path, content in files.items()
    }
    payload = {
        "targets": sorted(targets),
        "files": file_digests,
        "sandbox": sandbox,
    }
    canonical_json = json.dumps(payload, sort_keys=True).encode("utf-8")
    return hashlib.sha256(canonical_json).hexdigest()


def _load_guard_selection(
    path: Path, digest: str, candidates: dict[str, str],
) -> dict[str, object] | None:
    """Load and validate a persisted guard selection, if present."""
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or data.get("version") != 1:
        return None
    entries = data.get("entries")
    if not isinstance(entries, dict):
        return None
    entry = entries.get(digest)
    if not isinstance(entry, dict):
        return None
    selection = entry.get("selection")
    keys = {"target", "candidates", "guards", "found_by", "skipped"}
    if not isinstance(selection, dict) or set(selection) != keys:
        return None
    if selection["candidates"] != sorted(candidates):
        return None
    if not isinstance(selection["guards"], list):
        return None
    if any(key not in candidates for key in selection["guards"]):
        return None
    if not isinstance(selection["found_by"], dict) or not isinstance(selection["skipped"], list):
        return None
    return selection
