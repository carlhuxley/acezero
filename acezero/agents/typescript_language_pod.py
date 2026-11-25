# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""
TypeScriptLanguagePod — LanguagePod implementation for TypeScript TDD cycles.

Mirrors PythonLanguagePod but uses TypeScriptWorkerAgent for code generation
and TypeScriptRunner for isolated vitest execution. File extensions are .ts
and test files follow the {stem}.test.ts convention.
"""
import logging
import os
from pathlib import Path

from acezero.agents.language_pod import PhaseResult, PodSpec, TokenUsage
from acezero.agents.podman_orchestrator import PodmanOrchestrator, SecurityBreachError
from acezero.agents.usage_meter import UsageMeter
from acezero.utils.patcher import apply_multi_file_patch

logger = logging.getLogger(__name__)


def commit_to_disk(code: str, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".tmp")
    tmp.write_text(code, encoding="utf-8")
    os.replace(tmp, dst)


class TypeScriptLanguagePod:
    """LanguagePod for TypeScript TDD cycles via vitest in a rootless Podman container."""

    def __init__(
        self,
        worker_agent,
        project_root: Path,
        orchestrator: PodmanOrchestrator,
        *,
        patch_escalation_threshold: int = 2,
    ) -> None:
        self._worker = worker_agent
        self._orchestrator = orchestrator
        self._project_root = project_root
        # features/usage_meter.feature: tokens, calls, cost and model.
        self._usage = UsageMeter()
        # Multi-file GREEN only (follow-up to acezero#64/#68) -- there
        # is no general single-file patch mode here, unlike PythonLanguagePod;
        # a coordinated multi-file edit is inherently patch-shaped (no
        # whole-file multi-file alternative exists to fall back to), so
        # spec.extra_target_files alone is sufficient to trigger it. After
        # patch_escalation_threshold consecutive failures on the same file
        # combination, gives up rather than retrying indefinitely.
        self._patch_escalation_threshold = patch_escalation_threshold
        self._patch_failure_counts: dict[str, int] = {}
        # Multi-file GREEN: the cycle each target set's failure count
        # belongs to, and its last PATCH_APPLY_FAILED reason (#80).
        self._multi_file_cycle: dict[str, int] = {}
        self._multi_file_last_error: dict[str, str] = {}
        self._usage.wrap(self._worker.llm_client)

    @staticmethod
    def _ts_spec(spec: PodSpec) -> PodSpec:
        """Normalise PodSpec file paths to TypeScript extensions.

        The planner is language-agnostic and may return Python-style paths
        (test_foo.py / foo.py). Convert them to vitest convention (foo.test.ts / foo.ts).
        """
        import re as _re
        from dataclasses import replace

        impl = spec.implementation_file
        test = spec.test_file

        # impl: anything.py → anything.ts
        if impl.suffix == ".py":
            impl = impl.with_suffix(".ts")

        # test: test_foo.py or foo_test.py → foo.test.ts; foo.py → foo.test.ts
        if test.suffix == ".py":
            stem = _re.sub(r"^test_|_test$", "", test.stem)
            test = test.parent / f"{stem}.test.ts"

        return replace(spec, test_file=test, implementation_file=impl)

    def run_red(self, spec: PodSpec) -> PhaseResult:
        spec = self._ts_spec(spec)
        try:
            existing = spec.test_file.read_text(encoding="utf-8") if spec.test_file.exists() else ""
            code = self._worker.generate_test(spec, existing_code=existing)
            code = _ensure_test_import(code, spec.implementation_file.stem)
        except Exception as exc:
            self._record_usage(spec.cycle_number)
            return PhaseResult(passed=False, output="", error=str(exc))

        pulse_files: dict[str, str] = {spec.test_file.name: code}
        if spec.implementation_file.exists():
            pulse_files[spec.implementation_file.name] = spec.implementation_file.read_text(encoding="utf-8")

        try:
            result = self._orchestrator.pulse(pulse_files)
        except SecurityBreachError as exc:
            self._record_usage(spec.cycle_number)
            return PhaseResult(passed=False, output="", error=f"SecurityBreach: {exc}")

        if not _is_security_failure(result):
            commit_to_disk(code, spec.test_file)
        self._record_usage(spec.cycle_number)
        return result

    def run_green(self, spec: PodSpec) -> PhaseResult:
        spec = self._ts_spec(spec)
        test_code = spec.test_file.read_text(encoding="utf-8") if spec.test_file.exists() else ""

        if spec.extra_target_files:
            return self._run_multi_file_green(spec, test_code)

        try:
            impl_code = self._worker.generate_implementation(
                spec,
                error_output=spec.error_output,
                test_code=test_code,
            )
        except Exception as exc:
            self._record_usage(spec.cycle_number)
            return PhaseResult(passed=False, output="", error=str(exc))

        # getattr, not a direct attribute access: not every worker this pod
        # could be constructed with is a real TypeScriptWorkerAgent.
        retrieved_bullet_ids = list(getattr(self._worker, "last_retrieved_bullet_ids", None) or [])

        files = {
            spec.test_file.name: test_code,
            spec.implementation_file.name: impl_code,
        }

        try:
            result = self._orchestrator.pulse(files)
        except SecurityBreachError as exc:
            self._record_usage(spec.cycle_number)
            return PhaseResult(
                passed=False, output="", error=f"SecurityBreach: {exc}",
                retrieved_bullet_ids=retrieved_bullet_ids,
            )

        if result.passed:
            commit_to_disk(impl_code, spec.implementation_file)
        self._record_usage(spec.cycle_number)
        result.retrieved_bullet_ids = retrieved_bullet_ids
        return result

    def _run_multi_file_green(self, spec: PodSpec, test_code: str) -> PhaseResult:
        """Coordinated GREEN across implementation_file + extra_target_files
        in one atomic patch (follow-up to acezero#64/#68) -- e.g. a
        change spanning a type added in one module and a function using it
        in another. Every target file must already exist -- this edits
        existing files, it doesn't create new ones. extra_target_files must
        already be real TypeScript paths; _ts_spec() only normalizes
        test_file/implementation_file. REFACTOR still only touches
        implementation_file; multi-file refactor is out of scope.
        """
        all_targets = [spec.implementation_file, *spec.extra_target_files]
        missing = [str(p) for p in all_targets if not p.exists()]
        if missing:
            return PhaseResult(
                passed=False, output="",
                error=f"MULTI_FILE_GREEN_MISSING_FILES: target file(s) don't exist yet: "
                      f"{', '.join(missing)} -- multi-file GREEN edits existing files.",
            )

        file_key = "|".join(str(p) for p in all_targets)
        # Per-cycle budget (#80): a count carried over from an earlier
        # cycle's exhausted attempts would escalate every later cycle
        # before a single patch attempt.
        if self._multi_file_cycle.get(file_key) != spec.cycle_number:
            self._multi_file_cycle[file_key] = spec.cycle_number
            self._patch_failure_counts[file_key] = 0
            self._multi_file_last_error.pop(file_key, None)
        if self._patch_failure_counts.get(file_key, 0) >= self._patch_escalation_threshold:
            last_error = self._multi_file_last_error.get(file_key)
            return PhaseResult(
                passed=False, output="",
                error="MULTI_FILE_GREEN_ESCALATED: repeated patch failures across these "
                      "files -- multi-file GREEN has no whole-file fallback."
                      + (f" Last patch failure: {last_error}" if last_error else ""),
            )

        existing_by_file = {p.name: p.read_text(encoding="utf-8") for p in all_targets}

        try:
            patch_text = self._worker.generate_multi_file_patch(
                spec, existing_by_file=existing_by_file,
                error_output=spec.error_output, test_code=test_code,
            )
        except Exception as exc:
            self._record_usage(spec.cycle_number)
            return PhaseResult(passed=False, output="", error=str(exc))

        # Unmarked blocks (no "### FILE:" line) go to the primary module (#81).
        patch_result = apply_multi_file_patch(
            existing_by_file, patch_text, default_file=spec.implementation_file.name,
        )
        if not patch_result.success:
            self._patch_failure_counts[file_key] = self._patch_failure_counts.get(file_key, 0) + 1
            self._multi_file_last_error[file_key] = str(patch_result.error)
            self._record_usage(spec.cycle_number)
            return PhaseResult(passed=False, output="", error=f"PATCH_APPLY_FAILED: {patch_result.error}")

        retrieved_bullet_ids = list(getattr(self._worker, "last_retrieved_bullet_ids", None) or [])

        files = dict(patch_result.patched)
        files[spec.test_file.name] = test_code

        try:
            result = self._orchestrator.pulse(files)
        except SecurityBreachError as exc:
            self._record_usage(spec.cycle_number)
            return PhaseResult(
                passed=False, output="", error=f"SecurityBreach: {exc}",
                retrieved_bullet_ids=retrieved_bullet_ids,
            )

        if result.passed:
            for target in all_targets:
                commit_to_disk(patch_result.patched[target.name], target)
            self._patch_failure_counts[file_key] = 0
        self._record_usage(spec.cycle_number)
        result.retrieved_bullet_ids = retrieved_bullet_ids
        return result

    def run_refactor(self, spec: PodSpec) -> PhaseResult:
        spec = self._ts_spec(spec)
        test_code = spec.test_file.read_text(encoding="utf-8") if spec.test_file.exists() else ""
        current_code = spec.implementation_file.read_text(encoding="utf-8") if spec.implementation_file.exists() else ""
        try:
            refactored_code = self._worker.generate_refactor(spec, current_code=current_code)
        except Exception as exc:
            self._record_usage(spec.cycle_number)
            return PhaseResult(passed=False, output="", error=str(exc))

        files = {
            spec.test_file.name: test_code,
            spec.implementation_file.name: refactored_code,
        }
        try:
            result = self._orchestrator.pulse(files)
        except SecurityBreachError as exc:
            self._record_usage(spec.cycle_number)
            return PhaseResult(passed=False, output="", error=f"SecurityBreach: {exc}")

        # Only keep the refactor if it didn't break the tests — a failed
        # refactor must not clobber a working implementation on disk.
        if result.passed:
            commit_to_disk(refactored_code, spec.implementation_file)
        self._record_usage(spec.cycle_number)
        return result

    def token_usage(self) -> list[TokenUsage]:
        return self._usage.log()

    def _record_usage(self, cycle_number: int) -> None:
        self._usage.record(cycle_number)


def _is_security_failure(result: PhaseResult) -> bool:
    return result.error is not None and result.error.startswith("Security gate:")


def _ensure_test_import(code: str, stem: str) -> str:
    """Prepend a namespace import if the test file has no import from the impl module."""
    import re
    if re.search(rf"""from\s+['"]\./\s*{re.escape(stem)}['"]""", code):
        return code
    # Safety net: namespace import so vitest can at least resolve the module
    return f"import * as {stem} from './{stem}';\n" + code
