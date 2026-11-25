# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""
GoLanguagePod — LanguagePod implementation for Go TDD cycles.

Executes inside a rootless Podman container via PodmanOrchestrator + GoRunner
(acezero-jww) — previously ran go test/gofmt/go vet directly on the
host via subprocess, with none of the isolation Python and TypeScript pods
get (--network none, --cap-drop=all, read-only workspace, gosec static
scanning). LLM generates Go test stubs (run_red) and implementation code
(run_green) directly (no separate GoWorkerAgent, matching the pre-existing
convention). run_refactor runs gofmt + go vet inside the sandbox, without
LLM involvement — gofmt's reformatting is captured via GoRunner's
formatted_files and committed directly, since gofmt is semantics-preserving
by construction (it never needs re-verification against go vet/test).
"""
import logging
import os
import re
from pathlib import Path

from acezero.agents.language_pod import PhaseResult, PodSpec, TokenUsage
from acezero.agents.podman_orchestrator import PodmanOrchestrator, SecurityBreachError
from acezero.agents.usage_meter import UsageMeter
from acezero.utils.patcher import apply_multi_file_patch

logger = logging.getLogger(__name__)

_GO_BULLETS_SECTION = "global-go-bullets"

_DEFAULT_GO_BULLETS = [
    "use errors.New or fmt.Errorf for sentinel errors, not panic",
    "satisfy interfaces implicitly — define the interface at the call site, not the implementation site",
    "prefer channels and goroutines over shared memory for concurrency",
]

_TECH_STACK = {"language": "go", "testing": "go-test"}

# Every pulse is a fresh, ephemeral workspace (see GoRunner's go.mod), so all
# generated files must agree on one package name regardless of what the LLM
# would otherwise guess.
_PACKAGE_NAME = "pulse"


def commit_to_disk(code: str, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".tmp")
    tmp.write_text(code, encoding="utf-8")
    os.replace(tmp, dst)


class GoLanguagePod:
    """
    LanguagePod implementation for Go TDD cycles.

    LLM generates Go test stubs (run_red) and implementation code (run_green).
    run_refactor runs gofmt + go vet without LLM involvement.
    Injects global-go-bullets from PlaybookManager into the GREEN prompt when available.
    """

    def __init__(
        self,
        llm_client,
        project_root: Path,
        orchestrator: PodmanOrchestrator,
        playbook_manager=None,
        retrieval_service=None,
        team_id: str | None = None,
        project_id: str | None = None,
        patch_escalation_threshold: int = 2,
    ) -> None:
        self._llm_client = llm_client
        self._project_root = project_root
        self._orchestrator = orchestrator
        self._playbook_manager = playbook_manager
        # Optional acezero.retrieval.service.InstitutionalKnowledgeService (CGR3),
        # mirrors WorkerAgent's own retrieval_service (acezero#66).
        # None preserves the unconditional-dump behavior exactly.
        self._retrieval_service = retrieval_service
        # Real signal for RetrievalContext (acezero#66 gap 2) -- see
        # WorkerAgent's own fields of the same name for the full rationale.
        # project_path comes from project_root, already tracked above.
        self._team_id = team_id
        self._project_id = project_id
        # Multi-file GREEN only (follow-up to acezero#64/#68) -- there
        # is no general single-file patch mode here; a coordinated multi-file
        # edit is inherently patch-shaped (no whole-file multi-file
        # alternative to fall back to), so spec.extra_target_files alone is
        # sufficient to trigger it. After patch_escalation_threshold
        # consecutive failures on the same file combination, gives up rather
        # than retrying indefinitely.
        self._patch_escalation_threshold = patch_escalation_threshold
        self._patch_failure_counts: dict[str, int] = {}
        # Multi-file GREEN: the cycle each target set's failure count
        # belongs to, and its last PATCH_APPLY_FAILED reason (#80).
        self._multi_file_cycle: dict[str, int] = {}
        self._multi_file_last_error: dict[str, str] = {}
        # features/usage_meter.feature: tokens, calls, cost and model.
        self._usage = UsageMeter()
        self._usage.wrap(self._llm_client)

    def run_red(self, spec: PodSpec) -> PhaseResult:
        try:
            prompt = self._red_prompt(spec)
            response = self._llm_client.generate(prompt)
            test_code = _extract_code(response.get("content", ""))
        except Exception as exc:
            self._record_usage(spec.cycle_number)
            return PhaseResult(passed=False, output="", error=str(exc))

        files: dict[str, str] = {spec.test_file.name: test_code}
        if spec.implementation_file.exists():
            files[spec.implementation_file.name] = spec.implementation_file.read_text(encoding="utf-8")

        try:
            result = self._orchestrator.pulse(files)
        except SecurityBreachError as exc:
            self._record_usage(spec.cycle_number)
            return PhaseResult(passed=False, output="", error=f"SecurityBreach: {exc}")

        if not _is_security_failure(result):
            commit_to_disk(test_code, spec.test_file)
        self._record_usage(spec.cycle_number)
        return result

    def run_green(self, spec: PodSpec) -> PhaseResult:
        test_code = spec.test_file.read_text(encoding="utf-8") if spec.test_file.exists() else ""

        if spec.extra_target_files:
            return self._run_multi_file_green(spec, test_code)

        try:
            bullet_ids, bullets = self._get_go_bullets(spec.feature_requirement)
            prompt = self._green_prompt(spec, bullets, test_code)
            response = self._llm_client.generate(prompt)
            impl_code = _extract_code(response.get("content", ""))
        except Exception as exc:
            self._record_usage(spec.cycle_number)
            return PhaseResult(passed=False, output="", error=str(exc))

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
                retrieved_bullet_ids=bullet_ids,
            )

        if result.passed:
            commit_to_disk(impl_code, spec.implementation_file)
        self._record_usage(spec.cycle_number)
        result.retrieved_bullet_ids = bullet_ids
        return result

    def _run_multi_file_green(self, spec: PodSpec, test_code: str) -> PhaseResult:
        """Coordinated GREEN across implementation_file + extra_target_files
        in one atomic patch (follow-up to acezero#64/#68) -- e.g. a
        change spanning a new sentinel error in one file and a function
        using it in another. Every target file must already exist -- this
        edits existing files, it doesn't create new ones. REFACTOR still
        only touches implementation_file; multi-file refactor is out of
        scope.
        """
        all_targets = [spec.implementation_file, *spec.extra_target_files]
        missing = [str(p) for p in all_targets if not p.exists()]
        if missing:
            self._record_usage(spec.cycle_number)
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
            self._record_usage(spec.cycle_number)
            return PhaseResult(
                passed=False, output="",
                error="MULTI_FILE_GREEN_ESCALATED: repeated patch failures across these "
                      "files -- multi-file GREEN has no whole-file fallback."
                      + (f" Last patch failure: {last_error}" if last_error else ""),
            )

        existing_by_file = {p.name: p.read_text(encoding="utf-8") for p in all_targets}

        try:
            bullet_ids, bullets = self._get_go_bullets(spec.feature_requirement)
            prompt = self._multi_file_green_prompt(spec, bullets, existing_by_file, test_code)
            response = self._llm_client.generate(prompt)
            patch_text = response.get("content", "")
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
            return PhaseResult(
                passed=False, output="", error=f"PATCH_APPLY_FAILED: {patch_result.error}",
                retrieved_bullet_ids=bullet_ids,
            )

        files = dict(patch_result.patched)
        files[spec.test_file.name] = test_code

        try:
            result = self._orchestrator.pulse(files)
        except SecurityBreachError as exc:
            self._record_usage(spec.cycle_number)
            return PhaseResult(
                passed=False, output="", error=f"SecurityBreach: {exc}",
                retrieved_bullet_ids=bullet_ids,
            )

        if result.passed:
            for target in all_targets:
                commit_to_disk(patch_result.patched[target.name], target)
            self._patch_failure_counts[file_key] = 0
        self._record_usage(spec.cycle_number)
        result.retrieved_bullet_ids = bullet_ids
        return result

    def run_refactor(self, spec: PodSpec) -> PhaseResult:
        test_code = spec.test_file.read_text(encoding="utf-8") if spec.test_file.exists() else ""
        impl_code = spec.implementation_file.read_text(encoding="utf-8") if spec.implementation_file.exists() else ""
        files = {
            spec.test_file.name: test_code,
            spec.implementation_file.name: impl_code,
        }
        try:
            result = self._orchestrator.pulse(files)
        except SecurityBreachError as exc:
            self._record_usage(spec.cycle_number)
            return PhaseResult(passed=False, output="", error=f"SecurityBreach: {exc}")

        # gofmt is semantics-preserving by construction (whitespace/style
        # only) — the vet/test pass we just verified against the original
        # source still holds for the reformatted version, no second
        # round-trip needed. Only keep it if the refactor pulse passed; a
        # failed pulse must not clobber a working implementation.
        if result.passed and result.formatted_files:
            formatted_impl = result.formatted_files.get(spec.implementation_file.name)
            if formatted_impl:
                commit_to_disk(formatted_impl, spec.implementation_file)

        self._record_usage(spec.cycle_number)
        return result

    def token_usage(self) -> list[TokenUsage]:
        return self._usage.log()

    # --- internal helpers ---

    def _red_prompt(self, spec: PodSpec) -> str:
        return (
            f"Write a failing Go test for this feature: {spec.feature_requirement}\n"
            f"Output only valid Go code for {spec.test_file.name}. "
            f"Use the standard 'testing' package. The test must fail in the RED phase. "
            f"Do not include an implementation. "
            f"The file must declare 'package {_PACKAGE_NAME}' as its package."
        )

    def _green_prompt(self, spec: PodSpec, bullets: list[str], test_code: str) -> str:
        bullets_section = ""
        if bullets:
            bullets_section = "\n\nGo idioms to apply:\n" + "\n".join(f"- {b}" for b in bullets)
        # Ground truth the RED phase actually wrote -- without this, GREEN was
        # guessing function/struct/field names from `feature_requirement`
        # prose alone, with no way to match whatever RED's own independent
        # LLM call happened to name things (confirmed live: 5/5 GREEN cycles
        # failed identically on `undefined: IngestTelemetry` because GREEN
        # never saw that IngestTelemetry was the name RED had already
        # committed to).
        test_section = f"\n\nTest file to satisfy ({spec.test_file.name}):\n```go\n{test_code}\n```" if test_code else ""
        # Previous cycle's real compiler/test output -- without this, every
        # GREEN retry resent an identical prompt (worse under temperature=0.0
        # LLM clients, which can reproduce the exact same failing output every
        # time), the same "blind retry" failure mode this framework exists to
        # avoid elsewhere. Mirrors WorkerAgent._impl_prompt's error_output
        # handling for the Python pod (acezero/agents/worker_agent.py).
        error_section = f"\n\nPrevious attempt's build/test failure output:\n{spec.error_output}" if spec.error_output else ""
        return (
            f"Write a minimal Go implementation to make the tests pass.\n"
            f"Feature: {spec.feature_requirement}\n"
            f"Implementation file: {spec.implementation_file.name}"
            f"{test_section}"
            f"{bullets_section}"
            f"{error_section}\n"
            f"Output only valid Go code. "
            f"The file must declare 'package {_PACKAGE_NAME}' as its package, "
            f"matching the test file."
        )

    def _multi_file_green_prompt(
        self, spec: PodSpec, bullets: list[str], existing_by_file: dict[str, str], test_code: str,
    ) -> str:
        bullets_section = ""
        if bullets:
            bullets_section = "\n\nGo idioms to apply:\n" + "\n".join(f"- {b}" for b in bullets)
        files_section = "".join(
            f"\n\nExisting file ({filename}):\n```go\n{content}\n```"
            for filename, content in existing_by_file.items()
        )
        test_section = f"\n\nTest file to satisfy ({spec.test_file.name}):\n```go\n{test_code}\n```" if test_code else ""
        error_section = f"\n\nPrevious attempt's build/test failure output:\n{spec.error_output}" if spec.error_output else ""
        return (
            "Modify the EXISTING Go files below so the tests pass, using "
            "SEARCH/REPLACE blocks -- do NOT output whole files. This "
            "change spans multiple files; coordinate the edits across all "
            "of them as needed, but only touch a file if it actually needs to change.\n"
            f"Feature: {spec.feature_requirement}"
            f"{files_section}"
            f"{test_section}"
            f"{bullets_section}"
            f"{error_section}\n\n"
            "Output ONLY one or more '### FILE: <filename>' sections, each "
            "followed by one or more SEARCH/REPLACE blocks, in this EXACT "
            "format, nothing else -- no prose, no markdown fence:\n\n"
            "### FILE: <filename>\n"
            "<<<<<<< SEARCH\n"
            "<exact existing lines to find, copied verbatim from that file above>\n"
            "=======\n"
            "<the replacement lines>\n"
            ">>>>>>> REPLACE\n\n"
            "Rules:\n"
            "- <filename> must be EXACTLY one of the file names given above.\n"
            "- The SEARCH text must match a contiguous block of lines EXACTLY "
            "as they appear in that file above -- copy it, don't retype it "
            "from memory.\n"
            "- Keep each block minimal: only the lines that change, plus "
            "just enough surrounding context to make the match unambiguous "
            "within that file (it must match exactly once).\n"
            f"- Every file must declare 'package {_PACKAGE_NAME}' as its "
            "package, matching the existing convention -- do not change the "
            "package name.\n"
            "- Output multiple '### FILE:' sections to edit multiple files, "
            "and multiple SEARCH/REPLACE blocks within one section for "
            "multiple separate edits to that file.\n"
            "- Do not include a '### FILE:' section for a file that needs no change."
        )

    def _get_go_bullets(self, feature_requirement: str = "") -> tuple[list[str], list[str]]:
        """Returns (bullet_ids, bullet_contents). IDs are empty when falling
        back to _DEFAULT_GO_BULLETS -- those aren't real playbook bullets."""
        if self._retrieval_service is not None:
            try:
                from acezero.retrieval.schemas import RetrievalContext

                context = RetrievalContext(
                    team_id=self._team_id,
                    project_id=self._project_id,
                    project_path=str(self._project_root),
                    tech_stack=dict(_TECH_STACK),
                )
                response = self._retrieval_service.get_guidance_for_implementation(
                    feature_requirement, context=context,
                )
                pairs = [(rb.bullet.id, rb.bullet.content) for rb in response.apply]
            except Exception:
                pairs = None
            if pairs is not None:
                # A genuinely empty result (CGR3 ran, nothing cleared its
                # verdict) is a real answer -- only an exception from the
                # retrieval call falls through to the playbook/defaults
                # path below. _DEFAULT_GO_BULLETS are universal idioms, so
                # an empty result still falls back to them (same reasoning
                # as TypeScriptWorkerAgent._get_hard_rules()).
                if pairs:
                    return [bid for bid, _ in pairs], [content for _, content in pairs]
                return [], list(_DEFAULT_GO_BULLETS)
        if self._playbook_manager is None:
            return [], list(_DEFAULT_GO_BULLETS)
        try:
            pairs = self._playbook_manager.get_bullets_with_ids(_GO_BULLETS_SECTION)
        except Exception:
            return [], list(_DEFAULT_GO_BULLETS)
        if not pairs:
            return [], list(_DEFAULT_GO_BULLETS)
        return [bullet_id for bullet_id, _ in pairs], [content for _, content in pairs]

    def _record_usage(self, cycle_number: int) -> None:
        self._usage.record(cycle_number)


def _is_security_failure(result: PhaseResult) -> bool:
    return result.error is not None and result.error.startswith("Security gate:")


_GO_CODE_START = re.compile(r"^(package\s|import\s|func\s|type\s|var\s|const\s)", re.MULTILINE)


def _extract_code(content: str) -> str:
    # Closing fence = a line of its own; code may hold ``` in a string (#101).
    match = re.search(r"```(?:go)?\n(.*?)^[ \t]*```[ \t]*$", content, re.DOTALL | re.MULTILINE)
    if match:
        return match.group(1).strip()
    # No fence at all -- the LLM occasionally skips it and replies with a
    # conversational preamble ("Let me implement...") directly followed by
    # source. Drop everything before the first line that's actually Go
    # rather than writing the preamble straight into the .go file.
    code_match = _GO_CODE_START.search(content)
    if code_match:
        return content[code_match.start():].strip()
    return content.strip()
