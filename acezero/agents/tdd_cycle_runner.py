# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""
TDDCycleRunner — orchestrates RED → GREEN → REFACTOR for one feature.

Handles GREEN retries with error feedback and aborts on security/policy failures.

Optional learning loop: if reflector + curator + playbook_id are provided, a
Reflector/Curator pass runs after each successful cycle to extract reusable
patterns and write them back to the playbook. It also runs on a *stagnant*
GREEN failure -- every retry attempt spent without ever passing or hitting a
hard abort (see _is_stagnant) -- so a genuinely exhausted attempt still
teaches the playbook something, not just a winning one. A single off-target
first try that a normal retry could still fix is not stagnation and does not
trigger learning.

Optional audit trail: if audit_client is provided, TEST_GENERATED,
IMPLEMENTATION_GENERATED, PATTERN_LEARNED, and CYCLE_COMPLETED events are
emitted onto the hash-chained audit log (see acezero/audit/), same events
AutonomousTDDAgent used to emit natively.
"""
import dataclasses
import difflib
import hashlib
import json
import logging
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from acezero.agents.language_pod import PhaseResult, PodSpec, TokenUsage
from acezero.audit.schemas import AuditEventType as _AuditEventType
from acezero.core.curator.applied import applied_deltas
from acezero.ui.broadcaster import (
    add_listener,
    broadcast_event,
    remove_listener,
    set_current_phase,
)
from acezero.ui.events import ExecutionStreamEvent, PlaybookDeltaEvent
from acezero.utils.build_cost import cycle_cost
from acezero.utils.cycle_routing import attribution
from acezero.utils.phase_routing import refactor_continues, refactor_outcome, rung_for
from acezero.utils.pytest_digest import failure_digest

logger = logging.getLogger(__name__)

# Fallback actor_id when no model_id is supplied (e.g. older callers/tests).
# A model router groups metrics BY actor_id, so every real caller
# should pass a model_id that actually identifies the LLM in use --
# otherwise every agent/model routed through this runner collapses into one
# indistinguishable bucket and the router has nothing to route between.
_ACTOR_ID = "tdd-agent-cycle-runner"

# PythonLanguagePod's verdict on a RED test broken in its own setup.
_RED_INVALID_PREFIX = "RED_INVALID:"

# GREEN's stand-in result when RED's test already passes: the scenario's
# behaviour exists, so there is nothing for GREEN or REFACTOR to change.
_ALREADY_SATISFIED = "Skipped GREEN/REFACTOR: the RED test passed against the existing code"


@dataclass
class CycleResult:
    """Outcome of a complete TDD cycle."""

    success: bool
    feature_requirement: str
    red_result: PhaseResult
    green_result: PhaseResult
    refactor_result: PhaseResult | None
    green_attempts: int
    token_usage: list[TokenUsage]
    error: str | None = None
    learned_bullets: list = field(default_factory=list)  # list[DeltaBullet]
    already_satisfied: bool = False
    # The model of each GREEN attempt, in order; filled only when the cycle
    # ran an attempt plan (per-cycle model routing).
    attempt_models: list[str] = field(default_factory=list)
    # One entry per GREEN attempt, escalation included: None for the attempt
    # that passed, else {"type", "message"} (see attempt_error).
    attempt_errors: list[dict | None] = field(default_factory=list)


# An error's type is its leading code, e.g. "TRACE_INVALID: ..." or
# "ForbiddenImport (helper.py): ...".
_ERROR_CODE = re.compile(r"^([A-Z][A-Za-z0-9_]*)(?::| \()")
_ATTEMPT_MESSAGE_LIMIT = 500
# cycle_events.feature R18: the sandbox's streamed output lines logged per
# sandbox run, and pytest's summary line, after which bandit's JSON report
# follows and is not logged.
_STREAM_LINE_CHARS = 500
_STREAM_LINES_PER_RUN = 400
_PYTEST_SUMMARY = re.compile(r"^=+ .+ in [0-9.]+s.* =+$")


def attempt_error(result: PhaseResult) -> dict | None:
    """A GREEN attempt's outcome for CYCLE_COMPLETED's attempt_errors: None
    when it passed, else {"type", "message"}. type is the error's leading
    code; ABORT for an uncoded abort (security gate, container failure);
    TEST_FAILED when the tests ran and failed (the pulse then carries pytest's
    stderr, if any, as its error); OTHER otherwise. message is at most
    _ATTEMPT_MESSAGE_LIMIT characters: the start of an error, or for
    TEST_FAILED pytest's failure_digest (each failing test's location and
    E lines, then the count; features/pytest_failure_digest.feature)."""
    if result.passed:
        return None
    error = result.error or ""
    if error.startswith("Security gate:"):
        return {"type": "SECURITY_GATE", "message": error[:_ATTEMPT_MESSAGE_LIMIT]}
    match = _ERROR_CODE.match(error)
    # "Error: no such container" is podman's message, not one of our codes.
    if match and match.group(1) != "Error":
        return {"type": match.group(1), "message": error[:_ATTEMPT_MESSAGE_LIMIT]}
    if _is_abort(result):
        return {"type": "ABORT", "message": error[:_ATTEMPT_MESSAGE_LIMIT]}
    if result.output:
        return {"type": "TEST_FAILED", "message": failure_digest(result.output, _ATTEMPT_MESSAGE_LIMIT)}
    return {"type": "OTHER", "message": error[:_ATTEMPT_MESSAGE_LIMIT]}


def _refactor_failure(result: PhaseResult) -> str:
    """Why REFACTOR failed, for the log and the Reflector. A refactor that
    broke the tests comes back with the pytest output and error=None; the
    bare "REFACTOR phase failed" left nothing to diagnose."""
    if result.error:
        return result.error
    output = (result.output or "").strip()
    if not output:
        return "REFACTOR phase failed"
    return (
        "REFACTOR broke the tests; GREEN code kept. Test output (last 3000 chars):\n"
        + output[-3000:]
    )


def _broadcast_phase_started(phase: str, cycle_number: int) -> None:
    broadcast_event(ExecutionStreamEvent(phase=phase, status="started", cycle_number=cycle_number))


def _broadcast_phase_completed(phase: str, cycle_number: int, result: PhaseResult) -> None:
    broadcast_event(ExecutionStreamEvent(
        phase=phase, status="completed", cycle_number=cycle_number,
        stdout_chunk=result.output or result.error or "",
        exit_code=0 if result.passed else 1,
    ))


def _record_red_rejection(runner, spec, attempt, phase, result) -> None:
    """Record a rejected RED attempt through the runner's optional event log."""
    if phase == "RED":
        runner._emit_red_rejected(spec, attempt, result)


def _attach_phase_stream(runner, phase, cycle_number, spec):
    """Attach the logged phase's sink and stream listener, returning cleanup."""
    if runner._event_log is None or spec is None:
        return lambda: None

    lock = threading.Lock()
    state = {"lines": 0, "summary": False}
    scenario = spec.scenario_name or spec.feature_requirement
    sink_setter = getattr(runner._pod, "set_event_sink", None)
    sink_attached = callable(sink_setter)

    def emit(kind, data):
        runner._emit_event_log(
            kind, scenario=scenario, cycle=cycle_number, phase=phase, data=data,
        )

    def sink(kind, data):
        with lock:
            if kind == "pulse" and isinstance(data, dict) and data.get("stage") == "start":
                state["lines"] = 0
                state["summary"] = False
            emit(kind, data)

    def listener(event):
        if not isinstance(event, ExecutionStreamEvent):
            return
        if event.status != "chunk" or event.phase != phase:
            return
        with lock:
            if state["summary"] or state["lines"] >= _STREAM_LINES_PER_RUN:
                return
            line = event.stdout_chunk[:_STREAM_LINE_CHARS]
            emit("pulse", {"stage": "line", "line": line})
            state["lines"] += 1
            if _PYTEST_SUMMARY.match(event.stdout_chunk):
                state["summary"] = True

    if sink_attached:
        sink_setter(sink)
    add_listener(listener)

    def cleanup():
        try:
            if sink_attached:
                sink_setter(None)
        finally:
            remove_listener(listener)

    return cleanup


class TDDCycleRunner:
    """
    Runs one complete TDD cycle: RED → GREEN (with retry) → REFACTOR.

    GREEN is retried up to max_green_attempts times, passing the previous
    failure output back to the pod so the LLM can learn from the error.
    Security-gate failures are retried like other GREEN failures. ForbiddenImport,
    SecurityBreach, and container failures abort the cycle immediately.

    Optional:
      experiment_logger  — persists each cycle via ExperimentLogger.log_tdd_cycle()
      reflector          — Reflector instance; runs after successful cycles
      curator            — Curator instance; synthesises bullets from reflector output
      playbook_id        — target playbook for curator writes (required when using
                           reflector/curator; defaults to "podman_harness")
      audit_client       — emits TEST_GENERATED/IMPLEMENTATION_GENERATED/
                           PATTERN_LEARNED/CYCLE_COMPLETED events (e.g. LocalAuditClient)
      max_red_attempts   — retries RED generation/parsing failures that never
                           reached the container (e.g. the LLM's own code
                           doesn't parse) -- distinct from a normal RED PASS
                           result (test correctly fails with no impl yet),
                           which is never retried. Security/policy aborts are
                           never retried either.
      escalation_llm_client, escalation_model_id — repair-ceiling escalation
                           (extended from the batch path/ModuleTDDBuilder
                           to here): one extra GREEN attempt against this
                           stronger model after max_green_attempts is
                           exhausted. None (the default) disables it entirely.
      attempt_plan, plan_clients — per-cycle model routing
                           (features/per_cycle_model_routing.feature): the
                           model ref of each GREEN attempt and a client per
                           ref. RED runs on attempt_plan[0], GREEN attempt k
                           on attempt_plan[k], REFACTOR on the model that
                           passed GREEN; the plan replaces max_green_attempts
                           and escalation. CYCLE_COMPLETED then carries
                           attribution(...) with the credited model as its
                           actor_id, and PATTERN_LEARNED the GREEN "model".
                           Requires a pod with use_llm_client.
    """

    def __init__(
        self,
        pod,
        max_green_attempts: int = 3,
        experiment_logger=None,
        playbook_id: str = "podman_harness",
        reflector=None,
        curator=None,
        audit_client=None,
        max_red_attempts: int = 2,
        team_id: str | None = None,
        model_id: str | None = None,
        task_type: str | None = None,
        escalation_llm_client=None,
        escalation_model_id: str | None = None,
        learn_gate=None,
        tag_retrieved_bullets: bool = False,
        attempt_plan: list[str] | None = None,
        plan_clients: dict | None = None,
        red_ladder: list[str] | None = None,
        refactor_ladder: list[str] | None = None,
        phase_clients: dict | None = None,
        base_model: str | None = None,
        event_log=None,
    ) -> None:
        self._pod = pod
        # features/phase_routing.feature: RED's and REFACTOR's own ladders
        # (model ids, cheapest first), the client of every id, and the
        # build's base model to return to. Empty ladders keep today's
        # behaviour: RED and REFACTOR run on whatever model is current.
        self._red_ladder = list(red_ladder or [])
        self._refactor_ladder = list(refactor_ladder or [])
        self._phase_clients = dict(phase_clients or {})
        self._base_model = base_model
        self._red_models: list[str] = []
        self._refactor_models: list[str] = []
        self._refactor_outcome: str | None = None
        self._event_log = event_log
        self._event_log_warning_emitted = False
        # Attempt numbers for event-log records, per (cycle, phase).
        self._phase_attempts: dict[tuple[int, str], int] = {}
        self._attempt_plan = list(attempt_plan or [])
        self._plan_clients = dict(plan_clients or {})
        missing = [ref for ref in self._attempt_plan if ref not in self._plan_clients]
        if missing:
            raise ValueError(f"attempt_plan models without a client: {sorted(set(missing))}")
        # record helpful/harmful feedback for the bullets GREEN used.
        # Only the caller knows whether retrieval was selective (CGR3) -- with
        # the default whole-section dump, every bullet would get the same tag
        # every cycle, which says nothing about any one bullet and would mark
        # the whole section proven (un-evictable) after one success.
        self._tag_retrieved_bullets = tag_retrieved_bullets
        # Optional learning gate (from a curator mode plugin): when set,
        # Curator output is routed through it instead of apply_updates
        # directly.
        self._learn_gate = learn_gate
        self._max_green_attempts = max_green_attempts
        self._experiment_logger = experiment_logger
        self._playbook_id = playbook_id
        self._reflector = reflector
        self._curator = curator
        self._audit_client = audit_client
        self._audit_scenario = None
        self._audit_cycle = None
        self._max_red_attempts = max_red_attempts
        # Repair-ceiling escalation: None (the default) disables it
        # entirely, identical to today's behavior.
        self._escalation_llm_client = escalation_llm_client
        self._escalation_model_id = escalation_model_id
        # Stamped into every bullet Curator writes (see DeltaBullet.team_id /
        # Curator._parse_synthesis) so ContextScorer.score_team()'s RANK
        # dimension has real data to score against instead of always hitting
        # the "no team context" neutral path.
        self._team_id = team_id
        # Real model/agent identity (e.g. "openrouter/deepseek/deepseek-v4"
        # or "claude-cli"), used as the audit actor_id so
        # a model router reading the audit history can distinguish
        # agents instead of collapsing everything into the fallback
        # _ACTOR_ID bucket.
        self._model_id = model_id or _ACTOR_ID
        # The model making calls right now: model_id, or the plan's current
        # rung. Audit events are attributed to it.
        self._current_model = self._attempt_plan[0] if self._attempt_plan else self._model_id
        # e.g. the target language ("python"/"typescript"/"go") -- the only
        # task-classification signal currently available at this layer.
        self._task_type = task_type

    def _should_read_red_test(self, phase, spec) -> bool:
        """Return whether this logged RED phase needs a pre-phase test snapshot."""
        return phase == "RED" and self._event_log is not None and spec is not None

    def _phase_usage_start(self, spec):
        """Capture usage records before a logged phase attempt."""
        if self._event_log is None or spec is None:
            return []
        try:
            return list(self._pod.token_usage())
        except AttributeError:
            return []

    def _phase_usage_calls(self, usage_start):
        """Return event call records for usage entries added since phase start."""
        try:
            added = self._pod.token_usage()[len(usage_start):]
        except AttributeError:
            return []
        calls = []
        for usage in added:
            # Prefer the model that actually handled the call; fall back to
            # the requested model when the provider did not report one.
            model = usage.actual_model or usage.requested_model
            calls.append({
                "model": model,
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
                "cost_usd": usage.cost_usd,
            })
        return calls

    def _run_phase(
        self, phase: str, call, cycle_number: int, *, spec: PodSpec | None = None
    ) -> PhaseResult:
        """Wraps one `self._pod.run_red/run_green/run_refactor(...)` call
        with before/after `ExecutionStreamEvent` broadcasts for the live
        dashboard (`ace dashboard`). `TDDCycleRunner.run()` is the only real
        caller of any pod's phase methods (confirmed via repo-wide grep) --
        one wrapper here covers every pod (Python/Go/TypeScript/Simulation)
        and every retry/escalation attempt uniformly, with no per-pod code.
        `call` is a zero-arg callable so each call site keeps its own exact
        arguments (retry_spec, escalate=True, ...) unchanged. `cycle_number`
        is `spec.cycle_number` (same value for every phase within one
        `run()` call) -- found live, watching a real build in the
        dashboard: there was no way to tell which TDD cycle a scrolling
        execution-stream line belonged to.

        set_current_phase() tags this thread for the duration of `call()` so
        the streaming helper in acezero/agents/podman_runner.py (several
        call-stack levels below, inside send_pulse()) can broadcast
        incremental "chunk" events under the right phase without phase
        needing to be threaded through PodmanOrchestrator.pulse()/
        ContainerRunner.send_pulse()'s signatures. Reset in `finally` so a
        later send_pulse() call on this thread outside any _run_phase()
        (if one ever existed) doesn't inherit a stale phase tag.

        With an event log and a spec (features/cycle_events.feature),
        each call is also written to the build event log: phase_start and
        phase_end with the attempt number and the model calls it made, then
        GREEN's retrieved bullet ids, RED's new test code, a diff of each
        file GREEN or REFACTOR changed (and of code an attempt produced but
        did not write, marked not kept), and a RED rejected before it
        reached the sandbox. File paths are relative to the log's
        project_root."""
        attempt = self._phase_attempts.get((cycle_number, phase), 0) + 1
        self._phase_attempts[(cycle_number, phase)] = attempt
        set_current_phase(phase)
        try:
            self._emit_phase_start(phase, cycle_number, spec, attempt)
            cleanup_stream = _attach_phase_stream(self, phase, cycle_number, spec)
            try:
                _broadcast_phase_started(phase, cycle_number)
                usage_start = self._phase_usage_start(spec)
                before_red = self._phase_red_snapshot(phase, spec)
                before_code = self._snapshot_code_targets(spec, phase)
                started = time.monotonic()
                result = call()
                calls = self._phase_usage_calls(usage_start)
                seconds = round(time.monotonic() - started, 3)
                _broadcast_phase_completed(phase, cycle_number, result)
                self._emit_phase_end(phase, cycle_number, spec, attempt, result, seconds, calls)
                self._emit_retrieved_bullets(spec, phase, attempt, result)
                _record_red_rejection(self, spec, attempt, phase, result)
                self._emit_code_diff(spec, phase, before_code)
                self._emit_red_test_code_if_changed(spec, phase, before_red)
                return result
            finally:
                cleanup_stream()
        finally:
            set_current_phase(None)

    def _phase_red_snapshot(self, phase, spec):
        """Read RED's prior test text when the logged phase needs it."""
        if self._should_read_red_test(phase, spec):
            return _read_if_exists(spec.test_file)
        return None

    def _emit_event_log(self, kind, *, scenario=None, cycle=None, phase=None, data=None) -> None:
        """Emit an event-log record without allowing logging failures to stop the cycle."""
        if self._event_log is None:
            return
        try:
            self._event_log.emit(
                kind, scenario=scenario, cycle=cycle, phase=phase, data=data,
            )
        except Exception as exc:
            if self._event_log_warning_emitted:
                return
            self._event_log_warning_emitted = True
            logger.warning(f"TDDCycleRunner: event log emit failed: {exc}")

    def _emit_red_rejected(self, spec, attempt, result) -> None:
        """Emit a rejection event for a RED attempt that never reached the sandbox."""
        if self._event_log is None or spec is None:
            return
        if result.output != "" or not result.error:
            return

        self._emit_event_log(
            "red_rejected",
            scenario=spec.scenario_name or spec.feature_requirement,
            cycle=spec.cycle_number,
            phase="RED",
            data={"attempt": attempt, "reason": result.error},
        )

    def _emit_phase_start(self, phase, cycle_number, spec, attempt) -> None:
        """Emit a phase-start event when both optional logging inputs are present."""
        if self._event_log is not None and spec is not None:
            self._emit_event_log(
                "phase_start",
                scenario=spec.scenario_name or spec.feature_requirement,
                cycle=spec.cycle_number,
                phase=phase,
                data={"attempt": attempt},
            )

    def _emit_phase_end(self, phase, cycle_number, spec, attempt, result, seconds, calls) -> None:
        """Emit a phase-end event with the result and current file digests."""
        if self._event_log is None or spec is None:
            return

        event_data = {
            "attempt": attempt,
            "passed": result.passed is True,
            "error": result.error,
            "seconds": seconds,
            "output": (result.output or "")[-4000:],
            "files": _phase_file_digests(spec, self._event_log),
            "calls": calls,
        }
        last_gates = getattr(self._pod, "last_gates", None)
        if isinstance(last_gates, list):
            event_data["gates"] = list(last_gates)
        self._emit_event_log(
            "phase_end",
            scenario=spec.scenario_name or spec.feature_requirement,
            cycle=spec.cycle_number,
            phase=phase,
            data=event_data,
        )

    def _emit_retrieved_bullets(self, spec, phase, attempt, result) -> None:
        """Emit retrieved GREEN bullet IDs immediately after the phase end."""
        if self._event_log is None or spec is None or phase != "GREEN":
            return

        bullet_ids = result.retrieved_bullet_ids
        if bullet_ids is None:
            return

        self._emit_event_log(
            "bullets_retrieved",
            scenario=spec.scenario_name or spec.feature_requirement,
            cycle=spec.cycle_number,
            phase=phase,
            data={"attempt": attempt, "ids": list(bullet_ids)},
        )

    def _emit_red_test_code_if_changed(self, spec, phase, before_red) -> None:
        """Emit changed RED test code when a before-phase snapshot exists."""
        if phase == "RED" and before_red is not None:
            self._emit_test_code_if_changed(spec, before_red)

    def _emit_test_code_if_changed(self, spec, before_red) -> None:
        """Emit the RED test source when the phase changed its text."""
        code = _read_if_exists(spec.test_file)
        if code == before_red:
            return

        self._emit_event_log(
            "test_code",
            scenario=spec.scenario_name or spec.feature_requirement,
            cycle=spec.cycle_number,
            phase="RED",
            data={"path": _event_path(spec.test_file, self._event_log), "code": code},
        )

    def _snapshot_code_targets(self, spec, phase) -> dict[Path, str] | None:
        """Read target text before a logged GREEN or REFACTOR phase."""
        if self._event_log is None or spec is None or phase not in ("GREEN", "REFACTOR"):
            return None
        return {path: _read_if_exists(path) for path in _green_targets(spec)}

    def _emit_code_diff(self, spec, phase, before) -> None:
        """Emit diffs for on-disk changes and generated code not kept on disk."""
        if self._event_log is None or spec is None or before is None:
            return

        def emit_diff(path, before_text, after_text, *, kept):
            event_path = _event_path(path, self._event_log)
            diff = "".join(difflib.unified_diff(
                before_text.splitlines(keepends=True),
                after_text.splitlines(keepends=True),
                fromfile=f"a/{event_path}",
                tofile=f"b/{event_path}",
            ))
            self._emit_event_log(
                "code_diff",
                scenario=spec.scenario_name or spec.feature_requirement,
                cycle=spec.cycle_number,
                phase=phase,
                data={"path": event_path, "diff": diff, "kept": kept},
            )

        for path in _green_targets(spec):
            before_text = before[path]
            after_text = _read_if_exists(path)
            if after_text != before_text:
                emit_diff(path, before_text, after_text, kept=True)

        last_phase_files = getattr(self._pod, "last_phase_files", None)
        if isinstance(last_phase_files, dict):
            for file_path, code in last_phase_files.items():
                path = Path(file_path)
                if path not in before or code == _read_if_exists(path):
                    continue
                emit_diff(path, before[path], code, kept=False)

    def _switch_model(self, model_ref: str) -> None:
        """Route the pod's following calls to model_ref, a phase ladder's
        rung or the base model (features/phase_routing.feature)."""
        client = self._phase_clients.get(model_ref) or self._plan_clients.get(model_ref)
        if client is None:
            raise KeyError(f"no client for model {model_ref!r}")
        self._pod.use_llm_client(client)
        self._current_model = model_ref

    def _red_rung(self, attempt: int) -> None:
        """Before RED attempt `attempt` (from 0): its rung of RED's ladder."""
        if self._red_ladder:
            model = rung_for(self._red_ladder, attempt)
            self._switch_model(model)
            self._red_models.append(model)

    def _back_from_phase(self) -> None:
        """After RED or REFACTOR ran on their own ladder: back to the model
        GREEN starts on (the plan's first rung), else the base model."""
        target = self._attempt_plan[0] if self._attempt_plan else self._base_model
        if target is not None:
            self._switch_model(target)

    def _run_refactor_ladder(self, spec: PodSpec) -> PhaseResult:
        """REFACTOR over its own ladder: each rung in turn until a refactor is
        kept or proposes no change; a skipped or failed one tries the next
        rung. The pod commits a refactor only when it passes, so a failed
        rung leaves GREEN's code for the next (features/phase_routing.feature)."""
        result = None
        for model in self._refactor_ladder:
            self._switch_model(model)
            self._refactor_models.append(model)
            result = self._run_phase(
                "REFACTOR", lambda: self._pod.run_refactor(spec), spec.cycle_number, spec=spec
            )
            self._refactor_outcome = refactor_outcome(bool(result.passed), result.output or "")
            if _is_abort(result) or not refactor_continues(self._refactor_outcome):
                break
        self._back_from_phase()
        return result

    def _use_model(self, model_ref: str) -> None:
        """Route the pod's following calls to model_ref (attempt plan only)."""
        self._pod.use_llm_client(self._plan_clients[model_ref])
        self._current_model = model_ref

    def run(self, spec: PodSpec) -> CycleResult:
        # cycle_events.feature R15: the audit records this cycle writes are
        # logged under its scenario and cycle (one runner per cycle).
        self._audit_scenario = spec.scenario_name or spec.feature_requirement
        self._audit_cycle = spec.cycle_number
        cycle_start = time.monotonic()
        token_start = len(self._pod.token_usage())
        if self._attempt_plan:
            self._use_model(self._attempt_plan[0])

        # --- RED ---
        # All three pods return PhaseResult(output="", error=str(exc)) for
        # failures during generation/parsing/import-checking (before
        # orchestrator.pulse() is ever called) -- commit_to_disk() never ran,
        # so there's no test file yet. Unlike a security/policy abort or a
        # normal RED result (test correctly fails in the container with no
        # impl yet, which always has real pytest/vitest/go output), this is
        # often just LLM output-formatting noise (e.g. an unclosed markdown
        # fence, a stray non-ASCII character breaking the parser) worth one
        # retry before giving up -- GREEN already gets this treatment.
        # Snapshot before RED so a failed cycle can put the test file back
        #: GREEN may only change the implementation, so a RED test it
        # can't pass would otherwise fail every later cycle's GREEN too.
        pre_red_test = spec.test_file.read_text() if spec.test_file.exists() else None
        self._red_rung(0)
        red_result = self._run_phase(
            "RED", lambda: self._pod.run_red(spec), spec.cycle_number, spec=spec
        )
        for red_attempt in range(1, self._max_red_attempts):
            red_never_pulsed = red_result.output == "" and bool(red_result.error)
            red_security_gate_failure = _is_red_security_gate_failure(red_result)
            if _is_abort(red_result) or red_security_gate_failure or not red_never_pulsed:
                break
            # The retry sees why the last attempt was rejected (e.g. a pod's
            # RED_INVALID verdict). GREEN keeps the original `spec`, so it
            # never inherits RED's rejection reason.
            red_retry_spec = dataclasses.replace(spec, error_output=red_result.error)
            self._red_rung(red_attempt)
            red_result = self._run_phase(
                "RED", lambda rs=red_retry_spec: self._pod.run_red(rs), spec.cycle_number, spec=spec
            )

        if self._red_ladder:
            self._back_from_phase()
        red_never_pulsed = red_result.output == "" and bool(red_result.error)
        red_security_gate_failure = _is_red_security_gate_failure(red_result)
        if _is_abort(red_result) or red_security_gate_failure or red_never_pulsed:
            reason = red_result.error if _is_abort(red_result) or red_security_gate_failure else (
                red_result.error or "RED did not write a test file"
            )
            cycle_result = CycleResult(
                success=False,
                feature_requirement=spec.feature_requirement,
                red_result=red_result,
                green_result=PhaseResult(passed=False, output="", error="skipped"),
                refactor_result=None,
                green_attempts=0,
                token_usage=self._pod.token_usage()[token_start:],
                error=f"RED aborted: {reason}",
            )
            # A RED rejected on every attempt is a test-writing failure worth
            # learning from; security/policy and formatting aborts are not.
            if (red_result.error or "").startswith(_RED_INVALID_PREFIX):
                learned = self._learn(spec, cycle_result)
                cycle_result = dataclasses.replace(cycle_result, learned_bullets=learned)
            self._log(spec, cycle_result)
            self._emit_cycle_completed(spec, cycle_result, time.monotonic() - cycle_start)
            return cycle_result

        # The model that wrote the test: RED's last rung when RED has its own
        # ladder (features/phase_routing.feature), else the current model.
        self._emit(_AuditEventType.TEST_GENERATED, {
            "test_name": spec.test_file.stem, "cycle": spec.cycle_number,
        }, actor_id=self._red_models[-1] if self._red_models else None)

        # A RED test that passes straight away means the code already does
        # what the scenario asks. Running GREEN anyway asks the model to fix
        # working code (seen rewriting a whole module). `is True`, not
        # truthiness: test doubles may return truthy non-bools.
        if red_result.passed is True:
            logger.warning(
                "TDDCycleRunner: cycle %s already satisfied -- RED test passed without any "
                "implementation change; check the test asserts the scenario",
                spec.cycle_number,
            )
            # The test RED committed is kept: it now documents the scenario.
            cycle_result = CycleResult(
                success=True,
                feature_requirement=spec.feature_requirement,
                red_result=red_result,
                green_result=PhaseResult(passed=True, output=_ALREADY_SATISFIED),
                refactor_result=None,
                green_attempts=0,
                token_usage=self._pod.token_usage()[token_start:],
                already_satisfied=True,
            )
            self._log(spec, cycle_result)
            self._emit_cycle_completed(spec, cycle_result, time.monotonic() - cycle_start)
            return cycle_result

        # --- GREEN with retries ---
        # Each target file's bytes before GREEN, so IMPLEMENTATION_GENERATED
        # can name the files GREEN changed (features/file_attribution.feature).
        targets = _green_targets(spec)
        before_green = {path: _snapshot(path) for path in targets}
        green_result = PhaseResult(passed=False, output="", error=None)
        green_attempts = 0
        error_feedback = ""
        attempt_models: list[str] = []
        attempt_errors: list[dict | None] = []
        for attempt in range(len(self._attempt_plan) or self._max_green_attempts):
            if self._attempt_plan:
                self._use_model(self._attempt_plan[attempt])
                attempt_models.append(self._current_model)
            green_attempts += 1
            retry_spec = dataclasses.replace(spec, error_output=error_feedback)
            green_result = self._run_phase(
                "GREEN", lambda rs=retry_spec: self._pod.run_green(rs), spec.cycle_number, spec=spec
            )
            attempt_errors.append(attempt_error(green_result))
            if green_result.passed or _is_abort(green_result):
                break
            # A security-gate failure's output is pytest's (the tests passed);
            # the finding is in the error (features/security_gate_retry.feature).
            if (green_result.error or "").startswith("Security gate:"):
                error_feedback = green_result.error
            else:
                error_feedback = green_result.output or green_result.error or ""

        # Repair-ceiling escalation, extended from the batch path to
        # here: exactly one extra attempt against a stronger model, only
        # once the normal retry budget above is exhausted, only if one was
        # configured, never for an abort (matches the loop's own break
        # condition). Its spec carries the last attempt's own feedback
        # (e.g. a PROTECTED_SIGNATURE_CHANGED diff): the loop's last
        # retry_spec holds the attempt before it, and the prompt says the
        # failure output is from the most recent attempt
        # (features/green_retry_attempts.feature [R5]).
        if (
            not green_result.passed
            and not _is_abort(green_result)
            and self._escalation_llm_client is not None
            and not self._attempt_plan
        ):
            retry_spec = dataclasses.replace(spec, error_output=error_feedback)
            logger.warning(
                "TDDCycleRunner: GREEN retry budget exhausted, escalating %s -> %s for cycle %s",
                self._model_id, self._escalation_model_id, spec.cycle_number,
            )
            green_attempts += 1
            green_result = self._run_phase(
                "GREEN", lambda rs=retry_spec: self._pod.run_green(rs, escalate=True), spec.cycle_number, spec=spec
            )
            attempt_errors.append(attempt_error(green_result))
            logger.warning(
                "TDDCycleRunner: escalated attempt %s",
                "succeeded" if green_result.passed else "also failed",
            )
            if self._audit_client is not None:
                try:
                    self._audit_client.emit_simple(
                        event_type=_AuditEventType.ESCALATION_TRIGGERED,
                        actor_id=self._escalation_model_id,
                        payload={
                            "cycle": spec.cycle_number,
                            "from_model": self._model_id,
                            "to_model": self._escalation_model_id,
                            "success": green_result.passed,
                        },
                        playbook_id=self._playbook_id,
                    )
                except Exception as exc:
                    logger.warning(f"TDDCycleRunner: escalation audit emit failed: {exc}")

        self._record_bullet_feedback(green_result)

        if not green_result.passed:
            cycle_result = CycleResult(
                success=False,
                feature_requirement=spec.feature_requirement,
                red_result=red_result,
                green_result=green_result,
                refactor_result=None,
                green_attempts=green_attempts,
                token_usage=self._pod.token_usage()[token_start:],
                error=green_result.error or "GREEN phase failed",
                attempt_models=attempt_models,
                attempt_errors=attempt_errors,
            )
            # _learn() already handles a FAILED outcome internally (see
            # EnvironmentFeedback.result below); it was only ever gated by
            # the success check this branch used to return before reaching.
            if _is_stagnant(green_attempts, self._max_green_attempts, green_result):
                learned = self._learn(spec, cycle_result)
                cycle_result = dataclasses.replace(cycle_result, learned_bullets=learned)
            # After _learn(), so the Reflector still sees the failed test.
            _restore_test_file(spec.test_file, pre_red_test)
            self._log(spec, cycle_result)
            self._emit_cycle_completed(spec, cycle_result, time.monotonic() - cycle_start)
            return cycle_result

        implementation_payload = {
            "file": str(spec.implementation_file), "cycle": spec.cycle_number,
            "files": [str(path) for path in targets if _snapshot(path) != before_green[path]],
            "test_id": _test_id(spec),
        }
        # Only with .ace/config.yaml cognitive_trace on: off keeps today's
        # payload exactly (features/cognitive_trace.feature).
        if green_result.cognitive_trace is not None:
            implementation_payload["cognitive_trace"] = green_result.cognitive_trace
        self._emit(_AuditEventType.IMPLEMENTATION_GENERATED, implementation_payload)

        # --- REFACTOR ---
        if self._refactor_ladder:
            refactor_result = self._run_refactor_ladder(spec)
        else:
            refactor_result = self._run_phase(
                "REFACTOR", lambda: self._pod.run_refactor(spec), spec.cycle_number, spec=spec
            )
        self._mutation_advice(spec)

        cycle_result = CycleResult(
            success=refactor_result.passed,
            feature_requirement=spec.feature_requirement,
            red_result=red_result,
            green_result=green_result,
            refactor_result=refactor_result,
            green_attempts=green_attempts,
            token_usage=self._pod.token_usage()[token_start:],
            error=None if refactor_result.passed else _refactor_failure(refactor_result),
            attempt_models=attempt_models,
            attempt_errors=attempt_errors,
        )

        # Also runs on a stagnant GREEN failure (see the early-return branch
        # above) — this branch is the ordinary post-success path.
        if cycle_result.green_result.passed:
            learned = self._learn(spec, cycle_result)
            cycle_result = dataclasses.replace(cycle_result, learned_bullets=learned)

        self._log(spec, cycle_result)
        self._emit_cycle_completed(spec, cycle_result, time.monotonic() - cycle_start)
        return cycle_result

    def _mutation_advice(self, spec: PodSpec) -> None:
        """features/mutation_advice.feature (glue): once the cycle's code is
        final, ask the pod which of the lines it wrote no test checks, and
        log the answer as a mutation_advice event. Advice only: a failure
        here is logged and the cycle goes on."""
        advise = getattr(self._pod, "mutation_advice", None)
        if not callable(advise):
            return
        try:
            advice = advise(spec)
        except Exception:
            logger.warning("TDDCycleRunner: mutation advice failed", exc_info=True)
            return
        if not advice:
            return
        logger.info(
            "TDDCycleRunner: cycle %s mutation advice: %d mutant(s), %d survived",
            spec.cycle_number, advice["mutants"], len(advice["survivors"]),
        )
        self._emit_event_log(
            "mutation_advice", scenario=spec.scenario_name or spec.feature_requirement,
            cycle=spec.cycle_number, data=advice,
        )

    # ------------------------------------------------------------------
    # Learning loop (Reflector → Curator → playbook write)
    # ------------------------------------------------------------------

    def _learn(self, spec: PodSpec, result: CycleResult) -> list:
        """Run Reflector + Curator and write delta bullets to the playbook."""
        if self._reflector is None or self._curator is None:
            return []

        # Drain before this cycle's proposals go through the gate: the
        # reasons queued by EARLIER cycles reach this Reflector once, and
        # this cycle's own rejections wait for the next (fresh) runner.
        previous_rejections = (
            self._learn_gate.drain_rejections() if self._learn_gate is not None else ()
        )

        from acezero.storage.schemas import EnvironmentFeedback, GeneratorOutput, TaskInput

        total_tokens = sum(u.input_tokens + u.output_tokens for u in result.token_usage)
        env_result = "SUCCESS" if result.success else "FAILED"

        task = TaskInput(
            id=f"tdd_{spec.cycle_number}_{uuid.uuid4().hex[:8]}",
            query=spec.feature_requirement,
            type="tdd_cycle",
        )
        gen_output = GeneratorOutput(
            trajectory=_read_if_exists(spec.test_file),
            solution=_read_if_exists(spec.implementation_file),
            bullets_used=[],
            bullet_feedback={},
            latency_ms=0,
            tokens_used=total_tokens,
        )
        feedback = result.error
        protected = getattr(self._pod, "protected_symbols", lambda: None)()
        if protected:
            # Causal invariant hierarchy: a real experiment found the
            # Reflector, given only a bare "missing required argument"
            # error, plausibly but wrongly diagnosing a schema-driven
            # module's contract-fixed dataclasses as needing defaults --
            # canonizing that into the playbook and fighting the
            # ProtectedShape lock. Naming the protected symbols and stating
            # the causal direction explicitly (a construction/validation
            # error is always a caller bug, never a reason to relax the
            # contract) heads that off at the source, since this text
            # reaches Reflector._build_analysis_prompt verbatim.
            feedback = (
                f"IMMUTABLE CONTRACT CONSTRAINT: {', '.join(protected)} are "
                "fixed by this module's formal contract -- their fields, "
                "signatures, and defaults cannot be changed. A missing-"
                "required-argument or validation error here is ALWAYS a bug "
                "in the calling test or implementation code (e.g. a test "
                "fixture omitting a required field), NEVER a reason to add "
                "defaults, loosen a type, or otherwise relax these "
                "definitions.\n\n" + (feedback or "")
            )
        if previous_rejections:
            rejection_feedback = (
                "Previously proposed rules were rejected; do not propose "
                "them again: " + "; ".join(previous_rejections)
            )
            feedback = f"{feedback}\n\n{rejection_feedback}" if feedback else rejection_feedback
        env_feedback = EnvironmentFeedback(
            result=env_result,
            actual=result.green_result.output or "",
            feedback=feedback,
        )

        try:
            reflector_output = self._reflector.reflect(task, gen_output, env_feedback)
            curator_output = self._curator.curate(
                reflector_output,
                self._playbook_id,
                task_context={
                    "requirement": spec.feature_requirement,
                    "cycle": spec.cycle_number,
                    "team_id": self._team_id,
                },
            )
            applied = self._apply_curated(curator_output)
            # getattr, not a direct attribute access: not every Reflector's
            # output is a real storage.schemas.ReflectorOutput (e.g.
            # hand-rolled test doubles) -- broadcasting for the live
            # dashboard must never be able to break the actual learn pass
            # (writing bullets to the playbook) just because a field is
            # missing.
            root_cause = getattr(reflector_output, "root_cause", "") or ""
            for bullet in applied:
                broadcast_event(PlaybookDeltaEvent(
                    bullet_content=bullet.content,
                    bullet_section=bullet.section,
                    root_cause=root_cause,
                    cycle_number=spec.cycle_number,
                ))
            self._persist_reflection(spec, result, reflector_output, curator_output)
            logger.info(
                f"TDDCycleRunner: wrote {len(applied)} "
                f"bullet(s) to playbook '{self._playbook_id}'"
            )
            if self._audit_client is not None:
                for bullet in applied:
                    payload = {"section": bullet.section, "content_hash": bullet.content_hash}
                    if self._attempt_plan:
                        # The GREEN model whose code the Reflector learned from.
                        payload["model"] = self._current_model
                    self._emit(_AuditEventType.PATTERN_LEARNED, payload)
            return applied
        except Exception as exc:
            logger.warning(f"TDDCycleRunner: learning step failed: {exc}")
            return []

    def _record_bullet_feedback(self, green_result: PhaseResult) -> None:
        """Tag the bullets behind this cycle's final GREEN attempt.

        helpful if GREEN passed; harmful only if GREEN actually ran the tests
        and they failed (output non-empty). A GREEN that never reached the
        tests -- prose reply, patch that didn't apply, quota -- is the model's
        failure, not the guidance's, so it records nothing. Once per cycle,
        not per retry, so a struggling cycle can't stack harmful marks.
        """
        if not self._tag_retrieved_bullets or self._curator is None:
            return
        bullet_ids = green_result.retrieved_bullet_ids or []
        if green_result.passed:
            tag = "helpful"
        elif green_result.output:
            tag = "harmful"
        else:
            return
        for bullet_id in bullet_ids:
            try:
                self._curator.playbook_manager.update_bullet_feedback(
                    self._playbook_id, bullet_id, tag,
                )
            except ValueError as exc:
                # e.g. a bullet from another playbook, or since evicted
                logger.debug(f"TDDCycleRunner: no feedback recorded for {bullet_id}: {exc}")

    def _apply_curated(self, curator_output) -> list:
        """Commit Curator output, through the learning gate when one is wired.
        Returns the delta bullets the playbook actually added, not every
        proposal: apply_delta skips redundant ones and ones a full section
        has no room for."""
        if self._learn_gate is None:
            applied_ids = self._curator.apply_updates(self._playbook_id, curator_output)
            return applied_deltas(
                self._curator.playbook_manager, self._playbook_id,
                curator_output.delta_bullets, applied_ids,
            )
        gate_result = self._learn_gate.apply(curator_output)
        for reason in gate_result.rejection_reasons:
            logger.warning(f"TDDCycleRunner: the learning gate rejected a proposed rule: {reason}")
        return list(gate_result.accepted)

    def _persist_reflection(
        self, spec: PodSpec, result: CycleResult, reflector_output, curator_output,
    ) -> Path | None:
        """Persist Reflector's diagnosis + Curator's delta bullets to a
        sibling JSON file keyed by attempt identity -- previously
        produced fresh every cycle, used once to write the playbook, and
        then discarded, with no way to look back at *why* an attempt
        succeeded/failed after the fact.

        Pod-agnostic: every LanguagePod's PodSpec carries
        implementation_file, so this needs no pod-specific archive to key
        off of. Written to implementation_file.parent/"attempts"/
        "{stem}_cycle{N}.reflection.json" -- for SimulationPod specifically,
        this stem is the PREFIX of its own finer-grained
        {stem}_cycle{N}_{phase}_attempt{M} archive names (see
        simulation_pod.py's _archive_attempt): one reflection covers a
        whole cycle's attempts, not one specific numbered attempt, since
        _learn() only ever runs once per TDDCycleRunner.run() call
        regardless of how many attempts that pod archived internally.

        Best-effort: a write failure here must never lose the playbook
        update _learn() already applied (see the outer try/except).
        """
        try:
            attempts_dir = spec.implementation_file.parent / "attempts"
            attempts_dir.mkdir(parents=True, exist_ok=True)
            stem = f"{spec.implementation_file.stem}_cycle{spec.cycle_number}"
            path = attempts_dir / f"{stem}.reflection.json"
            payload = {
                "cycle": spec.cycle_number,
                "success": result.success,
                "feature_requirement": spec.feature_requirement,
                "reflector": {
                    "error_identification": reflector_output.error_identification,
                    "root_cause": reflector_output.root_cause,
                    "correct_approach": reflector_output.correct_approach,
                    "key_insight": reflector_output.key_insight,
                    "code_invariant": reflector_output.code_invariant,
                },
                "curator": {
                    "reasoning": curator_output.reasoning,
                    "delta_bullets": [b.model_dump() for b in curator_output.delta_bullets],
                },
            }
            path.write_text(json.dumps(payload, indent=2))
            return path
        except Exception as exc:
            logger.warning(f"TDDCycleRunner: reflection persistence failed: {exc}")
            return None

    # ------------------------------------------------------------------
    # Audit trail
    # ------------------------------------------------------------------

    def _emit(self, event_type, payload: dict, *, actor_id: str | None = None) -> None:
        if self._audit_client is None:
            return
        try:
            self._audit_client.emit_simple(
                event_type=event_type,
                actor_id=actor_id or self._current_model,
                payload=payload,
                playbook_id=self._playbook_id,
            )
            audit_event_name = (
                event_type.value if hasattr(event_type, "value") else str(event_type)
            )
            self._emit_event_log(
                "record_written",
                scenario=self._audit_scenario,
                cycle=self._audit_cycle,
                data={"store": "audit", "event_type": audit_event_name},
            )
        except Exception as exc:
            logger.warning(f"TDDCycleRunner: audit emit failed: {exc}")

    def _emit_cycle_completed(
        self, spec: PodSpec, result: CycleResult, elapsed_seconds: float
    ) -> None:
        # cost_usd is only what the provider reported (None when no call
        # reported one), never estimated: there is no pricing table, and
        # a model router never routes on fabricated
        # numbers (features/build_cost.feature). quality_score and complexity
        # are still omitted.
        payload = {
            "cycle": spec.cycle_number,
            "success": result.success,
            "already_satisfied": result.already_satisfied,
            "bullets_learned": len(result.learned_bullets),
            "elapsed_seconds": elapsed_seconds,
            "task_type": self._task_type,
            # green_attempts==1 means GREEN passed (or was abandoned) on the
            # first try -- the "first-pass" signal PlaybookReliabilityAnalyzer
            # correlates against retrieved_bullet_ids for causal uplift.
            "green_attempts": result.green_attempts,
            "retrieved_bullet_ids": result.green_result.retrieved_bullet_ids or [],
            # False when GREEN got the whole section (no CGR3), so
            # retrieved_bullet_ids is not a selection; uplift skips the cycle.
            "attributed": self._tag_retrieved_bullets,
            # Which scenario's test this cycle ran, for the uplift engine's
            # per-test regressions. A Gherkin scenario name is stable
            # across reruns; a generated test function's name, or the
            # planner's increment description, is not.
            "test_id": _test_id(spec),
            # Why each GREEN attempt failed, aligned with green_attempts, so a
            # query can match a type exactly (e.g. TRACE_INVALID) without LIKE.
            "attempt_errors": result.attempt_errors,
            **_cycle_file_paths(spec, self._event_log),
        }
        # features/build_cost_wiring.feature: the cycle's tokens, LLM calls
        # and reported cost, for build totals and `ace report`.
        payload.update(cycle_cost(result.token_usage))
        # features/phase_routing.feature: only when RED or REFACTOR had their
        # own ladder, so a build without one keeps today's payload.
        if self._red_models:
            payload["red_models"] = list(self._red_models)
        if self._refactor_models:
            payload["refactor_models"] = list(self._refactor_models)
            payload["refactor_outcome"] = self._refactor_outcome
        actor_id = None
        if self._attempt_plan:
            # Credit the model of the last GREEN attempt; a cycle with no
            # GREEN attempt (RED abort, already satisfied) stays with the
            # start model, which ran RED.
            payload.update(attribution(result.attempt_models, bool(result.green_result.passed)))
            actor_id = payload["model"] or self._attempt_plan[0]
        self._emit(_AuditEventType.CYCLE_COMPLETED, payload, actor_id=actor_id)

    # ------------------------------------------------------------------
    # Logging
    # ------------------------------------------------------------------

    def _log(self, spec: PodSpec, result: CycleResult) -> None:
        if result.learned_bullets:
            scenario = spec.scenario_name or spec.feature_requirement
            for bullet in result.learned_bullets:
                self._emit_event_log(
                    "bullet_learned",
                    scenario=scenario,
                    cycle=spec.cycle_number,
                    phase="LEARN",
                    data={
                        "section": bullet.section,
                        "content": bullet.content,
                        "playbook_id": self._playbook_id,
                    },
                )
        if self._experiment_logger is None:
            return
        total_tokens = sum(u.input_tokens + u.output_tokens for u in result.token_usage)
        test_code = _read_if_exists(spec.test_file)
        impl_code = _read_if_exists(spec.implementation_file)
        # Most recent TokenUsage entry carries the freshest model attribution
        # (each pod's UsageMeter records it per LLM
        # call); None for pods/clients that predate this or made no call.
        actual_model = requested_model = provider = None
        for usage in reversed(result.token_usage):
            if usage.actual_model or usage.provider:
                actual_model = usage.actual_model
                requested_model = usage.requested_model
                provider = usage.provider
                break
        self._experiment_logger.log_tdd_cycle(
            cycle_number=spec.cycle_number,
            requirement=spec.feature_requirement,
            test_name=spec.test_file.stem,
            test_code=test_code,
            implementation_code=impl_code,
            red_passed=result.red_result.passed,
            green_passed=result.green_result.passed,
            red_output=result.red_result.output or "",
            green_output=result.green_result.output or "",
            learned_bullets=[
                {"content": b.content, "section": b.section}
                for b in result.learned_bullets
            ],
            playbook_id=self._playbook_id,
            tokens_used=total_tokens,
            actual_model=actual_model,
            requested_model=requested_model,
            provider=provider,
            retry_count=result.green_attempts,
            harness_metadata={
                "green_attempts": result.green_attempts,
                "refactor_passed": result.refactor_result.passed if result.refactor_result else None,
                "error": result.error,
                "bullets_learned": len(result.learned_bullets),
            },
        )


def _restore_test_file(path: Path, content: str | None) -> None:
    """Put the test file back as it was before RED (None: it didn't exist)."""
    try:
        if content is None:
            path.unlink(missing_ok=True)
        else:
            path.write_text(content)
    except OSError as exc:
        logger.warning(f"TDDCycleRunner: could not restore {path} after a failed cycle: {exc}")


def _test_id(spec: PodSpec) -> str:
    """The scenario a cycle ran, as CYCLE_COMPLETED and
    IMPLEMENTATION_GENERATED both record it."""
    return f"{spec.test_file.name}::{spec.scenario_name or spec.feature_requirement}"


def _cycle_file_paths(spec: PodSpec, event_log=None) -> dict[str, object]:
    """Build cycle file-path fields using the event log's project root, if set."""
    return {
        "implementation": _event_path(spec.implementation_file, event_log),
        "edit_files": [_event_path(path, event_log) for path in spec.extra_target_files],
        "test_file": _event_path(spec.test_file, event_log),
    }


def _green_targets(spec: PodSpec) -> list[Path]:
    """The files GREEN may change: the implementation file, then each extra
    target file as given; never the test file, and each path once."""
    targets: list[Path] = []
    for path in [spec.implementation_file, *spec.extra_target_files]:
        path = Path(path)
        if path != spec.test_file and path not in targets:
            targets.append(path)
    return targets


def _snapshot(path: Path) -> bytes | None:
    """path's bytes, or None when it does not exist or cannot be read."""
    try:
        return path.read_bytes()
    except OSError:
        return None


def _digest(content: bytes | None) -> str | None:
    """Return the SHA-256 hex digest of file bytes, or None when unavailable."""
    return hashlib.sha256(content).hexdigest() if content is not None else None


def _event_path(path: Path, event_log=None) -> str:
    """Return a project-relative event path when the file is under the logged root."""
    project_root = getattr(event_log, "project_root", None)
    if project_root is None:
        return str(path)

    try:
        relative_path = Path(path).resolve().relative_to(Path(project_root).resolve())
    except (OSError, RuntimeError, TypeError, ValueError):
        return str(path)
    return relative_path.as_posix()


def _phase_file_digests(spec: PodSpec, event_log=None) -> dict[str, str | None]:
    """Return ordered digests for the test file and unique GREEN targets."""
    paths = [spec.test_file, *_green_targets(spec)]
    files = {}
    for path in paths:
        key = _event_path(path, event_log)
        if key not in files:
            files[key] = _digest(_snapshot(path))
    return files


def _read_if_exists(path: Path) -> str:
    try:
        return path.read_text()
    except OSError:
        return ""


def _is_stagnant(green_attempts: int, max_green_attempts: int, green_result: PhaseResult) -> bool:
    """True when GREEN exhausted its full retry budget without ever passing
    or hitting a hard abort -- a genuinely stuck attempt worth reflecting on,
    as opposed to a single off-target try a normal retry could still fix.
    This is pod-agnostic: it only needs the attempt count TDDCycleRunner
    already tracks, not any pod-specific telemetry/diagnosis format."""
    return green_attempts >= max_green_attempts and not _is_abort(green_result)


def _is_red_security_gate_failure(result: PhaseResult) -> bool:
    """RED security-gate findings are terminal, even when output is non-empty."""
    return (result.error or "").startswith("Security gate:")


def _is_abort(result: PhaseResult) -> bool:
    """True for security/policy failures that cannot be fixed by retry."""
    if result.error is None:
        return False
    for prefix in (
        "ForbiddenImport:", "SecurityBreach:",
        # Container infrastructure failures — no point retrying with LLM
        "Error: can only create exec sessions",
        "Error: no such container",
        "vitest timed out",
    ):
        if result.error.startswith(prefix):
            return True
    return False
