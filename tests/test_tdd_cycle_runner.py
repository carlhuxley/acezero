# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for TDDCycleRunner (acezero-2qm).

Uses controlled pod doubles so we can drive exact pass/fail sequences
without touching the container or LLM.
"""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


from acezero.agents.language_pod import PhaseResult, PodSpec, TokenUsage
from acezero.agents.tdd_cycle_runner import CycleResult, TDDCycleRunner
from acezero.storage.schemas import CuratorOutput, DeltaBullet, ReflectorOutput

# ---------------------------------------------------------------------------
# Test doubles
# ---------------------------------------------------------------------------

class ControlledPod:
    """Pod double: RED always fails; GREEN passes on Nth attempt; REFACTOR passes."""

    def __init__(self, green_pass_on: int = 1, refactor_passes: bool = True):
        self._green_pass_on = green_pass_on
        self._green_count = 0
        self._refactor_passes = refactor_passes
        self.green_specs: list[PodSpec] = []

    def run_red(self, spec: PodSpec) -> PhaseResult:
        return PhaseResult(passed=False, output="test fails: no impl", error=None)

    def run_green(self, spec: PodSpec) -> PhaseResult:
        self.green_specs.append(spec)
        self._green_count += 1
        if self._green_count >= self._green_pass_on:
            return PhaseResult(passed=True, output="1 passed", error=None)
        return PhaseResult(passed=False, output="AssertionError: expected 3 got 0", error=None)

    def run_refactor(self, spec: PodSpec) -> PhaseResult:
        if self._refactor_passes:
            return PhaseResult(passed=True, output="1 passed", error=None)
        return PhaseResult(passed=False, output="FAILED", error="refactor broke tests")

    def token_usage(self) -> list[TokenUsage]:
        return []


class BulletTrackingPod(ControlledPod):
    """GREEN reports which playbook bullets it "retrieved", like a real
    WorkerAgent-backed pod does via PhaseResult.retrieved_bullet_ids."""

    def __init__(self, bullet_ids, **kw):
        super().__init__(**kw)
        self._bullet_ids = bullet_ids

    def run_green(self, spec: PodSpec) -> PhaseResult:
        result = super().run_green(spec)
        result.retrieved_bullet_ids = list(self._bullet_ids)
        return result


class AbortingRedPod(ControlledPod):
    """RED returns a forbidden import error → should abort cycle."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.red_calls = 0

    def run_red(self, spec: PodSpec) -> PhaseResult:
        self.red_calls += 1
        return PhaseResult(passed=False, output="", error="ForbiddenImport: os")


class RedRetryPod(ControlledPod):
    """RED fails before-pulse on the first attempt, succeeds for real on the second."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.red_calls = 0

    def run_red(self, spec: PodSpec) -> PhaseResult:
        self.red_calls += 1
        if self.red_calls == 1:
            return PhaseResult(passed=False, output="", error="SyntaxError: unexpected EOF")
        return PhaseResult(passed=False, output="test fails: no impl", error=None)


class RedFailsBeforePulsePod(ControlledPod):
    """RED fails during generation/parsing, before ever reaching the
    container -- output="" is what all three real pods (Python/TS/Go) return
    for this case (e.g. a plain SyntaxError from the LLM's own code, not a
    security/policy issue matched by _is_abort's prefix list)."""

    def run_red(self, spec: PodSpec) -> PhaseResult:
        return PhaseResult(passed=False, output="", error="invalid character '—' (U+2014)")


class AbortingGreenPod(ControlledPod):
    """GREEN returns a security breach → should abort without further retries."""

    def run_green(self, spec: PodSpec) -> PhaseResult:
        self.green_specs.append(spec)
        return PhaseResult(passed=False, output="", error="SecurityBreach: hash mismatch")


class TokenPod(ControlledPod):
    """Accumulates one TokenUsage record per phase call."""

    def __init__(self, actual_model=None, requested_model=None, provider=None):
        super().__init__()
        self._usage: list[TokenUsage] = []
        self._actual_model = actual_model
        self._requested_model = requested_model
        self._provider = provider

    def _usage_kwargs(self, spec: PodSpec, input_tokens: int) -> dict:
        return {
            "cycle_number": spec.cycle_number,
            "input_tokens": input_tokens,
            "output_tokens": 0,
            "actual_model": self._actual_model,
            "requested_model": self._requested_model,
            "provider": self._provider,
        }

    def run_red(self, spec: PodSpec) -> PhaseResult:
        self._usage.append(TokenUsage(**self._usage_kwargs(spec, 50)))
        return super().run_red(spec)

    def run_green(self, spec: PodSpec) -> PhaseResult:
        self._usage.append(TokenUsage(**self._usage_kwargs(spec, 150)))
        return super().run_green(spec)

    def run_refactor(self, spec: PodSpec) -> PhaseResult:
        self._usage.append(TokenUsage(**self._usage_kwargs(spec, 80)))
        return super().run_refactor(spec)

    def token_usage(self) -> list[TokenUsage]:
        return list(self._usage)


def _spec(tmp_path: Path) -> PodSpec:
    return PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "test_add.py",
        implementation_file=tmp_path / "add.py",
        cycle_number=1,
    )


# ---------------------------------------------------------------------------
# Behavior 1: full happy-path RED → GREEN → REFACTOR (tracer bullet)
# ---------------------------------------------------------------------------

def test_full_cycle_success(tmp_path):
    runner = TDDCycleRunner(ControlledPod())
    result = runner.run(_spec(tmp_path))

    assert isinstance(result, CycleResult)
    assert result.success is True
    assert result.red_result.passed is False
    assert result.green_result.passed is True
    assert result.refactor_result is not None
    assert result.refactor_result.passed is True


# ---------------------------------------------------------------------------
# Behavior 2: RED abort (ForbiddenImport) → no GREEN attempted
# ---------------------------------------------------------------------------

def test_red_abort_skips_green_and_refactor(tmp_path):
    pod = AbortingRedPod()
    runner = TDDCycleRunner(pod)
    result = runner.run(_spec(tmp_path))

    assert result.success is False
    assert result.green_attempts == 0
    assert result.refactor_result is None
    assert "RED aborted" in (result.error or "")


def test_red_failure_before_pulse_also_aborts_without_wasting_green_attempts(tmp_path):
    """Regression: a RED failure with no error prefix _is_abort recognizes
    (e.g. a raw SyntaxError) used to fall through to GREEN, which would then
    burn every retry pulsing a test file that was never actually written."""
    pod = RedFailsBeforePulsePod()
    runner = TDDCycleRunner(pod)
    result = runner.run(_spec(tmp_path))

    assert result.success is False
    assert result.green_attempts == 0
    assert len(pod.green_specs) == 0
    assert result.refactor_result is None
    assert "RED aborted" in (result.error or "")
    assert "invalid character" in (result.error or "")


def test_red_retries_before_pulse_failure_and_then_succeeds(tmp_path):
    pod = RedRetryPod()
    runner = TDDCycleRunner(pod, max_red_attempts=2)
    result = runner.run(_spec(tmp_path))

    assert pod.red_calls == 2
    assert result.success is True  # ControlledPod's GREEN passes on first attempt


def test_red_retry_exhausted_still_aborts(tmp_path):
    pod = RedFailsBeforePulsePod()  # always fails before-pulse
    runner = TDDCycleRunner(pod, max_red_attempts=2)
    result = runner.run(_spec(tmp_path))

    assert result.success is False
    assert len(pod.green_specs) == 0
    assert "RED aborted" in (result.error or "")


def test_red_never_retries_a_security_abort(tmp_path):
    pod = AbortingRedPod()
    runner = TDDCycleRunner(pod, max_red_attempts=3)
    runner.run(_spec(tmp_path))
    assert pod.red_calls == 1  # security/policy aborts skip the retry loop entirely


def test_red_failure_with_real_output_still_proceeds_to_green(tmp_path):
    """A normal RED failure (test ran for real in the container and failed
    as expected, e.g. ImportError with no impl yet) has real pytest/vitest/go
    output -- must NOT be mistaken for the no-pulse case above."""
    pod = ControlledPod()  # run_red returns output="test fails: no impl"
    runner = TDDCycleRunner(pod)
    result = runner.run(_spec(tmp_path))

    assert len(pod.green_specs) >= 1
    assert result.success is True


# ---------------------------------------------------------------------------
# Behavior 3: GREEN fails first attempt, succeeds on second
# ---------------------------------------------------------------------------

def test_green_retry_succeeds_on_second_attempt(tmp_path):
    runner = TDDCycleRunner(ControlledPod(green_pass_on=2))
    result = runner.run(_spec(tmp_path))

    assert result.success is True
    assert result.green_attempts == 2


# ---------------------------------------------------------------------------
# Behavior 4: GREEN exhausts all retries → success=False
# ---------------------------------------------------------------------------

def test_green_exhausts_retries_returns_failure(tmp_path):
    runner = TDDCycleRunner(ControlledPod(green_pass_on=999), max_green_attempts=3)
    result = runner.run(_spec(tmp_path))

    assert result.success is False
    assert result.green_attempts == 3
    assert result.refactor_result is None


# ---------------------------------------------------------------------------
# Behavior 5: REFACTOR fails → success=False with refactor_result populated
# ---------------------------------------------------------------------------

def test_refactor_failure_returns_success_false(tmp_path):
    runner = TDDCycleRunner(ControlledPod(refactor_passes=False))
    result = runner.run(_spec(tmp_path))

    assert result.success is False
    assert result.refactor_result is not None
    assert result.refactor_result.passed is False


# ---------------------------------------------------------------------------
# Behavior 6: GREEN abort (SecurityBreach) stops retries immediately
# ---------------------------------------------------------------------------

def test_green_abort_stops_retries(tmp_path):
    pod = AbortingGreenPod()
    runner = TDDCycleRunner(pod, max_green_attempts=3)
    result = runner.run(_spec(tmp_path))

    assert result.success is False
    assert len(pod.green_specs) == 1  # only one attempt made


# ---------------------------------------------------------------------------
# Behavior 7: error_output from failed GREEN is passed to next attempt
# ---------------------------------------------------------------------------

def test_error_output_threaded_to_retry(tmp_path):
    pod = ControlledPod(green_pass_on=2)
    runner = TDDCycleRunner(pod)
    runner.run(_spec(tmp_path))

    # First attempt gets blank error_output
    assert pod.green_specs[0].error_output == ""
    # Second attempt gets the output from the first failure
    assert "AssertionError" in pod.green_specs[1].error_output


# ---------------------------------------------------------------------------
# Behavior 8: token_usage from pod is captured in CycleResult
# ---------------------------------------------------------------------------

def test_token_usage_carried_in_result(tmp_path):
    runner = TDDCycleRunner(TokenPod())
    result = runner.run(_spec(tmp_path))

    # full cycle: red + green + refactor → 3 records
    assert len(result.token_usage) == 3
    assert result.token_usage[0].input_tokens == 50   # red
    assert result.token_usage[1].input_tokens == 150  # green
    assert result.token_usage[2].input_tokens == 80   # refactor


# ---------------------------------------------------------------------------
# Behavior 9: ExperimentLogger.log_tdd_cycle called after each cycle
# ---------------------------------------------------------------------------

def test_experiment_logger_called_on_success(tmp_path):
    calls = []

    class _Logger:
        def log_tdd_cycle(self, **kwargs):
            calls.append(kwargs)

    spec = _spec(tmp_path)
    spec.test_file.write_text("# test")
    spec.implementation_file.write_text("# impl")

    runner = TDDCycleRunner(ControlledPod(), experiment_logger=_Logger(), playbook_id="test-pb")
    runner.run(spec)

    assert len(calls) == 1
    c = calls[0]
    assert c["cycle_number"] == 1
    assert c["requirement"] == "add two numbers"
    assert c["green_passed"] is True
    assert c["red_passed"] is False
    assert c["playbook_id"] == "test-pb"
    assert c["retry_count"] == 1


def test_experiment_logger_receives_model_attribution(tmp_path):
    """Model identity captured by the pod's TokenUsage entries must reach
    log_tdd_cycle -- previously TDDCycleRunner._log() never passed
    actual_model/requested_model/provider even though ExperimentLogger
    always accepted them, so 93% of historical rows were unattributed."""
    calls = []

    class _Logger:
        def log_tdd_cycle(self, **kwargs):
            calls.append(kwargs)

    pod = TokenPod(
        actual_model="anthropic/claude-3.5-haiku",
        requested_model="anthropic/claude-3.5-haiku",
        provider="openrouter",
    )
    runner = TDDCycleRunner(pod, experiment_logger=_Logger())
    runner.run(_spec(tmp_path))

    assert len(calls) == 1
    assert calls[0]["actual_model"] == "anthropic/claude-3.5-haiku"
    assert calls[0]["requested_model"] == "anthropic/claude-3.5-haiku"
    assert calls[0]["provider"] == "openrouter"


def test_experiment_logger_model_attribution_absent_when_pod_reports_none(tmp_path):
    calls = []

    class _Logger:
        def log_tdd_cycle(self, **kwargs):
            calls.append(kwargs)

    runner = TDDCycleRunner(ControlledPod(), experiment_logger=_Logger())
    runner.run(_spec(tmp_path))

    assert calls[0]["actual_model"] is None
    assert calls[0]["requested_model"] is None
    assert calls[0]["provider"] is None


def test_experiment_logger_called_on_red_abort(tmp_path):
    calls = []

    class _Logger:
        def log_tdd_cycle(self, **kwargs):
            calls.append(kwargs)

    runner = TDDCycleRunner(AbortingRedPod(), experiment_logger=_Logger())
    runner.run(_spec(tmp_path))

    assert len(calls) == 1
    assert calls[0]["green_passed"] is False


def test_no_experiment_logger_does_not_raise(tmp_path):
    runner = TDDCycleRunner(ControlledPod())   # no logger
    result = runner.run(_spec(tmp_path))
    assert result.success is True


# ---------------------------------------------------------------------------
# Behavior 10: Reflector + Curator learning loop
# ---------------------------------------------------------------------------

class _FakeDeltaBullet:
    def __init__(self, content, section="strategies_and_hard_rules"):
        self.content = content
        self.section = section
        self.content_hash = f"fake-hash-{content[:8]}"


class _FakeReflectorOutput:
    pass


class _FakeCuratorOutput:
    def __init__(self, bullets):
        self.delta_bullets = bullets
        self.reasoning = "test reasoning"


class _SpyReflector:
    def __init__(self):
        self.calls = []

    def reflect(self, task, generator_output, environment_feedback):
        self.calls.append((task, generator_output, environment_feedback))
        return _FakeReflectorOutput()


class _AcceptingPlaybook:
    """Real apply_updates contract: every proposal lands and its id is
    returned, and get_all_bullets can map that id back to its content."""

    def __init__(self):
        self.bullets = []

    def add(self, curator_output):
        ids = []
        for delta in curator_output.delta_bullets:
            bullet_id = f"ctx-{len(self.bullets) + 1:05d}"
            self.bullets.append(SimpleNamespace(id=bullet_id, content=delta.content))
            ids.append(bullet_id)
        return ids

    def get_all_bullets(self, playbook_id):
        return list(self.bullets)


class _SpyCurator:
    def __init__(self, bullets=None):
        self.curate_calls = []
        self.apply_calls = []
        self._bullets = bullets or [_FakeDeltaBullet("always use pathlib")]
        self.playbook_manager = _AcceptingPlaybook()

    def curate(self, reflector_output, playbook_id, task_context=None):
        self.curate_calls.append((reflector_output, playbook_id, task_context))
        return _FakeCuratorOutput(self._bullets)

    def apply_updates(self, playbook_id, curator_output):
        self.apply_calls.append((playbook_id, curator_output))
        return self.playbook_manager.add(curator_output)


def test_reflector_and_curator_called_on_success(tmp_path):
    reflector = _SpyReflector()
    curator = _SpyCurator()
    runner = TDDCycleRunner(
        ControlledPod(),
        reflector=reflector,
        curator=curator,
        playbook_id="test-pb",
    )
    result = runner.run(_spec(tmp_path))

    assert result.success is True
    assert len(reflector.calls) == 1
    assert len(curator.curate_calls) == 1
    assert curator.curate_calls[0][1] == "test-pb"
    assert len(curator.apply_calls) == 1


def test_team_id_included_in_curator_task_context(tmp_path):
    curator = _SpyCurator()
    runner = TDDCycleRunner(
        ControlledPod(), reflector=_SpyReflector(), curator=curator, team_id="payments",
    )
    runner.run(_spec(tmp_path))
    assert curator.curate_calls[0][2]["team_id"] == "payments"


def test_team_id_defaults_to_none_in_task_context(tmp_path):
    curator = _SpyCurator()
    runner = TDDCycleRunner(ControlledPod(), reflector=_SpyReflector(), curator=curator)
    runner.run(_spec(tmp_path))
    assert curator.curate_calls[0][2]["team_id"] is None


def test_learned_bullets_in_cycle_result(tmp_path):
    curator = _SpyCurator(bullets=[
        _FakeDeltaBullet("use dataclasses for value objects"),
        _FakeDeltaBullet("avoid mutable defaults"),
    ])
    runner = TDDCycleRunner(ControlledPod(), reflector=_SpyReflector(), curator=curator)
    result = runner.run(_spec(tmp_path))

    assert len(result.learned_bullets) == 2
    assert result.learned_bullets[0].content == "use dataclasses for value objects"


def test_learning_runs_on_stagnant_green_failure(tmp_path):
    """A GREEN that exhausts every retry attempt without ever passing or
    hitting a hard abort is stagnation -- there's a real, exhausted attempt
    worth reflecting on, so Reflector/Curator run even though the cycle
    failed overall."""
    reflector = _SpyReflector()
    curator = _SpyCurator()
    runner = TDDCycleRunner(
        ControlledPod(green_pass_on=999),
        max_green_attempts=1,
        reflector=reflector,
        curator=curator,
    )
    result = runner.run(_spec(tmp_path))

    assert result.success is False
    assert len(reflector.calls) == 1
    assert len(curator.curate_calls) == 1
    assert len(curator.apply_calls) == 1
    assert len(result.learned_bullets) == 1


class ProtectedShapePod(ControlledPod):
    """Pod double reporting a fixed set of contract-protected symbol names,
    like PythonLanguagePod.protected_symbols() does for a scaffolded
    module -- exercises the causal-invariant-hierarchy clause _learn()
    prepends to what the Reflector sees."""

    def __init__(self, symbols, **kw):
        super().__init__(**kw)
        self._symbols = symbols

    def protected_symbols(self):
        return list(self._symbols)


def test_learn_feeds_causal_invariant_clause_when_pod_reports_protected_symbols(tmp_path):
    reflector = _SpyReflector()
    curator = _SpyCurator()
    runner = TDDCycleRunner(
        ProtectedShapePod(["Node", "WorkspaceSnapshot"], green_pass_on=999),
        max_green_attempts=1,
        reflector=reflector,
        curator=curator,
    )
    runner.run(_spec(tmp_path))

    assert len(reflector.calls) == 1
    feedback = reflector.calls[0][2].feedback
    assert "IMMUTABLE CONTRACT CONSTRAINT" in feedback
    assert "Node, WorkspaceSnapshot" in feedback
    assert "NEVER a reason to add defaults" in feedback
    assert "GREEN phase failed" in feedback  # original feedback text preserved after the clause


def test_learn_omits_causal_invariant_clause_for_a_plain_pod(tmp_path):
    reflector = _SpyReflector()
    curator = _SpyCurator()
    runner = TDDCycleRunner(
        ControlledPod(green_pass_on=999),
        max_green_attempts=1,
        reflector=reflector,
        curator=curator,
    )
    runner.run(_spec(tmp_path))

    assert len(reflector.calls) == 1
    feedback = reflector.calls[0][2].feedback
    assert feedback is None or "IMMUTABLE CONTRACT CONSTRAINT" not in feedback


def test_learn_omits_causal_invariant_clause_when_protected_symbols_is_empty(tmp_path):
    reflector = _SpyReflector()
    curator = _SpyCurator()
    runner = TDDCycleRunner(
        ProtectedShapePod([], green_pass_on=999),
        max_green_attempts=1,
        reflector=reflector,
        curator=curator,
    )
    runner.run(_spec(tmp_path))

    feedback = reflector.calls[0][2].feedback
    assert feedback is None or "IMMUTABLE CONTRACT CONSTRAINT" not in feedback


def test_learning_skipped_on_green_abort(tmp_path):
    """A security/policy abort is not stagnation -- it's an immediate stop,
    not a genuinely exhausted attempt, so it must not produce bullets."""
    reflector = _SpyReflector()
    curator = _SpyCurator()
    runner = TDDCycleRunner(
        AbortingGreenPod(), max_green_attempts=3, reflector=reflector, curator=curator,
    )
    result = runner.run(_spec(tmp_path))

    assert result.success is False
    assert len(reflector.calls) == 0
    assert len(curator.curate_calls) == 0
    assert result.learned_bullets == []


def test_learning_skipped_on_red_abort(tmp_path):
    reflector = _SpyReflector()
    runner = TDDCycleRunner(AbortingRedPod(), reflector=reflector, curator=_SpyCurator())
    runner.run(_spec(tmp_path))
    assert len(reflector.calls) == 0


def test_learning_failure_does_not_crash_cycle(tmp_path):
    class _BrokenCurator(_SpyCurator):
        def curate(self, *args, **kwargs):
            raise RuntimeError("DB connection lost")

    runner = TDDCycleRunner(
        ControlledPod(),
        reflector=_SpyReflector(),
        curator=_BrokenCurator(),
    )
    result = runner.run(_spec(tmp_path))

    assert result.success is True          # cycle still succeeds
    assert result.learned_bullets == []    # bullets empty on error


def test_no_reflector_leaves_learned_bullets_empty(tmp_path):
    runner = TDDCycleRunner(ControlledPod())   # neither reflector nor curator
    result = runner.run(_spec(tmp_path))
    assert result.learned_bullets == []


# ---------------------------------------------------------------------------
# Behavior 11: audit trail (acezero -- ported from AutonomousTDDAgent's
# native audit emission, now optional via TDDCycleRunner(audit_client=...))
# ---------------------------------------------------------------------------

class _SpyAuditClient:
    def __init__(self):
        self.events = []

    def emit_simple(self, *, event_type, actor_id, payload, playbook_id=None):
        self.events.append({
            "event_type": event_type, "actor_id": actor_id, "payload": payload, "playbook_id": playbook_id,
        })
        return True


def test_no_audit_client_emits_nothing(tmp_path):
    # Default: audit_client=None must not raise and must emit nothing.
    runner = TDDCycleRunner(ControlledPod())
    result = runner.run(_spec(tmp_path))
    assert result.success is True


def test_emits_test_generated_after_red(tmp_path):
    audit = _SpyAuditClient()
    runner = TDDCycleRunner(ControlledPod(), audit_client=audit)
    runner.run(_spec(tmp_path))

    from acezero.audit.schemas import AuditEventType
    types = [e["event_type"] for e in audit.events]
    assert AuditEventType.TEST_GENERATED in types

def test_no_test_generated_event_on_red_abort(tmp_path):
    audit = _SpyAuditClient()
    runner = TDDCycleRunner(AbortingRedPod(), audit_client=audit)
    runner.run(_spec(tmp_path))

    from acezero.audit.schemas import AuditEventType
    types = [e["event_type"] for e in audit.events]
    assert AuditEventType.TEST_GENERATED not in types
    assert AuditEventType.CYCLE_COMPLETED in types


def test_emits_implementation_generated_after_green_passes(tmp_path):
    audit = _SpyAuditClient()
    runner = TDDCycleRunner(ControlledPod(), audit_client=audit)
    runner.run(_spec(tmp_path))

    from acezero.audit.schemas import AuditEventType
    types = [e["event_type"] for e in audit.events]
    assert AuditEventType.IMPLEMENTATION_GENERATED in types


def test_no_implementation_generated_event_when_green_never_passes(tmp_path):
    audit = _SpyAuditClient()
    runner = TDDCycleRunner(ControlledPod(green_pass_on=999), max_green_attempts=1, audit_client=audit)
    runner.run(_spec(tmp_path))

    from acezero.audit.schemas import AuditEventType
    types = [e["event_type"] for e in audit.events]
    assert AuditEventType.IMPLEMENTATION_GENERATED not in types


def test_emits_cycle_completed_with_success_and_bullets_learned(tmp_path):
    from acezero.storage.schemas import DeltaBullet

    audit = _SpyAuditClient()
    curator = _SpyCurator(bullets=[DeltaBullet(section="s", content="use pathlib")])
    runner = TDDCycleRunner(
        ControlledPod(), reflector=_SpyReflector(), curator=curator, audit_client=audit,
    )
    runner.run(_spec(tmp_path))

    from acezero.audit.schemas import AuditEventType
    completed = [e for e in audit.events if e["event_type"] == AuditEventType.CYCLE_COMPLETED]
    assert len(completed) == 1
    assert completed[0]["payload"]["success"] is True
    assert completed[0]["payload"]["bullets_learned"] == 1


def test_cycle_completed_names_the_test_it_ran(tmp_path):
    """#79: the uplift engine reports regressions by test id, so each cycle
    records which scenario's test it was. The scenario text is stable across
    reruns; a generated test function's name is not."""
    audit = _SpyAuditClient()
    runner = TDDCycleRunner(ControlledPod(), audit_client=audit)
    runner.run(_spec(tmp_path))

    from acezero.audit.schemas import AuditEventType
    (completed,) = [e for e in audit.events if e["event_type"] == AuditEventType.CYCLE_COMPLETED]
    assert completed["payload"]["test_id"] == "test_add.py::add two numbers"


def test_cycle_completed_test_id_prefers_the_scenario_name(tmp_path):
    import dataclasses

    audit = _SpyAuditClient()
    runner = TDDCycleRunner(ControlledPod(), audit_client=audit)
    runner.run(dataclasses.replace(_spec(tmp_path), scenario_name="Adds two numbers"))

    from acezero.audit.schemas import AuditEventType
    (completed,) = [e for e in audit.events if e["event_type"] == AuditEventType.CYCLE_COMPLETED]
    assert completed["payload"]["test_id"] == "test_add.py::Adds two numbers"


def test_emits_pattern_learned_per_bullet(tmp_path):
    from acezero.storage.schemas import DeltaBullet

    audit = _SpyAuditClient()
    curator = _SpyCurator(bullets=[
        DeltaBullet(section="s1", content="use pathlib"),
        DeltaBullet(section="s2", content="avoid mutable defaults"),
    ])
    runner = TDDCycleRunner(
        ControlledPod(), reflector=_SpyReflector(), curator=curator, audit_client=audit,
    )
    runner.run(_spec(tmp_path))

    from acezero.audit.schemas import AuditEventType
    learned = [e for e in audit.events if e["event_type"] == AuditEventType.PATTERN_LEARNED]
    assert len(learned) == 2


def test_audit_events_include_playbook_id(tmp_path):
    audit = _SpyAuditClient()
    runner = TDDCycleRunner(ControlledPod(), playbook_id="my-playbook", audit_client=audit)
    runner.run(_spec(tmp_path))
    assert all(e["playbook_id"] == "my-playbook" for e in audit.events)


def test_audit_emit_failure_does_not_crash_cycle(tmp_path):
    class _BrokenAuditClient:
        def emit_simple(self, **kwargs):
            raise RuntimeError("audit db down")

    runner = TDDCycleRunner(ControlledPod(), audit_client=_BrokenAuditClient())
    result = runner.run(_spec(tmp_path))
    assert result.success is True


# ---------------------------------------------------------------------------
# Behavior 12: broker telemetry contract -- actor_id/elapsed_seconds/task_type
# must carry real data, since the model router's PerformanceAggregator groups
# metrics BY actor_id and reads these exact payload keys. Before this fix,
# actor_id was a hardcoded constant regardless of model_id, so every model
# routed through TDDCycleRunner collapsed into one indistinguishable bucket.
# ---------------------------------------------------------------------------

def test_default_actor_id_falls_back_to_constant_when_no_model_id(tmp_path):
    audit = _SpyAuditClient()
    runner = TDDCycleRunner(ControlledPod(), audit_client=audit)
    runner.run(_spec(tmp_path))
    assert all(e["actor_id"] == "tdd-agent-cycle-runner" for e in audit.events)


def test_model_id_becomes_the_audit_actor_id(tmp_path):
    audit = _SpyAuditClient()
    runner = TDDCycleRunner(
        ControlledPod(), audit_client=audit, model_id="openrouter/deepseek/deepseek-v4",
    )
    runner.run(_spec(tmp_path))
    assert all(e["actor_id"] == "openrouter/deepseek/deepseek-v4" for e in audit.events)


def test_two_models_produce_distinct_actor_ids(tmp_path):
    """Regression: previously both would collapse to the same constant actor_id,
    so PerformanceAggregator.get_all_agent_metrics() could never see more than
    one 'agent' -- AdaptiveBroker had nothing to route between."""
    audit = _SpyAuditClient()
    TDDCycleRunner(ControlledPod(), audit_client=audit, model_id="model-a").run(_spec(tmp_path))
    TDDCycleRunner(ControlledPod(), audit_client=audit, model_id="model-b").run(_spec(tmp_path))

    actor_ids = {e["actor_id"] for e in audit.events}
    assert actor_ids == {"model-a", "model-b"}


def test_cycle_completed_payload_includes_elapsed_seconds_and_task_type(tmp_path):
    audit = _SpyAuditClient()
    runner = TDDCycleRunner(ControlledPod(), audit_client=audit, task_type="python")
    runner.run(_spec(tmp_path))

    from acezero.audit.schemas import AuditEventType
    completed = [e for e in audit.events if e["event_type"] == AuditEventType.CYCLE_COMPLETED]
    assert len(completed) == 1
    payload = completed[0]["payload"]
    assert payload["task_type"] == "python"
    assert isinstance(payload["elapsed_seconds"], float)
    assert payload["elapsed_seconds"] >= 0.0


def test_cycle_completed_never_fabricates_cost_or_quality_score(tmp_path):
    """No real pricing/quality-scoring instrument exists yet -- the payload
    must omit these keys rather than invent numbers AdaptiveBroker would
    silently route on."""
    audit = _SpyAuditClient()
    runner = TDDCycleRunner(ControlledPod(), audit_client=audit)
    runner.run(_spec(tmp_path))

    from acezero.audit.schemas import AuditEventType
    completed = [e for e in audit.events if e["event_type"] == AuditEventType.CYCLE_COMPLETED]
    payload = completed[0]["payload"]
    assert "cost" not in payload
    assert "quality_score" not in payload
    assert "complexity" not in payload


def test_cycle_completed_payload_includes_retrieved_bullet_ids_and_green_attempts(tmp_path):
    """PlaybookReliabilityAnalyzer.bullet_uplift() (#65) reads these two
    fields straight off CYCLE_COMPLETED -- ExperimentLogger is never
    populated by any live run, so this is the only real signal available."""
    audit = _SpyAuditClient()
    runner = TDDCycleRunner(
        BulletTrackingPod(bullet_ids=["b1", "b2"], green_pass_on=2),
        audit_client=audit,
    )
    runner.run(_spec(tmp_path))

    from acezero.audit.schemas import AuditEventType
    completed = [e for e in audit.events if e["event_type"] == AuditEventType.CYCLE_COMPLETED]
    assert len(completed) == 1
    payload = completed[0]["payload"]
    assert payload["retrieved_bullet_ids"] == ["b1", "b2"]
    assert payload["green_attempts"] == 2


def test_cycle_completed_is_attributed_only_when_cgr3_chose_the_bullets(tmp_path):
    """#98: without CGR3, GREEN got the whole section, so retrieved_bullet_ids
    is not a selection and uplift/eviction must not treat it as one."""
    from acezero.audit.schemas import AuditEventType

    for tag in (False, True):
        audit = _SpyAuditClient()
        TDDCycleRunner(
            BulletTrackingPod(bullet_ids=["b1"], green_pass_on=1),
            audit_client=audit, tag_retrieved_bullets=tag,
        ).run(_spec(tmp_path))
        (completed,) = [e for e in audit.events if e["event_type"] == AuditEventType.CYCLE_COMPLETED]
        assert completed["payload"]["attributed"] is tag


def test_cycle_completed_payload_bullet_ids_empty_when_pod_does_not_track_them(tmp_path):
    audit = _SpyAuditClient()
    runner = TDDCycleRunner(ControlledPod(), audit_client=audit)
    runner.run(_spec(tmp_path))

    from acezero.audit.schemas import AuditEventType
    completed = [e for e in audit.events if e["event_type"] == AuditEventType.CYCLE_COMPLETED]
    assert completed[0]["payload"]["retrieved_bullet_ids"] == []


# ---------------------------------------------------------------------------
# Reflection persistence (#46)
# ---------------------------------------------------------------------------

class _RealShapeReflector:
    """Returns a real ReflectorOutput (not the minimal _FakeReflectorOutput
    used elsewhere in this file), so _persist_reflection's field reads are
    exercised for real."""

    def reflect(self, task, generator_output, environment_feedback):
        return ReflectorOutput(
            error_identification="off-by-one in the loop bound",
            root_cause="used < instead of <=",
            correct_approach="use <= for an inclusive range",
            key_insight="always check boundary conditions",
            code_invariant="i <= n",
        )


class _RealShapeCurator:
    """Returns a real CuratorOutput with real DeltaBullets."""

    def __init__(self, bullets=None):
        self._bullets = bullets if bullets is not None else [
            DeltaBullet(section="strategies_and_hard_rules", content="check boundary conditions"),
        ]
        self.playbook_manager = _AcceptingPlaybook()

    def curate(self, reflector_output, playbook_id, task_context=None):
        return CuratorOutput(delta_bullets=self._bullets, reasoning="matched a known failure pattern")

    def apply_updates(self, playbook_id, curator_output):
        return self.playbook_manager.add(curator_output)


def test_reflection_persisted_on_success(tmp_path):
    runner = TDDCycleRunner(
        ControlledPod(), reflector=_RealShapeReflector(), curator=_RealShapeCurator(),
    )
    runner.run(_spec(tmp_path))

    path = tmp_path / "attempts" / "add_cycle1.reflection.json"
    assert path.exists()
    payload = json.loads(path.read_text())
    assert payload["cycle"] == 1
    assert payload["success"] is True
    assert payload["feature_requirement"] == "add two numbers"
    assert payload["reflector"]["root_cause"] == "used < instead of <="
    assert payload["reflector"]["code_invariant"] == "i <= n"
    assert payload["curator"]["reasoning"] == "matched a known failure pattern"
    assert payload["curator"]["delta_bullets"][0]["content"] == "check boundary conditions"


def test_reflection_persisted_on_stagnant_failure(tmp_path):
    runner = TDDCycleRunner(
        ControlledPod(green_pass_on=999), max_green_attempts=1,
        reflector=_RealShapeReflector(), curator=_RealShapeCurator(),
    )
    result = runner.run(_spec(tmp_path))

    assert result.success is False
    path = tmp_path / "attempts" / "add_cycle1.reflection.json"
    assert path.exists()
    payload = json.loads(path.read_text())
    assert payload["success"] is False


def test_no_reflection_file_when_learning_is_not_configured(tmp_path):
    runner = TDDCycleRunner(ControlledPod())
    runner.run(_spec(tmp_path))
    assert not (tmp_path / "attempts").exists()


def test_reflection_filename_keys_on_implementation_stem_and_cycle(tmp_path):
    spec = PodSpec(
        feature_requirement="multiply two numbers",
        test_file=tmp_path / "test_mul.py",
        implementation_file=tmp_path / "mul.py",
        cycle_number=7,
    )
    runner = TDDCycleRunner(
        ControlledPod(), reflector=_RealShapeReflector(), curator=_RealShapeCurator(),
    )
    runner.run(spec)
    assert (tmp_path / "attempts" / "mul_cycle7.reflection.json").exists()


def test_reflection_write_failure_does_not_lose_returned_bullets(tmp_path):
    # A plain file where "attempts/" needs to be a directory forces a real
    # write failure inside _persist_reflection's own try/except -- confirms
    # that failure can't swallow the bullets _learn() already applied to
    # the playbook and returns to the caller.
    (tmp_path / "attempts").write_text("not a directory")

    bullets = [DeltaBullet(section="strategies_and_hard_rules", content="x")]
    runner = TDDCycleRunner(
        ControlledPod(), reflector=_RealShapeReflector(), curator=_RealShapeCurator(bullets=bullets),
    )
    result = runner.run(_spec(tmp_path))
    assert len(result.learned_bullets) == 1
    assert result.learned_bullets[0].content == "x"


# ---------------------------------------------------------------------------
# Repair-ceiling escalation (#40, extended from the batch path/ModuleTDDBuilder
# to here): one extra GREEN attempt against a stronger model after the normal
# retry budget is exhausted, only when escalation_llm_client is configured.
# ---------------------------------------------------------------------------

class EscalatablePod(ControlledPod):
    """GREEN always fails normally, but passes when escalate=True -- models a
    stronger model succeeding where the configured one couldn't."""

    def __init__(self, escalated_passes: bool = True, **kw):
        super().__init__(green_pass_on=999, **kw)
        self._escalated_passes = escalated_passes
        self.escalated_specs: list[PodSpec] = []

    def run_green(self, spec: PodSpec, *, escalate: bool = False) -> PhaseResult:
        self.green_specs.append(spec)
        if escalate:
            self.escalated_specs.append(spec)
            if self._escalated_passes:
                return PhaseResult(passed=True, output="1 passed", error=None)
            return PhaseResult(passed=False, output="AssertionError: still wrong", error=None)
        return PhaseResult(passed=False, output="AssertionError: expected 3 got 0", error=None)


def test_escalation_not_attempted_when_not_configured(tmp_path):
    pod = EscalatablePod()
    runner = TDDCycleRunner(pod, max_green_attempts=2)
    result = runner.run(_spec(tmp_path))

    assert result.success is False
    assert result.green_attempts == 2
    assert pod.escalated_specs == []


def test_escalation_triggers_after_normal_retries_exhausted_and_succeeds(tmp_path):
    pod = EscalatablePod()
    runner = TDDCycleRunner(
        pod, max_green_attempts=2,
        escalation_llm_client=object(), escalation_model_id="stronger-model",
    )
    result = runner.run(_spec(tmp_path))

    assert result.success is True
    assert result.green_attempts == 3  # 2 normal + 1 escalated
    assert len(pod.escalated_specs) == 1


def test_escalation_failure_still_reports_failure(tmp_path):
    pod = EscalatablePod(escalated_passes=False)
    runner = TDDCycleRunner(
        pod, max_green_attempts=2,
        escalation_llm_client=object(), escalation_model_id="stronger-model",
    )
    result = runner.run(_spec(tmp_path))

    assert result.success is False
    assert result.green_attempts == 3
    assert len(pod.escalated_specs) == 1


def test_escalation_never_attempted_on_abort(tmp_path):
    pod = AbortingGreenPod()
    runner = TDDCycleRunner(
        pod, max_green_attempts=3,
        escalation_llm_client=object(), escalation_model_id="stronger-model",
    )
    result = runner.run(_spec(tmp_path))

    assert result.success is False
    assert len(pod.green_specs) == 1  # no normal retries, no escalation attempt


def test_escalated_attempt_receives_the_last_failures_error_output(tmp_path):
    pod = EscalatablePod()
    runner = TDDCycleRunner(
        pod, max_green_attempts=2,
        escalation_llm_client=object(), escalation_model_id="stronger-model",
    )
    runner.run(_spec(tmp_path))

    assert "AssertionError: expected 3 got 0" in pod.escalated_specs[0].error_output


def test_escalation_emits_audit_event_with_from_and_to_model(tmp_path):
    audit = _SpyAuditClient()
    pod = EscalatablePod()
    runner = TDDCycleRunner(
        pod, max_green_attempts=2, audit_client=audit,
        model_id="base-model", escalation_llm_client=object(), escalation_model_id="stronger-model",
    )
    runner.run(_spec(tmp_path))

    from acezero.audit.schemas import AuditEventType
    escalation_events = [e for e in audit.events if e["event_type"] == AuditEventType.ESCALATION_TRIGGERED]
    assert len(escalation_events) == 1
    event = escalation_events[0]
    assert event["actor_id"] == "stronger-model"
    assert event["payload"]["from_model"] == "base-model"
    assert event["payload"]["to_model"] == "stronger-model"
    assert event["payload"]["success"] is True


def test_no_escalation_audit_event_when_not_configured(tmp_path):
    audit = _SpyAuditClient()
    runner = TDDCycleRunner(EscalatablePod(), max_green_attempts=2, audit_client=audit)
    runner.run(_spec(tmp_path))

    from acezero.audit.schemas import AuditEventType
    types = [e["event_type"] for e in audit.events]
    assert AuditEventType.ESCALATION_TRIGGERED not in types


# ---------------------------------------------------------------------------
# Live dashboard: ExecutionStreamEvent broadcasts around each phase call
# ---------------------------------------------------------------------------

class TestExecutionStreamBroadcasting:
    """TDDCycleRunner.run() is the only real caller of any pod's
    run_red/run_green/run_refactor (confirmed via repo-wide grep) -- these
    tests mock broadcast_event so no real socket I/O happens."""

    def test_full_cycle_broadcasts_started_and_completed_for_each_phase(self, tmp_path):
        with patch("acezero.agents.tdd_cycle_runner.broadcast_event") as mock_broadcast:
            runner = TDDCycleRunner(ControlledPod())
            result = runner.run(_spec(tmp_path))

        assert result.success is True
        phases_and_statuses = [
            (call.args[0].phase, call.args[0].status) for call in mock_broadcast.call_args_list
        ]
        assert ("RED", "started") in phases_and_statuses
        assert ("RED", "completed") in phases_and_statuses
        assert ("GREEN", "started") in phases_and_statuses
        assert ("GREEN", "completed") in phases_and_statuses
        assert ("REFACTOR", "started") in phases_and_statuses
        assert ("REFACTOR", "completed") in phases_and_statuses

    def test_every_broadcast_carries_the_spec_cycle_number(self, tmp_path):
        # Found live, watching a real dashboard: there was no way to tell
        # which TDD cycle a scrolling execution-stream line belonged to.
        spec = _spec(tmp_path)
        assert spec.cycle_number == 1  # the _spec() fixture's own value
        with patch("acezero.agents.tdd_cycle_runner.broadcast_event") as mock_broadcast:
            runner = TDDCycleRunner(ControlledPod())
            runner.run(spec)

        cycle_numbers = {call.args[0].cycle_number for call in mock_broadcast.call_args_list}
        assert cycle_numbers == {1}

    def test_completed_event_carries_exit_code_from_phase_result(self, tmp_path):
        with patch("acezero.agents.tdd_cycle_runner.broadcast_event") as mock_broadcast:
            runner = TDDCycleRunner(ControlledPod())
            runner.run(_spec(tmp_path))

        completed_events = {
            call.args[0].phase: call.args[0] for call in mock_broadcast.call_args_list
            if call.args[0].status == "completed"
        }
        # RED is *supposed* to fail (no implementation exists yet) --
        # exit_code reflects PhaseResult.passed honestly either way.
        assert completed_events["RED"].exit_code == 1
        assert completed_events["GREEN"].exit_code == 0
        assert completed_events["REFACTOR"].exit_code == 0

    def test_each_green_retry_attempt_gets_its_own_broadcast_pair(self, tmp_path):
        with patch("acezero.agents.tdd_cycle_runner.broadcast_event") as mock_broadcast:
            runner = TDDCycleRunner(ControlledPod(green_pass_on=3), max_green_attempts=3)
            runner.run(_spec(tmp_path))

        green_starts = [
            call.args[0] for call in mock_broadcast.call_args_list
            if call.args[0].phase == "GREEN" and call.args[0].status == "started"
        ]
        assert len(green_starts) == 3

    def test_escalated_green_attempt_also_broadcasts(self, tmp_path):
        with patch("acezero.agents.tdd_cycle_runner.broadcast_event") as mock_broadcast:
            runner = TDDCycleRunner(
                EscalatablePod(), max_green_attempts=2,
                escalation_llm_client=object(), escalation_model_id="stronger-model",
            )
            runner.run(_spec(tmp_path))

        green_completions = [
            call.args[0] for call in mock_broadcast.call_args_list
            if call.args[0].phase == "GREEN" and call.args[0].status == "completed"
        ]
        # 2 normal attempts + 1 escalated attempt
        assert len(green_completions) == 3


# ---------------------------------------------------------------------------
# Live dashboard: PlaybookDeltaEvent broadcasts from _learn()
# ---------------------------------------------------------------------------

class TestPlaybookDeltaBroadcasting:
    def test_each_delta_bullet_broadcasts_with_real_fields(self, tmp_path):
        curator = _RealShapeCurator(bullets=[
            DeltaBullet(section="strategies_and_hard_rules", content="check boundary conditions"),
            DeltaBullet(section="domain_knowledge", content="off-by-one errors are common at loop edges"),
        ])
        runner = TDDCycleRunner(
            ControlledPod(green_pass_on=999), max_green_attempts=1,
            reflector=_RealShapeReflector(), curator=curator,
        )
        with patch("acezero.agents.tdd_cycle_runner.broadcast_event") as mock_broadcast:
            runner.run(_spec(tmp_path))

        events = [call.args[0] for call in mock_broadcast.call_args_list if call.args[0].type == "playbook_delta"]
        assert len(events) == 2
        assert events[0].bullet_content == "check boundary conditions"
        assert events[0].bullet_section == "strategies_and_hard_rules"
        assert events[0].root_cause == "used < instead of <="
        assert events[1].bullet_content == "off-by-one errors are common at loop edges"

    def test_missing_root_cause_on_a_minimal_reflector_output_does_not_break_learning(self, tmp_path):
        # _FakeReflectorOutput (used elsewhere in this file) has no
        # root_cause attribute at all -- broadcasting must never be able to
        # swallow the real learn pass over a missing field on a test double
        # or an unusual Reflector implementation.
        curator = _SpyCurator(bullets=[_FakeDeltaBullet("always use pathlib")])
        runner = TDDCycleRunner(ControlledPod(), reflector=_SpyReflector(), curator=curator)
        result = runner.run(_spec(tmp_path))
        assert len(result.learned_bullets) == 1


# ---------------------------------------------------------------------------
# Live dashboard: thread-local phase context for incremental "chunk" events
# (issue #77) -- set_current_phase() tags the thread for the duration of
# call() so acezero/agents/podman_runner.py's _run_streaming(), several
# call-stack levels below pod.run_red/run_green/run_refactor, knows which
# phase to tag ExecutionStreamEvent("chunk") broadcasts with.
# ---------------------------------------------------------------------------

class PhaseInspectingPod(ControlledPod):
    """Records broadcaster.current_phase() as seen from inside each phase
    method -- i.e. the real call-stack position _run_streaming() would read
    it from, not from TDDCycleRunner itself."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.observed_phases: list[str | None] = []

    def run_red(self, spec: PodSpec) -> PhaseResult:
        from acezero.ui.broadcaster import current_phase
        self.observed_phases.append(current_phase())
        return super().run_red(spec)

    def run_green(self, spec: PodSpec) -> PhaseResult:
        from acezero.ui.broadcaster import current_phase
        self.observed_phases.append(current_phase())
        return super().run_green(spec)

    def run_refactor(self, spec: PodSpec) -> PhaseResult:
        from acezero.ui.broadcaster import current_phase
        self.observed_phases.append(current_phase())
        return super().run_refactor(spec)


class TestPhaseContextPropagation:
    def test_each_phase_method_sees_its_own_phase_tag(self, tmp_path):
        from acezero.ui.broadcaster import current_phase

        pod = PhaseInspectingPod()
        runner = TDDCycleRunner(pod)
        runner.run(_spec(tmp_path))

        assert pod.observed_phases == ["RED", "GREEN", "REFACTOR"]
        # Reset after each call -- a later send_pulse() on this thread
        # outside any _run_phase() must not inherit a stale tag.
        assert current_phase() is None

    def test_phase_is_cleared_even_when_the_phase_call_raises(self, tmp_path):
        from acezero.ui.broadcaster import current_phase

        class RaisingPod(ControlledPod):
            def run_red(self, spec: PodSpec) -> PhaseResult:
                raise RuntimeError("boom")

        runner = TDDCycleRunner(RaisingPod())
        try:
            runner.run(_spec(tmp_path))
        except RuntimeError:
            pass
        assert current_phase() is None


def test_refactor_that_breaks_tests_reports_the_test_output(tmp_path):
    """A refactor whose pulse fails returns passed=False with the pytest
    output and error=None. The cycle error was the bare "REFACTOR phase
    failed", so neither the log nor the Reflector saw what broke (#101 run)."""

    class BrokenRefactorPod(ControlledPod):
        def run_refactor(self, spec):
            return PhaseResult(
                passed=False, output="FAILED tests/test_x.py::test_y - KeyError: 'modules'", error=None,
            )

    result = TDDCycleRunner(BrokenRefactorPod()).run(_spec(tmp_path))
    assert not result.success
    assert "KeyError: 'modules'" in result.error
    assert "GREEN code kept" in result.error
