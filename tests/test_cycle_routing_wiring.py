# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Per-cycle model routing glue (features/per_cycle_model_routing.feature,
"Hand-written after the build"): ProjectConfig's ladder, CycleRouter,
TDDCycleRunner attempt plans, IterativeTDDRunner and build_agent.

Hand-written: these modules import the audit schemas (sqlalchemy), which
ACE's sandbox lacks. Pod and audit doubles; no LLM or podman.
"""
import json
import sqlite3
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from acezero.agents.cycle_router import CycleRoute, CycleRouter, audit_stats_fn
from acezero.agents.iterative_tdd_runner import IterativeTDDRunner
from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.tdd_cycle_runner import TDDCycleRunner
from acezero.audit.schemas import AuditEventType
from acezero.cli.config import ProjectConfig
from acezero.cli.factory import build_agent

# -- doubles -------------------------------------------------------------------


class RoutedPod:
    """RED fails (as it should with no impl); GREEN passes only on the models
    in `passes_on`; every phase records the model it ran on."""

    def __init__(self, passes_on=(), *, green_error=None, red_passes=False):
        self.client = None
        self.calls: list[tuple[str, str]] = []
        self._passes_on = set(passes_on)
        self._green_error = green_error
        self._red_passes = red_passes

    def use_llm_client(self, client):
        self.client = client

    def run_red(self, spec):
        self.calls.append(("RED", self.client))
        if self._red_passes:
            return PhaseResult(passed=True, output="1 passed")
        return PhaseResult(passed=False, output="test fails: no impl")

    def run_green(self, spec, escalate=False):
        self.calls.append(("GREEN-escalated" if escalate else "GREEN", self.client))
        if self._green_error:
            return PhaseResult(passed=False, output="", error=self._green_error)
        if self.client in self._passes_on:
            return PhaseResult(passed=True, output="1 passed")
        return PhaseResult(passed=False, output="AssertionError")

    def run_refactor(self, spec):
        self.calls.append(("REFACTOR", self.client))
        return PhaseResult(passed=True, output="1 passed")

    def token_usage(self):
        return []


# Clients are plain strings here: RoutedPod only records which one it was given.
CLIENTS = {"a/1": "client-a", "b/2": "client-b"}


def _spec(tmp_path, cycle=1):
    return PodSpec(
        feature_requirement="add two numbers",
        test_file=tmp_path / "test_add.py",
        implementation_file=tmp_path / "add.py",
        cycle_number=cycle,
    )


def _cycle_completed(audit):
    (call,) = [c for c in audit.emit_simple.call_args_list
               if c.kwargs["event_type"] == AuditEventType.CYCLE_COMPLETED]
    return call.kwargs


def _runner(pod, plan, audit, **kw):
    return TDDCycleRunner(pod, audit_client=audit, attempt_plan=plan, plan_clients=CLIENTS,
                          model_id=plan[0], task_type="python/new", **kw)


# -- TDDCycleRunner with an attempt plan ----------------------------------------


def test_green_climbs_the_plan_and_the_passing_model_is_credited(tmp_path):
    pod, audit = RoutedPod(passes_on={"client-b"}), MagicMock()

    result = _runner(pod, ["a/1", "a/1", "b/2", "b/2"], audit).run(_spec(tmp_path))

    assert result.success
    assert pod.calls == [
        ("RED", "client-a"), ("GREEN", "client-a"), ("GREEN", "client-a"),
        ("GREEN", "client-b"), ("REFACTOR", "client-b"),
    ]
    event = _cycle_completed(audit)
    assert event["actor_id"] == "b/2"
    assert event["payload"]["attempt_models"] == ["a/1", "a/1", "b/2"]
    assert event["payload"]["green_passed"] is True
    assert event["payload"]["model"] == "b/2"
    assert event["payload"]["task_type"] == "python/new"
    assert event["payload"]["green_attempts"] == 3


def test_a_failed_plan_uses_every_attempt_and_no_escalation(tmp_path):
    pod, audit = RoutedPod(), MagicMock()

    result = _runner(pod, ["a/1", "b/2"], audit, escalation_llm_client=MagicMock(),
                     escalation_model_id="x/9").run(_spec(tmp_path))

    assert not result.success
    assert [phase for phase, _ in pod.calls] == ["RED", "GREEN", "GREEN"]
    payload = _cycle_completed(audit)["payload"]
    assert payload["attempt_models"] == ["a/1", "b/2"]
    assert payload["green_passed"] is False
    assert payload["model"] == "b/2"


def test_an_abort_stops_the_plan_at_once(tmp_path):
    pod, audit = RoutedPod(green_error="SecurityBreach: hash mismatch"), MagicMock()

    _runner(pod, ["a/1", "a/1", "b/2"], audit).run(_spec(tmp_path))

    assert [phase for phase, _ in pod.calls] == ["RED", "GREEN"]
    assert _cycle_completed(audit)["payload"]["attempt_models"] == ["a/1"]


def test_an_already_satisfied_cycle_is_credited_to_the_start_model(tmp_path):
    pod, audit = RoutedPod(red_passes=True), MagicMock()

    _runner(pod, ["b/2", "b/2"], audit).run(_spec(tmp_path))

    event = _cycle_completed(audit)
    assert event["actor_id"] == "b/2"
    assert event["payload"]["attempt_models"] == []
    assert event["payload"]["model"] is None


def test_without_a_plan_events_keep_todays_shape(tmp_path):
    pod, audit = RoutedPod(passes_on={None}), MagicMock()

    TDDCycleRunner(pod, audit_client=audit, model_id="m/1", task_type="python").run(_spec(tmp_path))

    event = _cycle_completed(audit)
    assert event["actor_id"] == "m/1"
    assert not {"attempt_models", "green_passed", "model"} & set(event["payload"])


def test_a_plan_model_without_a_client_is_refused():
    with pytest.raises(ValueError, match="c/3"):
        TDDCycleRunner(RoutedPod(), attempt_plan=["a/1", "c/3"], plan_clients=CLIENTS)


def test_learned_patterns_name_the_green_model(tmp_path):
    from types import SimpleNamespace

    from acezero.storage.schemas import CuratorOutput, DeltaBullet

    pod, audit = RoutedPod(passes_on={"client-b"}), MagicMock()
    bullet = DeltaBullet(section="strategies_and_hard_rules", content="Use pathlib.")
    reflector = MagicMock()
    reflector.reflect.return_value = SimpleNamespace(root_cause="", key_insight="", bullet_tags=[])
    curator = MagicMock()
    curator.curate.return_value = CuratorOutput(reasoning="", delta_bullets=[bullet])
    curator.apply_updates.return_value = ["ctx-1"]
    curator.playbook_manager.get_all_bullets.return_value = [
        SimpleNamespace(id="ctx-1", content=bullet.content, section=bullet.section)
    ]

    _runner(pod, ["a/1", "b/2"], audit, reflector=reflector, curator=curator).run(_spec(tmp_path))

    learned = [c.kwargs for c in audit.emit_simple.call_args_list
               if c.kwargs["event_type"] == AuditEventType.PATTERN_LEARNED]
    assert learned and all(e["payload"]["model"] == "b/2" and e["actor_id"] == "b/2" for e in learned)


# -- CycleRouter -----------------------------------------------------------------


def test_router_plans_from_history_prints_and_audits(capsys):
    audit = MagicMock()
    stats = {"python/edit": {"a/1": {"attempts": 8, "passes": 1}}}
    router = CycleRouter(["a/1", "b/2"], CLIENTS, stats_fn=lambda t: stats.get(t, {}),
                         audit_client=audit, playbook_id="pb")

    route = router.route(3, impl_exists=True, edit_files=0)

    assert route == CycleRoute("python/edit", ["b/2", "b/2"])
    assert "cycle 3 python/edit: b/2 (no history)" in capsys.readouterr().out
    call = audit.emit_simple.call_args.kwargs
    assert call["event_type"] == AuditEventType.ROUTING_DECISION
    assert call["playbook_id"] == "pb"
    assert call["payload"] == {"cycle": 3, "task_type": "python/edit", "model": "b/2",
                               "reason": "no history", "skipped": ["a/1"], "plan": ["b/2", "b/2"]}


def test_router_passes_its_limits_through():
    router = CycleRouter(["a/1", "b/2"], CLIENTS, attempts_per_rung=1, max_attempts=6,
                         min_samples=2, threshold=0.9,
                         stats_fn=lambda t: {"a/1": {"attempts": 2, "passes": 1}})

    assert router.route(1, impl_exists=False, edit_files=2) == CycleRoute("python/new/multi", ["b/2"])


def test_pinned_router_repeats_its_model_and_stays_quiet(capsys):
    audit = MagicMock()
    router = CycleRouter.pinned("m/1", "client-m", attempts=3)

    assert router.route(1, impl_exists=False, edit_files=0) == CycleRoute("python/new", ["m/1"] * 3)
    assert capsys.readouterr().out == ""
    audit.emit_simple.assert_not_called()


def test_router_refuses_a_ladder_model_without_a_client():
    with pytest.raises(ValueError, match="c/3"):
        CycleRouter(["a/1", "c/3"], CLIENTS)


def test_audit_stats_fn_reads_cycle_history(tmp_path):
    db = tmp_path / "audit.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE audit_events (id INTEGER PRIMARY KEY, event_type TEXT, actor_id TEXT, payload TEXT)")
    rows = [
        ("CYCLE_COMPLETED", "b/2", {"task_type": "python/edit", "attempt_models": ["a/1", "b/2"], "green_passed": True}),
        ("CYCLE_COMPLETED", "a/1", {"task_type": "python/new", "green_attempts": 1, "success": True}),
        ("PATTERN_LEARNED", "a/1", {"task_type": "python/edit"}),
    ]
    conn.executemany("INSERT INTO audit_events (event_type, actor_id, payload) VALUES (?, ?, ?)",
                     [(t, a, json.dumps(p)) for t, a, p in rows])
    conn.commit()
    conn.close()

    stats_fn = audit_stats_fn(db)

    assert stats_fn("python/edit") == {"a/1": {"attempts": 1, "passes": 0}, "b/2": {"attempts": 1, "passes": 1}}
    assert stats_fn("python/new") == {"a/1": {"attempts": 1, "passes": 1}}
    assert audit_stats_fn(tmp_path / "missing.db")("python/new") == {}


# -- IterativeTDDRunner ------------------------------------------------------------


def test_each_cycle_gets_its_own_route(tmp_path):
    router = MagicMock()
    router.clients = CLIENTS
    router.route.return_value = CycleRoute("python/edit/multi", ["b/2", "b/2"])
    (tmp_path / "add.py").write_text("x = 1\n")
    runner = IterativeTDDRunner(pod=RoutedPod(), planner=MagicMock(), cycle_router=router,
                                model_id="base/0", task_type="python")
    spec = _spec(tmp_path, cycle=4)
    spec.extra_target_files = [Path("a.py"), Path("b.py")]

    cycle_runner = runner._cycle_runner(spec)

    router.route.assert_called_once_with(4, impl_exists=True, edit_files=2)
    assert cycle_runner._attempt_plan == ["b/2", "b/2"]
    assert cycle_runner._task_type == "python/edit/multi"
    assert cycle_runner._model_id == "b/2"


def test_without_a_router_cycles_run_as_today(tmp_path):
    runner = IterativeTDDRunner(pod=RoutedPod(), planner=MagicMock(), model_id="base/0", task_type="python")

    cycle_runner = runner._cycle_runner(_spec(tmp_path))

    assert cycle_runner._attempt_plan == []
    assert cycle_runner._model_id == "base/0"


# -- ProjectConfig -----------------------------------------------------------------


def _load(tmp_path, yaml_text):
    (tmp_path / ".ace").mkdir()
    (tmp_path / ".ace" / "config.yaml").write_text(yaml_text)
    return ProjectConfig.load(tmp_path)


def test_ladder_settings_load_with_defaults(tmp_path):
    config = _load(tmp_path, "model_ladder: [openrouter/qwen/qwen3-coder, claude-cli/opus]\n")

    assert config.model_ladder == ["openrouter/qwen/qwen3-coder", "claude-cli/opus"]
    assert (config.ladder_attempts_per_rung, config.ladder_max_attempts,
            config.ladder_min_samples, config.ladder_threshold) == (2, 4, 5, 0.5)


def test_a_bad_ladder_is_refused_at_load(tmp_path):
    with pytest.raises(ValueError, match="model_ladder"):
        _load(tmp_path, "model_ladder: [openrouter/qwen/qwen3-coder, openrouter/qwen/qwen3-coder]\n")


# -- build_agent -------------------------------------------------------------------


@pytest.fixture
def config(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    return ProjectConfig(project_root=tmp_path, test_dir=tmp_path / "tests", src_dir=tmp_path / "src",
                         playbook_id="test-project", max_iterations=5)


def test_a_ladder_builds_a_router_over_one_client_per_rung(config):
    config.model_ladder = ["openrouter/qwen/qwen3-coder", "openrouter/anthropic/claude-opus-5.5"]

    handle = build_agent(config)

    router = handle.runner._cycle_router
    assert router.ladder == config.model_ladder
    assert set(router.clients) == set(config.model_ladder)
    assert handle.runner._pod._worker.llm_client is router.clients["openrouter/qwen/qwen3-coder"]
    assert handle.routing is None


def test_model_ref_pins_every_cycle(config):
    config.model_ladder = ["openrouter/qwen/qwen3-coder", "openrouter/anthropic/claude-opus-5.5"]

    handle = build_agent(config, model_ref="claude-cli/haiku")

    route = handle.runner._cycle_router.route(1, impl_exists=False, edit_files=0)
    assert route.plan == ["claude-cli/claude-cli:haiku"] * 3


def test_no_ladder_and_no_model_ref_means_no_router(config):
    assert build_agent(config).runner._cycle_router is None
