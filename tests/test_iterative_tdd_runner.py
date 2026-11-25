# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for IterativeTDDRunner's redundancy pre-check wiring.

Ported from AutonomousTDDAgent's redundancy_checker integration
(tests/test_tdd_agent_redundancy.py) -- the check now lives at the
IterativeTDDRunner level (where TestIncrement.test_name/description are
available) via an optional redundancy_checker constructor arg.
"""
from pathlib import Path

from acezero.agents.iterative_tdd_runner import IterativeTDDRunner
from acezero.agents.language_pod import PhaseResult, PodSpec, TokenUsage
from acezero.agents.redundancy_checker import RedundancyPreChecker


class _StubPod:
    def __init__(self):
        self.red_calls = []
        self.green_calls = []
        self.refactor_calls = []

    def run_red(self, spec: PodSpec) -> PhaseResult:
        self.red_calls.append(spec)
        return PhaseResult(passed=False, output="fails as expected")

    def run_green(self, spec: PodSpec) -> PhaseResult:
        self.green_calls.append(spec)
        return PhaseResult(passed=True, output="1 passed")

    def run_refactor(self, spec: PodSpec) -> PhaseResult:
        self.refactor_calls.append(spec)
        return PhaseResult(passed=True, output="1 passed")

    def token_usage(self) -> list[TokenUsage]:
        return []


class _StubIncrement:
    def __init__(self, test_name, description, test_file, impl_file):
        self.test_name = test_name
        self.description = description
        self.test_file = test_file
        self.implementation_file = impl_file
        self.dependencies = []
        self.scenario_context = None


class _StubPlanner:
    """Feeds a fixed sequence of increments, then COMPLETE."""

    def __init__(self, increments):
        from acezero.agents.incremental_planner import COMPLETE
        self._increments = list(increments)
        self._complete = COMPLETE
        self.recorded = []

    def next_increment(self, requirement, cycle_number, gherkin_context=None, gherkin_scenarios=None):
        if self._increments:
            return self._increments.pop(0)
        return self._complete

    def record_test_written(self, **kwargs):
        self.recorded.append(kwargs)


def _write_existing_test(test_file: Path, name: str):
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text(f"def {name}():\n    assert add(1, 2) == 3\n")


class TestRedundancyPreCheck:
    def test_no_redundancy_checker_runs_every_increment(self, tmp_path):
        test_file = tmp_path / "test_add.py"
        pod = _StubPod()
        planner = _StubPlanner([
            _StubIncrement("test_add_returns_sum", "adds two numbers", test_file, tmp_path / "add.py"),
        ])
        runner = IterativeTDDRunner(pod, planner)  # redundancy_checker=None
        result = runner.run(requirement="calculator")

        assert len(pod.red_calls) == 1
        assert len(result.cycles) == 1

    def test_redundant_increment_is_skipped_without_running_pod(self, tmp_path):
        test_file = tmp_path / "test_add.py"
        _write_existing_test(test_file, "test_add_returns_sum")

        pod = _StubPod()
        planner = _StubPlanner([
            # Exact name match against the existing test -> redundant
            _StubIncrement("test_add_returns_sum", "adds two numbers", test_file, tmp_path / "add.py"),
        ])
        runner = IterativeTDDRunner(pod, planner, redundancy_checker=RedundancyPreChecker())
        result = runner.run(requirement="calculator")

        assert len(pod.red_calls) == 0   # never pulsed into the sandbox
        assert len(pod.green_calls) == 0
        assert len(result.cycles) == 1
        assert result.cycles[0].success is True   # skip counts as a completed cycle

    def test_non_redundant_increment_still_runs(self, tmp_path):
        test_file = tmp_path / "test_add.py"
        _write_existing_test(test_file, "test_add_returns_sum")

        pod = _StubPod()
        planner = _StubPlanner([
            _StubIncrement("test_add_negative_numbers", "handles negative edge case", test_file, tmp_path / "add.py"),
        ])
        runner = IterativeTDDRunner(pod, planner, redundancy_checker=RedundancyPreChecker())
        result = runner.run(requirement="calculator")

        assert len(pod.red_calls) == 1
        assert result.cycles[0].success is True

    def test_redundancy_check_runs_before_test_is_written_to_the_file(self, tmp_path):
        # No file on disk yet at all -> nothing to be redundant against.
        test_file = tmp_path / "test_add.py"
        pod = _StubPod()
        planner = _StubPlanner([
            _StubIncrement("test_add_returns_sum", "adds two numbers", test_file, tmp_path / "add.py"),
        ])
        runner = IterativeTDDRunner(pod, planner, redundancy_checker=RedundancyPreChecker())
        result = runner.run(requirement="calculator")

        assert len(pod.red_calls) == 1
        assert result.cycles[0].success is True

    def test_gherkin_driven_mode_also_pre_checks(self, tmp_path):
        test_file = tmp_path / "test_login.py"
        _write_existing_test(test_file, "test_login_ok")
        pod = _StubPod()

        class _ScenarioStubPlanner:
            def __init__(self):
                self._test_dir = tmp_path
                self._src_dir = tmp_path

            def next_increment_for_scenario(self, **kwargs):
                return _StubIncrement("test_login_ok", "login works", test_file, tmp_path / "login.py")

            def record_test_written(self, **kwargs):
                pass

        runner = IterativeTDDRunner(pod, _ScenarioStubPlanner(), redundancy_checker=RedundancyPreChecker())
        result = runner.run(
            requirement="user login",
            gherkin_context="Feature: login",
            gherkin_scenarios=[{"name": "ok"}],
            test_file=test_file,
            impl_file=tmp_path / "login.py",
        )

        assert len(pod.red_calls) == 0
        assert result.cycles[0].success is True


class TestDependencyContextForwarding:
    """#76: the iterative path previously gave WorkerAgent no dependency-API
    information in its prompts at all. ProjectBuilder renders it once per
    module and passes it into run(); it must reach every cycle's PodSpec,
    the same way gherkin_context already does."""

    def test_gherkin_driven_mode_threads_it_into_every_pod_call(self, tmp_path):
        test_file = tmp_path / "test_login.py"

        class _ScenarioStubPlanner:
            def next_increment_for_scenario(self, **kwargs):
                return _StubIncrement("test_login_ok", "login works", test_file, tmp_path / "login.py")

            def record_test_written(self, **kwargs):
                pass

        pod = _StubPod()
        runner = IterativeTDDRunner(pod, _ScenarioStubPlanner())
        runner.run(
            requirement="user login",
            gherkin_context="Feature: login",
            gherkin_scenarios=[{"name": "ok"}],
            test_file=test_file,
            impl_file=tmp_path / "login.py",
            dependency_context="DiscoveryTree.attach(parent_id: str) -> DiscoveryTree",
        )

        assert pod.red_calls[0].dependency_context == "DiscoveryTree.attach(parent_id: str) -> DiscoveryTree"
        assert pod.green_calls[0].dependency_context == "DiscoveryTree.attach(parent_id: str) -> DiscoveryTree"

    def test_planner_driven_mode_threads_it_into_every_pod_call(self, tmp_path):
        test_file = tmp_path / "test_add.py"
        pod = _StubPod()
        planner = _StubPlanner([
            _StubIncrement("test_add_returns_sum", "adds two numbers", test_file, tmp_path / "add.py"),
        ])
        runner = IterativeTDDRunner(pod, planner)
        runner.run(requirement="calculator", dependency_context="Adder.add(a: int, b: int) -> int")

        assert pod.red_calls[0].dependency_context == "Adder.add(a: int, b: int) -> int"
        assert pod.green_calls[0].dependency_context == "Adder.add(a: int, b: int) -> int"

    def test_defaults_to_none(self, tmp_path):
        test_file = tmp_path / "test_add.py"
        pod = _StubPod()
        planner = _StubPlanner([
            _StubIncrement("test_add_returns_sum", "adds two numbers", test_file, tmp_path / "add.py"),
        ])
        runner = IterativeTDDRunner(pod, planner)
        runner.run(requirement="calculator")

        assert pod.red_calls[0].dependency_context is None


class TestEscalationForwarding:
    """Repair-ceiling escalation (#40, extended to this path): the two new
    constructor params must reach the TDDCycleRunner instances this class
    builds internally via self._runner_kwargs."""

    def test_defaults_to_no_escalation(self):
        runner = IterativeTDDRunner(pod=_StubPod(), planner=_StubPlanner([]))
        assert runner._runner_kwargs["escalation_llm_client"] is None
        assert runner._runner_kwargs["escalation_model_id"] is None

    def test_forwards_escalation_params_into_runner_kwargs(self):
        sentinel_client = object()
        runner = IterativeTDDRunner(
            pod=_StubPod(), planner=_StubPlanner([]),
            escalation_llm_client=sentinel_client, escalation_model_id="stronger-model",
        )
        assert runner._runner_kwargs["escalation_llm_client"] is sentinel_client
        assert runner._runner_kwargs["escalation_model_id"] == "stronger-model"


class TestExtraTargetFiles:
    """#64 via `ace tdd --edit`: extra_target_files reach PodSpec only once
    the feature's own implementation file exists, since multi-file GREEN
    only patches existing files (no whole-file fallback)."""

    def _run(self, tmp_path, impl_exists, extras):
        test_file = tmp_path / "test_login.py"
        impl_file = tmp_path / "login.py"
        if impl_exists:
            impl_file.write_text("def login(): ...\n")

        class _ScenarioStubPlanner:
            def next_increment_for_scenario(self, **kwargs):
                return _StubIncrement("test_login_ok", "login works", test_file, impl_file)

            def record_test_written(self, **kwargs):
                pass

        pod = _StubPod()
        IterativeTDDRunner(pod, _ScenarioStubPlanner(), extra_target_files=extras).run(
            requirement="user login",
            gherkin_context="Feature: login",
            gherkin_scenarios=[{"name": "ok"}],
            test_file=test_file,
            impl_file=impl_file,
        )
        return pod

    def test_attached_once_impl_exists(self, tmp_path):
        extra = tmp_path / "session.py"
        pod = self._run(tmp_path, impl_exists=True, extras=[extra])
        assert pod.green_calls[0].extra_target_files == [extra]

    def test_withheld_while_impl_does_not_exist_yet(self, tmp_path):
        pod = self._run(tmp_path, impl_exists=False, extras=[tmp_path / "session.py"])
        assert pod.green_calls[0].extra_target_files == []

    def test_default_is_empty(self, tmp_path):
        pod = self._run(tmp_path, impl_exists=True, extras=None)
        assert pod.green_calls[0].extra_target_files == []


class TestGherkinModeSkipsOnlyCertainDuplicates:
    """#87: in Gherkin mode a scenario is a behavior the author asked for.
    The checker's word-overlap guess ("add" + one shared subject word, 80%)
    once skipped a real scenario and dropped its behavior from the build."""

    def _planner(self, tmp_path, test_file, names):
        names = list(names)

        class _ScenarioStubPlanner:
            calls = 0

            def next_increment_for_scenario(self, **kwargs):
                _ScenarioStubPlanner.calls += 1
                return _StubIncrement(names.pop(0), "adds a discount to the cart", test_file, tmp_path / "cart.py")

            def record_test_written(self, **kwargs):
                pass

        return _ScenarioStubPlanner()

    def test_word_overlap_guess_does_not_skip_a_gherkin_scenario(self, tmp_path):
        test_file = tmp_path / "test_cart.py"
        _write_existing_test(test_file, "test_add_item_to_cart")
        proposed = "test_add_discount_to_cart"
        from acezero.agents.redundancy_checker import ProposedTest, existing_tests_from_file
        guess = RedundancyPreChecker().check(
            existing_tests_from_file(test_file), ProposedTest(proposed, "adds a discount to the cart"),
        )
        assert guess.is_redundant and guess.confidence < 1.0  # the #87 false positive

        pod = _StubPod()
        runner = IterativeTDDRunner(
            pod, self._planner(tmp_path, test_file, [proposed]), redundancy_checker=RedundancyPreChecker(),
        )
        runner.run(
            requirement="cart", gherkin_context="Feature: cart",
            gherkin_scenarios=[{"name": "discount", "steps": ["When a discount is added"]}],
            test_file=test_file, impl_file=tmp_path / "cart.py",
        )

        assert len(pod.red_calls) == 1

    def test_scenario_repeating_earlier_steps_is_skipped_before_planning(self, tmp_path):
        test_file = tmp_path / "test_cart.py"
        pod = _StubPod()
        planner = self._planner(tmp_path, test_file, ["test_one", "test_two"])
        runner = IterativeTDDRunner(pod, planner, redundancy_checker=RedundancyPreChecker())

        result = runner.run(
            requirement="cart", gherkin_context="Feature: cart",
            gherkin_scenarios=[
                {"name": "first", "steps": ["Given a cart", "When  an item is added", "Then it has 1 item"]},
                {"name": "copy", "steps": ["And a cart", "When an item is ADDED", "Then it has 1 item"]},
            ],
            test_file=test_file, impl_file=tmp_path / "cart.py",
        )

        assert len(pod.red_calls) == 1
        assert type(planner).calls == 1
        assert result.cycles[1].success is True
        assert "same steps as scenario 'first'" in result.cycles[1].red_result.output

    def test_planner_mode_keeps_the_word_overlap_heuristic(self, tmp_path):
        test_file = tmp_path / "test_cart.py"
        _write_existing_test(test_file, "test_add_item_to_cart")
        pod = _StubPod()
        planner = _StubPlanner([
            _StubIncrement("test_add_discount_to_cart", "adds a discount to the cart", test_file, tmp_path / "cart.py"),
        ])

        IterativeTDDRunner(pod, planner, redundancy_checker=RedundancyPreChecker()).run(requirement="cart")

        assert len(pod.red_calls) == 0


class TestScenarioNameForwarding:
    """#79: CYCLE_COMPLETED's test_id must be stable across reruns. In
    Gherkin mode feature_requirement is the planner's LLM-written increment
    description, which changes every run; the scenario name does not."""

    def test_gherkin_driven_mode_sets_the_scenario_name(self, tmp_path):
        test_file = tmp_path / "test_login.py"

        class _ScenarioStubPlanner:
            def next_increment_for_scenario(self, **kwargs):
                return _StubIncrement("test_login_ok", "LLM-worded description", test_file, tmp_path / "login.py")

            def record_test_written(self, **kwargs):
                pass

        pod = _StubPod()
        IterativeTDDRunner(pod, _ScenarioStubPlanner()).run(
            requirement="user login",
            gherkin_context="Feature: login",
            gherkin_scenarios=[{"name": "Valid credentials log in"}],
            test_file=test_file,
            impl_file=tmp_path / "login.py",
        )

        assert pod.red_calls[0].scenario_name == "Valid credentials log in"

    def test_planner_driven_mode_leaves_it_unset(self, tmp_path):
        test_file = tmp_path / "test_add.py"
        pod = _StubPod()
        planner = _StubPlanner([
            _StubIncrement("test_add_returns_sum", "adds two numbers", test_file, tmp_path / "add.py"),
        ])
        IterativeTDDRunner(pod, planner).run(requirement="calculator")

        assert pod.red_calls[0].scenario_name is None
