# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""
SimulationPod — LanguagePod implementation proving the ACE TDD harness
(TDDCycleRunner -> Reflector -> Curator -> Playbook) is domain-agnostic.

Every other pod (Python/Go/TypeScript) treats a CLI test runner (pytest,
go test, vitest) as its execution oracle. SimulationPod swaps that oracle
for a headless PyBullet physics simulation of a pluggable SimulationScenario
(acezero/agents/simulation_scenario.py) -- peg-in-hole insertion, trajectory
following, or any other physical task a scenario module defines. run_green's
"implementation" is a Python controller script, and passing/failing is
decided by MetricBound thresholds (acezero/agents/simulation_invariants.py)
extracted from a Gherkin spec rather than by assertions in a test file.

SimulationPod itself knows nothing about pegs, holes, or any other physical
specifics -- all of that lives in the scenario it's constructed with.

Structured like GoLanguagePod (LLM prompts built and called directly, no
separate WorkerAgent) rather than PythonLanguagePod, since there's no
existing worker abstraction for controller-script generation.
"""
import dataclasses
import json
import logging
import os
import re
from pathlib import Path

from acezero.agents.import_filter import ForbiddenImportError, ImportFilter
from acezero.agents.language_pod import PhaseResult, PodSpec, TokenUsage
from acezero.agents.simulation_invariants import MetricBound, extract_invariants
from acezero.agents.simulation_oracle import (
    SECURITY_GATE_PREFIX,
    SimulationEnvironmentError,
    SimulationOracle,
)
from acezero.agents.simulation_runner import SimulationTelemetry, summarize_telemetry
from acezero.agents.simulation_scenario import SimulationScenario
from acezero.agents.usage_meter import UsageMeter

logger = logging.getLogger(__name__)

_import_filter = ImportFilter()

# Sections Curator's curate() call actually chooses among (see Curator's
# "Available Sections" prompt block) -- not a simulation-specific section,
# since Curator has no notion of one to target.
_BULLET_SECTIONS = ("strategies_and_hard_rules", "domain_knowledge", "troubleshooting")

# The "implementation" is always a Python controller script verified by a
# PyBullet oracle, not a CLI test runner (see module docstring).
_TECH_STACK = {"language": "python", "testing": "pybullet-oracle"}


def commit_to_disk(code: str, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".tmp")
    tmp.write_text(code, encoding="utf-8")
    os.replace(tmp, dst)


class SimulationPod:
    """
    LanguagePod implementation for a PyBullet-backed TDD cycle, parameterized
    by a SimulationScenario.

    run_red writes the extracted MetricBounds to spec.test_file (the
    scenario's "test") and proves they fail against the scenario's null
    controller. run_green asks the LLM for a controller script and executes
    it through SimulationOracle. run_refactor asks the LLM to refactor the
    controller, re-verifying through the same oracle since (unlike gofmt) an
    LLM refactor of physics control code isn't semantics-preserving by
    construction.
    """

    def __init__(
        self,
        llm_client,
        project_root: Path,
        scenario: SimulationScenario,
        oracle: SimulationOracle | None = None,
        playbook_manager=None,
        retrieval_service=None,
        team_id: str | None = None,
        project_id: str | None = None,
    ) -> None:
        self._llm_client = llm_client
        self._project_root = project_root
        self._scenario = scenario
        self._oracle = oracle or SimulationOracle(scenario)
        # Optional: mirrors GoLanguagePod's _get_go_bullets() pattern. Without
        # this, playbook bullets a Curator wrote from a previous cycle's
        # learning have nowhere to re-enter synthesis -- see docs/adr/004
        # ("no playbook-injection point" gap).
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
        # features/usage_meter.feature: tokens, calls, cost and model.
        self._usage = UsageMeter()
        # Every GREEN/REFACTOR attempt is archived regardless of outcome (see
        # _archive_attempt) -- a failing attempt's code would otherwise be
        # lost entirely, since commit_to_disk only ever writes the winner.
        self._attempt_counter: int = 0
        # Last attempt's diagnosis per cycle, used to detect a retry loop
        # stuck reproducing the identical failure (see _with_stagnation_note).
        self._last_diagnostic: dict[int, str] = {}
        # IDs from the most recent _get_bullets() call. _bullets_section() is
        # shared by GREEN and REFACTOR prompts, but GREEN's own call is
        # always the last one before run_green() reads this (mirrors
        # WorkerAgent.last_retrieved_bullet_ids, acezero/agents/worker_agent.py).
        self.last_retrieved_bullet_ids: list[str] = []
        self._usage.wrap(self._llm_client)

    def run_red(self, spec: PodSpec) -> PhaseResult:
        invariants = self._invariants_for(spec)

        try:
            telemetry = self._oracle.run(self._scenario.null_action_source(), invariants)
        except SimulationEnvironmentError as exc:
            self._record_usage(spec.cycle_number)
            return PhaseResult(passed=False, output="", error=_environment_error_message(exc))

        commit_to_disk(_invariants_to_json(invariants), spec.test_file)
        self._record_usage(spec.cycle_number)
        return PhaseResult(
            passed=telemetry.success,
            output=summarize_telemetry(telemetry, invariants),
            error=None if not telemetry.success else "RED phase unexpectedly succeeded with no controller",
        )

    def run_green(self, spec: PodSpec) -> PhaseResult:
        invariants = self._invariants_for(spec)

        try:
            prompt = self._green_prompt(spec)
            response = self._llm_client.generate(prompt)
            controller_code = _extract_code(response.get("content", ""))
        except Exception as exc:
            self._record_usage(spec.cycle_number)
            return PhaseResult(passed=False, output="", error=_sanitize_error(exc))

        retrieved_bullet_ids = list(self.last_retrieved_bullet_ids)
        archive_base = self._archive_attempt(spec, "green", controller_code)

        try:
            _import_filter.check(controller_code)
        except ForbiddenImportError as exc:
            self._record_usage(spec.cycle_number)
            return PhaseResult(
                passed=False, output="", error=f"ForbiddenImport: {exc}",
                retrieved_bullet_ids=retrieved_bullet_ids,
            )

        result = self._run_oracle(spec, controller_code, invariants, archive_base)
        if result.passed:
            commit_to_disk(controller_code, spec.implementation_file)
        self._record_usage(spec.cycle_number)
        result.retrieved_bullet_ids = retrieved_bullet_ids
        return result

    def run_refactor(self, spec: PodSpec) -> PhaseResult:
        invariants = self._invariants_for(spec)
        current_code = (
            spec.implementation_file.read_text(encoding="utf-8")
            if spec.implementation_file.exists()
            else ""
        )

        try:
            prompt = self._refactor_prompt(current_code, spec.feature_requirement)
            response = self._llm_client.generate(prompt)
            refactored_code = _extract_code(response.get("content", ""))
        except Exception as exc:
            self._record_usage(spec.cycle_number)
            return PhaseResult(passed=False, output="", error=_sanitize_error(exc))

        archive_base = self._archive_attempt(spec, "refactor", refactored_code)

        try:
            _import_filter.check(refactored_code)
        except ForbiddenImportError as exc:
            self._record_usage(spec.cycle_number)
            return PhaseResult(passed=False, output="", error=f"ForbiddenImport: {exc}")

        result = self._run_oracle(spec, refactored_code, invariants, archive_base)
        # A failed refactor must not clobber a working controller on disk.
        if result.passed:
            commit_to_disk(refactored_code, spec.implementation_file)
        self._record_usage(spec.cycle_number)
        return result

    def token_usage(self) -> list[TokenUsage]:
        return self._usage.log()

    # --- internal helpers ---

    def _invariants_for(self, spec: PodSpec) -> list[MetricBound]:
        extracted = extract_invariants(spec.gherkin_context or spec.feature_requirement)
        return extracted if extracted else self._scenario.default_invariants()

    def _run_oracle(
        self, spec: PodSpec, controller_code: str, invariants: list[MetricBound], archive_base: Path,
    ) -> PhaseResult:
        try:
            telemetry = self._oracle.run(controller_code, invariants)
        except SimulationEnvironmentError as exc:
            return PhaseResult(passed=False, output="", error=_environment_error_message(exc))
        self._archive_telemetry(archive_base, telemetry, invariants)
        summary = summarize_telemetry(telemetry, invariants)
        if not telemetry.success:
            summary = self._with_stagnation_note(spec.cycle_number, summary)
        return PhaseResult(
            passed=telemetry.success,
            output=summary,
            error=None if telemetry.success else telemetry.failure_reason,
        )

    def _archive_attempt(self, spec: PodSpec, phase: str, code: str) -> Path:
        """Archives the attempt's code and returns its base path (no
        extension) -- _run_oracle writes a sibling `.json` of raw telemetry
        at this same base so `ace view` can find both by stem (issue: video
        export / attempt inspection)."""
        self._attempt_counter += 1
        attempts_dir = spec.implementation_file.parent / "attempts"
        stem = f"{spec.implementation_file.stem}_cycle{spec.cycle_number}_{phase}_attempt{self._attempt_counter}"
        base = attempts_dir / stem
        commit_to_disk(code, base.with_suffix(".py"))
        return base

    def _archive_telemetry(
        self, base: Path, telemetry: SimulationTelemetry, invariants: list[MetricBound],
    ) -> None:
        """Sibling of the archived attempt code -- telemetry was previously
        produced fresh each run and discarded (only ever reduced to a
        summary string for the LLM prompt), leaving no way to inspect a past
        attempt after the fact. Cheap (no rendering/display cost), so this
        stays unconditional like the code archive above."""
        payload = {
            "telemetry": dataclasses.asdict(telemetry),
            "invariants": [dataclasses.asdict(b) for b in invariants],
        }
        commit_to_disk(json.dumps(payload, indent=2), base.with_suffix(".json"))

    def _with_stagnation_note(self, cycle_number: int, summary: str) -> str:
        """At temperature 0, an identical diagnosis fed back verbatim
        produces an identical prompt next attempt, which produces identical
        code, which produces the identical diagnosis again -- a retry loop
        that repeats forever without this. Detecting a repeat and saying so
        explicitly is what actually breaks it."""
        previous = self._last_diagnostic.get(cycle_number)
        self._last_diagnostic[cycle_number] = summary
        if previous == summary:
            return (
                summary
                + "\n\nNOTE: this exact outcome also occurred on the previous attempt -- "
                  "repeating the same control strategy will not work. Try a materially "
                  "different approach (e.g. if your controller pauses all motion once it "
                  "detects resistance, make sure it explicitly resumes exploratory motion "
                  "afterward instead of remaining still)."
            )
        return summary

    def _green_prompt(self, spec: PodSpec) -> str:
        gherkin_section = f"\n\nGherkin spec:\n{spec.gherkin_context}" if spec.gherkin_context else ""
        error_section = f"\n\nPrevious attempt failed: {spec.error_output}" if spec.error_output else ""
        return (
            f"Feature: {spec.feature_requirement}\n\n"
            f"{self._scenario.controller_contract()}"
            f"{self._bullets_section(spec.feature_requirement)}{gherkin_section}{error_section}"
        )

    def _refactor_prompt(self, current_code: str, feature_requirement: str = "") -> str:
        return (
            f"Refactor this controller for clarity and smoother, more direct "
            f"motion, without changing its control strategy or breaking the "
            f"contract below.\n\n{self._scenario.controller_contract()}"
            f"{self._bullets_section(feature_requirement)}\n\n"
            f"Current controller:\n```python\n{current_code}\n```"
        )

    def _bullets_section(self, feature_requirement: str = "") -> str:
        bullets = self._get_bullets(feature_requirement)
        if not bullets:
            return ""
        return "\n\nLearned guidance from previous cycles:\n" + "\n".join(f"- {b}" for b in bullets)

    def _get_bullets(self, feature_requirement: str = "") -> list[str]:
        """Mirrors GoLanguagePod._get_go_bullets(): without this, whatever
        Curator writes from a previous cycle's Reflector analysis has no way
        back into synthesis. Curator's standard curate() call only ever
        chooses among these four sections (see Curator's "Available
        Sections" prompt) -- there's no simulation-specific section name to
        target, so all of them are checked."""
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
                # retrieval call falls through to the multi-section
                # aggregation below. Unlike Go/TypeScript there's no
                # universal-defaults fallback here (none existed before
                # this change either), so empty stays empty.
                self.last_retrieved_bullet_ids = [bullet_id for bullet_id, _ in pairs]
                return [content for _, content in pairs]
        if self._playbook_manager is None:
            self.last_retrieved_bullet_ids = []
            return []
        bullet_ids: list[str] = []
        contents: list[str] = []
        for section in _BULLET_SECTIONS:
            try:
                pairs = self._playbook_manager.get_bullets_with_ids(section)
            except Exception:
                continue
            for bullet_id, content in pairs:
                bullet_ids.append(bullet_id)
                contents.append(content)
        self.last_retrieved_bullet_ids = bullet_ids
        return contents

    def _record_usage(self, cycle_number: int) -> None:
        self._usage.record(cycle_number)


def _environment_error_message(exc: SimulationEnvironmentError) -> str:
    """A bandit-HIGH finding must reach TDDCycleRunner with its "Security
    gate:" prefix intact -- the runner retries it with the error as feedback
    and types it SECURITY_GATE (features/security_gate_retry.feature).
    Prefixing it with "SimulationEnvironment: " like every other environment
    failure would break that exact-prefix match."""
    message = str(exc)
    if message.startswith(SECURITY_GATE_PREFIX):
        return message
    return f"SimulationEnvironment: {message}"


_MAX_ERROR_LEN = 300


def _sanitize_error(exc: Exception) -> str:
    """Cap what an llm_client exception contributes to PhaseResult.error.

    ClaudeCliClient wraps a timed-out/failed subprocess call in a
    RuntimeError whose message embeds the *entire* command it ran --
    including, on a GREEN retry, the previous attempt's whole prompt. Passed
    through verbatim, that becomes the next attempt's error_output, which
    embeds the whole thing again, and again: an exponentially growing prompt
    that makes further timeouts more likely, not less. The actionable part
    of such a message is its tail ("...timed out after Ns" / "...(exit N):
    detail"), so keep only that instead of the full repr.
    """
    message = str(exc)
    if len(message) <= _MAX_ERROR_LEN:
        return message
    return f"...{message[-_MAX_ERROR_LEN:]}"


_PY_CODE_START = re.compile(r"^(import\s|from\s|def\s|class\s)", re.MULTILINE)


def _extract_code(content: str) -> str:
    # Closing fence = a line of its own; code may hold ``` in a string (#101).
    match = re.search(r"```(?:python)?\n(.*?)^[ \t]*```[ \t]*$", content, re.DOTALL | re.MULTILINE)
    if match:
        return match.group(1).strip()
    code_match = _PY_CODE_START.search(content)
    if code_match:
        return content[code_match.start():].strip()
    return content.strip()


def _invariants_to_json(invariants: list[MetricBound]) -> str:
    return json.dumps([dataclasses.asdict(b) for b in invariants])
