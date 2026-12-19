# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Phase routing glue (features/phase_routing.feature, part 2): the config's
phase_models and top_rung_cycles, TDDCycleRunner's RED and REFACTOR ladders,
CycleRouter's top-rung cap, IterativeTDDRunner and build_agent.

Hand-written: these modules import the audit schemas (sqlalchemy), which
ACE's sandbox lacks. Pod and audit doubles; no LLM or podman.
"""
from unittest.mock import MagicMock

import pytest

from acezero.agents.cycle_router import CycleRouter
from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.tdd_cycle_runner import TDDCycleRunner
from acezero.audit.schemas import AuditEventType
from acezero.cli.config import ProjectConfig
from acezero.cli.factory import build_agent

CLIENTS = {"base/0": "client-base", "red/1": "client-red1", "red/2": "client-red2",
           "ref/1": "client-ref1", "ref/2": "client-ref2"}


class PhasePod:
    """Records the client each phase ran on. RED fails as it should, unless
    red_unpulsed lists attempts (from 0) that never reach the sandbox; GREEN
    passes; REFACTOR returns refactor_results in turn."""

    def __init__(self, *, red_unpulsed=(), refactor_results=None):
        self.client = None
        self.calls: list[tuple[str, str]] = []
        self._red_unpulsed = set(red_unpulsed)
        self._red_attempt = 0
        self._refactor_results = list(refactor_results or [PhaseResult(passed=True, output="1 passed")])

    def use_llm_client(self, client):
        self.client = client

    def run_red(self, spec):
        self.calls.append(("RED", self.client))
        attempt, self._red_attempt = self._red_attempt, self._red_attempt + 1
        if attempt in self._red_unpulsed:
            return PhaseResult(passed=False, output="", error="RED_INVALID: no test")
        return PhaseResult(passed=False, output="test fails: no impl")

    def run_green(self, spec, escalate=False):
        self.calls.append(("GREEN", self.client))
        return PhaseResult(passed=True, output="1 passed")

    def run_refactor(self, spec):
        self.calls.append(("REFACTOR", self.client))
        return self._refactor_results.pop(0)

    def token_usage(self):
        return []


def _spec(tmp_path):
    return PodSpec(feature_requirement="add", test_file=tmp_path / "test_add.py",
                   implementation_file=tmp_path / "add.py", cycle_number=1)


def _runner(pod, audit=None, **kw):
    return TDDCycleRunner(pod, audit_client=audit or MagicMock(), model_id="base/0",
                          phase_clients=CLIENTS, base_model="base/0", **kw)


def _payload(audit):
    (call,) = [c for c in audit.emit_simple.call_args_list
               if c.kwargs["event_type"] == AuditEventType.CYCLE_COMPLETED]
    return call.kwargs["payload"]


# -- RED ---------------------------------------------------------------------------


def test_red_runs_on_its_ladder_and_green_on_the_base_model(tmp_path):
    pod = PhasePod()
    audit = MagicMock()

    _runner(pod, audit, red_ladder=["red/1", "red/2"]).run(_spec(tmp_path))

    assert pod.calls[:2] == [("RED", "client-red1"), ("GREEN", "client-base")]
    assert _payload(audit)["red_models"] == ["red/1"]
    (test_generated,) = [c for c in audit.emit_simple.call_args_list
                         if c.kwargs["event_type"] == AuditEventType.TEST_GENERATED]
    assert test_generated.kwargs["actor_id"] == "red/1"


def test_a_red_retry_steps_up_a_rung(tmp_path):
    pod = PhasePod(red_unpulsed={0})
    audit = MagicMock()

    _runner(pod, audit, red_ladder=["red/1", "red/2"]).run(_spec(tmp_path))

    assert [c for c in pod.calls if c[0] == "RED"] == [("RED", "client-red1"), ("RED", "client-red2")]
    assert _payload(audit)["red_models"] == ["red/1", "red/2"]


def test_with_an_attempt_plan_green_starts_on_the_plan_after_red(tmp_path):
    pod = PhasePod()

    TDDCycleRunner(pod, audit_client=MagicMock(), attempt_plan=["ref/2"], plan_clients=CLIENTS,
                   model_id="ref/2", red_ladder=["red/1"], phase_clients=CLIENTS,
                   base_model="base/0").run(_spec(tmp_path))

    assert pod.calls[:2] == [("RED", "client-red1"), ("GREEN", "client-ref2")]


# -- REFACTOR ------------------------------------------------------------------------


def test_refactor_runs_on_its_own_ladder_and_returns_to_the_base(tmp_path):
    pod = PhasePod()
    audit = MagicMock()

    _runner(pod, audit, refactor_ladder=["ref/1", "ref/2"]).run(_spec(tmp_path))

    assert [c for c in pod.calls if c[0] == "REFACTOR"] == [("REFACTOR", "client-ref1")]
    assert pod.client == "client-base"
    assert (_payload(audit)["refactor_models"], _payload(audit)["refactor_outcome"]) == (["ref/1"], "kept")


@pytest.mark.parametrize("first", [
    PhaseResult(passed=True, output="REFACTOR skipped (patch did not apply: no match); GREEN code kept"),
    PhaseResult(passed=False, output="1 failed"),
])
def test_a_skipped_or_failed_refactor_tries_the_next_rung(tmp_path, first):
    pod = PhasePod(refactor_results=[first, PhaseResult(passed=True, output="1 passed")])
    audit = MagicMock()

    result = _runner(pod, audit, refactor_ladder=["ref/1", "ref/2"]).run(_spec(tmp_path))

    assert [c[1] for c in pod.calls if c[0] == "REFACTOR"] == ["client-ref1", "client-ref2"]
    assert result.success is True
    assert _payload(audit)["refactor_outcome"] == "kept"


def test_a_no_op_ends_refactor_and_is_recorded_as_one(tmp_path):
    pod = PhasePod(refactor_results=[PhaseResult(passed=True, output="REFACTOR: no changes proposed")])
    audit = MagicMock()

    _runner(pod, audit, refactor_ladder=["ref/1", "ref/2"]).run(_spec(tmp_path))

    assert [c[1] for c in pod.calls if c[0] == "REFACTOR"] == ["client-ref1"]
    assert _payload(audit)["refactor_outcome"] == "no-op"


def test_every_rung_skipped_keeps_green_and_records_skipped(tmp_path):
    skipped = PhaseResult(passed=True, output="REFACTOR skipped (model reply failed: x); GREEN code kept")
    pod = PhasePod(refactor_results=[skipped, skipped])
    audit = MagicMock()

    result = _runner(pod, audit, refactor_ladder=["ref/1", "ref/2"]).run(_spec(tmp_path))

    assert result.success is True
    assert _payload(audit)["refactor_models"] == ["ref/1", "ref/2"]
    assert _payload(audit)["refactor_outcome"] == "skipped"


def test_without_phase_ladders_the_payload_keeps_todays_shape(tmp_path):
    pod = PhasePod()
    audit = MagicMock()

    TDDCycleRunner(pod, audit_client=audit, model_id="base/0").run(_spec(tmp_path))

    assert not {"red_models", "refactor_models", "refactor_outcome"} & set(_payload(audit))
    assert pod.client is None


# -- CycleRouter's top-rung cap ----------------------------------------------------------


def test_the_cap_drops_the_top_rung_once_enough_cycles_used_it(capsys):
    router = CycleRouter(["a/1", "b/2"], {"a/1": 1, "b/2": 2}, attempts_per_rung=1, max_attempts=2,
                         top_rung_cycles=1)

    assert router.route(1, impl_exists=False, edit_files=0).plan == ["a/1", "b/2"]
    router.record_cycle(["a/1", "b/2"])
    router.record_cycle(["a/1"])

    assert router.top_cycles == 1
    assert router.route(2, impl_exists=False, edit_files=0).plan == ["a/1"]
    assert "top_rung_cycles cap" in capsys.readouterr().out


def test_no_cap_and_a_pinned_router_never_count():
    router = CycleRouter(["a/1", "b/2"], {"a/1": 1, "b/2": 2}, attempts_per_rung=1, max_attempts=2)
    router.record_cycle(["b/2"])
    assert router.route(1, impl_exists=False, edit_files=0).plan == ["a/1", "b/2"]

    pinned = CycleRouter.pinned("a/1", 1, attempts=3)
    pinned.record_cycle(["a/1"])
    assert pinned.top_cycles == 0


# -- config -------------------------------------------------------------------------------


def _load(tmp_path, yaml_text):
    (tmp_path / ".ace").mkdir()
    (tmp_path / ".ace" / "config.yaml").write_text(yaml_text)
    return ProjectConfig.load(tmp_path)


def test_phase_models_load_and_green_is_the_ladder(tmp_path):
    config = _load(tmp_path, "phase_models:\n  red: [openrouter/qwen/q]\n"
                             "  green: [openrouter/m/small, openrouter/o/big]\ntop_rung_cycles: 2\n")

    assert config.phase_models["red"] == ["openrouter/qwen/q"]
    assert config.model_ladder == ["openrouter/m/small", "openrouter/o/big"]
    assert config.top_rung_cycles == 2


@pytest.mark.parametrize("yaml_text, match", [
    ("phase_models:\n  locate: [openrouter/a/b]\n", "not a phase ace tdd runs"),
    ("phase_models:\n  red: [nomodel]\n", "provider/model"),
    ("model_ladder: [openrouter/a/b]\nphase_models:\n  green: [openrouter/a/b]\n", "same setting"),
    ("top_rung_cycles: -1\n", "top_rung_cycles"),
    ("top_rung_cycles: true\n", "top_rung_cycles"),
])
def test_bad_phase_settings_are_refused_at_load(tmp_path, yaml_text, match):
    with pytest.raises(ValueError, match=match):
        _load(tmp_path, yaml_text)


# -- build_agent ---------------------------------------------------------------------------


@pytest.fixture
def config(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    return ProjectConfig(project_root=tmp_path, test_dir=tmp_path / "tests", src_dir=tmp_path / "src",
                         playbook_id="test-project", max_iterations=5)


def test_phase_ladders_reach_each_cycle_runner(config):
    config.model_ladder = ["openrouter/m/small", "openrouter/o/big"]
    config.phase_models = {"red": ["openrouter/qwen/q"], "refactor": ["openrouter/qwen/q", "openrouter/o/big"]}
    config.top_rung_cycles = 3

    handle = build_agent(config)

    kwargs = handle.runner._runner_kwargs
    assert kwargs["red_ladder"] == ["openrouter/qwen/q"]
    assert kwargs["refactor_ladder"] == ["openrouter/qwen/q", "openrouter/o/big"]
    assert kwargs["base_model"] == "openrouter/m/small"
    router = handle.runner._cycle_router
    assert router._top_rung_cycles == 3
    # one client per ref: "big" on GREEN's and REFACTOR's ladders is the same client
    assert kwargs["phase_clients"]["openrouter/o/big"] is router.clients["openrouter/o/big"]


def test_model_ref_pins_every_phase(config):
    config.phase_models = {"red": ["openrouter/qwen/q"]}

    handle = build_agent(config, model_ref="openrouter/o/big")

    assert "red_ladder" not in handle.runner._runner_kwargs


def test_trace_warnings_print_before_the_build(config, capsys, monkeypatch):
    config.model_ladder = ["openrouter/m/small", "openrouter/o/big"]
    config.cognitive_trace = True
    monkeypatch.setattr("acezero.interview.runner.saved_profiles", lambda: [
        {"model": "openrouter/m/small", "skills": {"trace_format": {"score": 0.0}}}])

    build_agent(config)

    assert "warning: openrouter/m/small: its interview scored 0.00 on trace_format" in capsys.readouterr().out
