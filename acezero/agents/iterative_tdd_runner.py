# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""
IterativeTDDRunner — Kent Beck-style RED→GREEN→REFACTOR loop.

Two execution modes:

  Gherkin-driven  (when gherkin_scenarios is supplied):
    Iterates one scenario per cycle in declaration order. File paths are
    pinned from the first planning call so all scenarios write into the
    same test / impl files.

  Planner-driven  (plain requirement string, no scenarios):
    IncrementalPlanner freely chooses the next test increment each cycle
    until it returns COMPLETE or max_iterations is reached.
"""
import logging
import time
from collections.abc import Collection
from dataclasses import dataclass, field
from pathlib import Path

from acezero.agents.incremental_planner import COMPLETE, IncrementalPlanner, TestIncrement
from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.redundancy_checker import ProposedTest, existing_tests_from_file
from acezero.agents.tdd_cycle_runner import CycleResult, TDDCycleRunner

logger = logging.getLogger(__name__)


@dataclass
class IterativeResult:
    """Outcome of a full iterative TDD session."""

    cycles: list[CycleResult] = field(default_factory=list)
    complete: bool = False
    iterations: int = 0
    # Gherkin-driven mode only: scenario name -> whether that scenario's
    # cycle succeeded, in file order. Planner errors are recorded as False.
    scenario_outcomes: dict[str, bool] = field(default_factory=dict)
    pre_build_error: str | None = None

    @property
    def success(self) -> bool:
        return self.complete and all(c.success for c in self.cycles)


class IterativeTDDRunner:
    """
    Iterative TDD loop: plan → RED → GREEN → REFACTOR → repeat.

    When gherkin_scenarios is supplied, each scenario becomes exactly one
    cycle (Gherkin-driven mode). Otherwise, IncrementalPlanner chooses the
    next test each cycle until COMPLETE (planner-driven mode).
    """

    def __init__(
        self,
        pod,
        planner: IncrementalPlanner,
        max_iterations: int = 10,
        max_green_attempts: int = 3,
        experiment_logger=None,
        playbook_id: str = "default",
        reflector=None,
        curator=None,
        audit_client=None,
        redundancy_checker=None,
        max_red_attempts: int = 2,
        team_id: str | None = None,
        model_id: str | None = None,
        task_type: str | None = None,
        escalation_llm_client=None,
        escalation_model_id: str | None = None,
        extra_target_files: list[Path] | None = None,
        learn_gate=None,
        tag_retrieved_bullets: bool = False,
        cycle_router=None,
        progress=None,
        phase_routing: dict | None = None,
    ) -> None:
        self._pod = pod
        # Optional progress hook (features/cycle_progress.feature): an object
        # with started(position, total, name) and finished(outcome, *,
        # seconds, cycle=None, detail=None), told as each cycle starts and
        # ends. `ace tdd` prints with it; None reports nothing.
        self.progress = progress
        # Optional build event log (features/cycle_events.feature):
        # set by the caller, as progress is, and handed to every cycle's
        # TDDCycleRunner. `ace tdd` sets an acezero.ui.build_events
        # BuildEventLog; None records nothing.
        self.event_log = None
        self._planner = planner
        # Optional acezero.agents.cycle_router.CycleRouter: when set, each cycle
        # gets its own task type and GREEN attempt plan (per-cycle model
        # routing); None keeps one model for the whole build.
        self._cycle_router = cycle_router
        self._extra_target_files = list(extra_target_files or [])
        self._max_iterations = max_iterations
        self._redundancy_checker = redundancy_checker
        self._runner_kwargs = {
            "max_green_attempts": max_green_attempts,
            "experiment_logger": experiment_logger,
            "playbook_id": playbook_id,
            "reflector": reflector,
            "curator": curator,
            "audit_client": audit_client,
            "max_red_attempts": max_red_attempts,
            "team_id": team_id,
            "model_id": model_id,
            "task_type": task_type,
            "escalation_llm_client": escalation_llm_client,
            "escalation_model_id": escalation_model_id,
            "learn_gate": learn_gate,
            "tag_retrieved_bullets": tag_retrieved_bullets,
            # features/phase_routing.feature: red_ladder, refactor_ladder,
            # phase_clients and base_model, when the config gives RED or
            # REFACTOR their own models.
            **(phase_routing or {}),
        }

    def _extras_for(self, impl_file: Path) -> list[Path]:
        """extra_target_files for this cycle's PodSpec (`ace tdd --edit`).

        Withheld until impl_file exists: multi-file GREEN only patches
        existing files and has no whole-file fallback, so a feature's first
        cycle still creates its own module through the single-file path,
        and the coordinated edits start from the cycle after.
        """
        if not self._extra_target_files or not impl_file.exists():
            return []
        return list(self._extra_target_files)

    def recheck(self, test_file: Path, impl_file: Path) -> PhaseResult | None:
        """Recheck the supplied files through the pod, if it supports rechecking."""
        recheck = getattr(self._pod, "recheck", None)
        if not callable(recheck):
            return None
        spec = PodSpec(
            feature_requirement="",
            test_file=test_file,
            implementation_file=impl_file,
            cycle_number=0,
            extra_target_files=self._extras_for(impl_file),
        )
        return recheck(spec)

    def _record_route(self, result) -> None:
        """Tell the router which models this cycle's GREEN used, so it can
        count the cycles that reached its top rung (top_rung_cycles)."""
        record = getattr(self._cycle_router, "record_cycle", None)
        if record is not None:
            record(getattr(result, "attempt_models", None) or [])

    def _cycle_runner(self, spec: PodSpec) -> TDDCycleRunner:
        """This cycle's TDDCycleRunner, with its route when routing is on."""
        runner_kwargs = {**self._runner_kwargs, "event_log": self.event_log}
        if self._cycle_router is None:
            return TDDCycleRunner(self._pod, **runner_kwargs)

        route = self._cycle_router.route(
            spec.cycle_number,
            impl_exists=spec.implementation_file.exists(),
            edit_files=len(spec.extra_target_files),
        )
        runner_kwargs.update(
            task_type=route.task_type,
            model_id=route.plan[0],
            attempt_plan=route.plan,
            plan_clients=self._cycle_router.clients,
        )
        return TDDCycleRunner(self._pod, **runner_kwargs)

    def _emit_test_planned(self, increment, scenario: str, cycle: int) -> None:
        """Log what the planner asked RED for, so a test for the wrong scenario
        can be traced (features/red_one_scenario.feature)."""
        if self.event_log is None:
            return
        try:
            self.event_log.emit(
                "test_planned", scenario=scenario, cycle=cycle,
                data={"test_name": increment.test_name, "description": increment.description},
            )
        except Exception as exc:  # noqa: BLE001 -- the log never breaks a build
            logger.warning("IterativeTDDRunner: could not emit the planned test — %s", exc)

    def _emit_guard_selection(self) -> None:
        """Emit the pod's optional pre-build guard selection, if available."""
        guard_selection = getattr(self._pod, "last_guard_selection", None)
        if self.event_log is None or not isinstance(guard_selection, dict):
            return
        try:
            self.event_log.emit("guard_selection", data=dict(guard_selection))
        except Exception as exc:
            logger.warning("IterativeTDDRunner: could not emit guard selection — %s", exc)

    def _progress_started(self, position: int, total: int | None, name: str) -> float:
        """Report a cycle's start; return the clock reading to time it by."""
        if self.progress is not None:
            self.progress.started(position, total, name)
        return time.monotonic()

    def _progress_finished(
        self, started_at: float, outcome: str, *,
        cycle: CycleResult | None = None, detail: str | None = None,
    ) -> None:
        if self.progress is not None:
            self.progress.finished(
                outcome, seconds=time.monotonic() - started_at, cycle=cycle, detail=detail,
            )

    def _progress_cycle(self, started_at: float, result: CycleResult, *, skipped: bool = False) -> None:
        """Report how a cycle that produced a CycleResult ended."""
        if skipped:
            self._progress_finished(started_at, "skipped", cycle=result, detail=result.red_result.output)
        elif result.already_satisfied:
            self._progress_finished(started_at, "already satisfied", cycle=result)
        elif result.success:
            self._progress_finished(started_at, "passed", cycle=result)
        else:
            self._progress_finished(started_at, "failed", cycle=result, detail=_failure_detail(result))

    def _redundancy_skip(
        self, increment: TestIncrement, test_file: Path, *, exact_only: bool = False,
    ) -> CycleResult | None:
        """Pre-check `increment` against tests already in test_file.

        Returns a skipped CycleResult (no RED/GREEN/REFACTOR run, nothing
        pulsed into the sandbox) if it's redundant, else None.

        exact_only (Gherkin mode): skip only on a certain duplicate (an
        existing test of the same name, confidence 1.0). Each scenario is a
        behavior the author asked for; the checker's word-overlap guesses
        run on LLM-chosen names and fixture identifiers, and a wrong skip
        silently drops that behavior from the build.
        """
        if self._redundancy_checker is None:
            return None
        existing = existing_tests_from_file(test_file)
        proposed = ProposedTest(name=increment.test_name, description=increment.description)
        verdict = self._redundancy_checker.check(existing, proposed)
        if not verdict.is_redundant or (exact_only and verdict.confidence < 1.0):
            return None
        logger.info(
            "IterativeTDDRunner: skipping redundant test %r (confidence %.0f%%) — %s",
            increment.test_name, verdict.confidence * 100, verdict.reason,
        )
        return _skipped_cycle(increment.description, f"Pre-check: {verdict.reason}")

    def run_from_feature(
        self, feature_path: "Path | str", only_scenarios: Collection[str] | None = None,
    ) -> IterativeResult:
        """Parse a Gherkin .feature file and run in Gherkin-driven mode.

        File paths are derived from the feature file stem so all scenarios
        write into the same consistently-named test / impl files.
        """
        from pathlib import Path as _Path

        from acezero.agents.gherkin_feature_bridge import GherkinFeatureBridge
        feature_path = _Path(feature_path)
        spec = GherkinFeatureBridge.parse(feature_path)
        stem = feature_path.stem
        return self.run(
            requirement=spec.as_requirement(),
            gherkin_context=feature_path.read_text(encoding="utf-8"),
            gherkin_scenarios=spec.scenarios,
            test_file=self._planner._test_dir / f"test_{stem}.py",
            impl_file=self._planner._src_dir / f"{stem}.py",
            only_scenarios=only_scenarios,
        )

    def run(
        self,
        requirement: str,
        gherkin_context: str | None = None,
        gherkin_scenarios=None,
        test_file: "Path | None" = None,
        impl_file: "Path | None" = None,
        dependency_context: str | None = None,
        only_scenarios: Collection[str] | None = None,
        caller_modules: Collection[str] = (),
    ) -> IterativeResult:
        if gherkin_scenarios:
            return self._run_gherkin_driven(
                requirement, gherkin_context, gherkin_scenarios,
                test_file=test_file, impl_file=impl_file,
                dependency_context=dependency_context,
                only_scenarios=only_scenarios,
                caller_modules=caller_modules,
            )
        return self._run_planner_driven(
            requirement, gherkin_context, gherkin_scenarios,
            dependency_context=dependency_context,
            caller_modules=caller_modules,
        )

    # ------------------------------------------------------------------
    # Gherkin-driven: one scenario per cycle
    # ------------------------------------------------------------------

    def _run_gherkin_driven(
        self,
        requirement: str,
        gherkin_context: str,
        gherkin_scenarios,
        *,
        test_file: "Path | None" = None,
        impl_file: "Path | None" = None,
        dependency_context: str | None = None,
        only_scenarios: Collection[str] | None = None,
        caller_modules: Collection[str] = (),
    ) -> IterativeResult:
        results: list[CycleResult] = []
        scenario_outcomes: dict[str, bool] = {}
        selected_names = _validated_selection(gherkin_scenarios, only_scenarios)
        selected_count = 0
        # Pre-pin paths when supplied (e.g. derived from feature file name in
        # run_from_feature). If not supplied, pin from the first planning call.
        pinned_test_file: Path | None = test_file
        pinned_impl_file: Path | None = impl_file

        if pinned_test_file is not None and pinned_impl_file is not None:
            pre_build_check = getattr(self._pod, "pre_build_check", None)
            if callable(pre_build_check):
                pre_build_spec = PodSpec(
                    feature_requirement=requirement,
                    test_file=pinned_test_file,
                    implementation_file=pinned_impl_file,
                    cycle_number=0,
                    extra_target_files=self._extras_for(pinned_impl_file),
                )
                pre_build_result = pre_build_check(pre_build_spec)
                self._emit_guard_selection()
                report_pre_build = getattr(self.progress, "pre_build", None)
                if callable(report_pre_build):
                    report_pre_build(pre_build_result)
                if not pre_build_result.passed:
                    failed_outcomes = {
                        _scenario_name(selected, position): False
                        for position, selected in enumerate(gherkin_scenarios, 1)
                        if selected_names is None
                        or _scenario_name(selected, position) in selected_names
                    }
                    return IterativeResult(
                        cycles=[],
                        complete=False,
                        iterations=0,
                        scenario_outcomes=failed_outcomes,
                        pre_build_error=pre_build_result.error,
                    )

        # a scenario is redundant only if its own steps repeat an
        # earlier scenario's -- decided from the .feature file, not from
        # generated test names.
        seen_steps: dict[tuple[str, ...], str] = {}
        total = len(gherkin_scenarios) if selected_names is None else len(selected_names)
        for i, scenario in enumerate(gherkin_scenarios, 1):
            sname = _scenario_name(scenario, i)
            # Filter inside the loop so cycle numbers keep the scenario's
            # position in the original feature file.
            if selected_names is not None and sname not in selected_names:
                continue
            selected_count += 1
            logger.info("IterativeTDDRunner [gherkin]: cycle %d — %s", i, sname)
            started_at = self._progress_started(selected_count, total, sname)

            steps = _normalized_steps(scenario)
            if steps and steps in seen_steps:
                logger.info(
                    "IterativeTDDRunner: skipping scenario %r — same steps as %r",
                    sname, seen_steps[steps],
                )
                skipped = _skipped_cycle(sname, f"Pre-check: same steps as scenario {seen_steps[steps]!r}")
                results.append(skipped)
                scenario_outcomes[sname] = True
                self._progress_cycle(started_at, skipped, skipped=True)
                continue
            if steps:
                seen_steps[steps] = sname

            try:
                increment = self._planner.next_increment_for_scenario(
                    requirement=requirement,
                    cycle_number=i,
                    scenario=scenario,
                    gherkin_context=gherkin_context,
                    test_file=pinned_test_file,
                    impl_file=pinned_impl_file,
                )
            except Exception as exc:
                logger.warning("IterativeTDDRunner: planner error on scenario %d — %s", i, exc)
                increment = None

            if increment is None:
                logger.warning("IterativeTDDRunner: parse error for scenario %d, skipping", i)
                scenario_outcomes[sname] = False
                self._progress_finished(
                    started_at, "failed", detail="could not plan a test for this scenario",
                )
                continue

            # Pin file paths from first planning call when not pre-supplied
            if pinned_test_file is None:
                pinned_test_file = increment.test_file
                pinned_impl_file = increment.implementation_file

            self._emit_test_planned(increment, sname, i)
            skip_result = self._redundancy_skip(increment, increment.test_file, exact_only=True)
            if skip_result is not None:
                results.append(skip_result)
                scenario_outcomes[sname] = True
                self._progress_cycle(started_at, skip_result, skipped=True)
                continue

            spec = PodSpec(
                feature_requirement=increment.description,
                test_file=increment.test_file,
                implementation_file=increment.implementation_file,
                cycle_number=i,
                scenario_name=sname,
                gherkin_context=gherkin_context,
                dependency_context=dependency_context,
                caller_modules=list(caller_modules),
                extra_target_files=self._extras_for(increment.implementation_file),
            )

            runner = self._cycle_runner(spec)
            result = runner.run(spec)
            self._record_route(result)
            results.append(result)
            scenario_outcomes[sname] = bool(result.success)
            self._progress_cycle(started_at, result)

            if result.red_result.passed is False and result.green_result.passed:
                if spec.test_file.exists():
                    self._planner.record_test_written(
                        test_file=spec.test_file,
                        test_name=increment.test_name,
                        test_code=spec.test_file.read_text(),
                        cycle_number=i,
                    )

            if not result.success:
                logger.warning("IterativeTDDRunner: scenario %d failed — %s", i, result.error)

        complete = len(results) == selected_count and all(r.success for r in results)
        return IterativeResult(
            cycles=results, complete=complete, iterations=selected_count,
            scenario_outcomes=scenario_outcomes,
            pre_build_error=None,
        )

    # ------------------------------------------------------------------
    # Planner-driven: free-choice increments until COMPLETE
    # ------------------------------------------------------------------

    def _run_planner_driven(
        self,
        requirement: str,
        gherkin_context: str | None,
        gherkin_scenarios,
        *,
        dependency_context: str | None = None,
        caller_modules: Collection[str] = (),
    ) -> IterativeResult:
        results: list[CycleResult] = []
        cycle_number = 1

        while cycle_number <= self._max_iterations:
            logger.info("IterativeTDDRunner: cycle %d — planning next increment", cycle_number)

            increment = self._planner.next_increment(
                requirement,
                cycle_number,
                gherkin_context=gherkin_context,
                gherkin_scenarios=gherkin_scenarios,
            )

            if increment is COMPLETE:
                logger.info("IterativeTDDRunner: planner says COMPLETE after %d cycles", cycle_number - 1)
                return IterativeResult(cycles=results, complete=True, iterations=cycle_number - 1)

            if increment is None:
                logger.warning("IterativeTDDRunner: parse error on cycle %d, skipping", cycle_number)
                cycle_number += 1
                continue

            # The planner names the cycle, so its start is reported once planned.
            started_at = self._progress_started(cycle_number, None, increment.description)
            skip_result = self._redundancy_skip(increment, increment.test_file)
            if skip_result is not None:
                results.append(skip_result)
                self._progress_cycle(started_at, skip_result, skipped=True)
                cycle_number += 1
                continue

            spec = PodSpec(
                feature_requirement=increment.description,
                test_file=increment.test_file,
                implementation_file=increment.implementation_file,
                cycle_number=cycle_number,
                gherkin_context=gherkin_context,
                dependency_context=dependency_context,
                caller_modules=list(caller_modules),
                extra_target_files=self._extras_for(increment.implementation_file),
            )

            runner = self._cycle_runner(spec)
            result = runner.run(spec)
            self._record_route(result)
            results.append(result)
            self._progress_cycle(started_at, result)

            if result.red_result.passed is False and result.green_result.passed:
                if spec.test_file.exists():
                    self._planner.record_test_written(
                        test_file=spec.test_file,
                        test_name=increment.test_name,
                        test_code=spec.test_file.read_text(),
                        cycle_number=cycle_number,
                    )

            if not result.success:
                logger.warning("IterativeTDDRunner: cycle %d failed — %s", cycle_number, result.error)

            cycle_number += 1

        logger.warning("IterativeTDDRunner: reached max_iterations (%d)", self._max_iterations)
        return IterativeResult(cycles=results, complete=False, iterations=self._max_iterations)


_STEP_KEYWORDS = ("given ", "when ", "then ", "and ", "but ", "* ")


def _scenario_name(scenario, position: int) -> str:
    """A scenario's name, from a ScenarioSpec or a {"name": ...} dict.

    Falls back to "scenario_<position>" (1-based) when a dict has no name.
    """
    if hasattr(scenario, "name"):
        return scenario.name
    return scenario.get("name", f"scenario_{position}")


def _validated_selection(gherkin_scenarios, only_scenarios: Collection[str] | None) -> set[str] | None:
    """The set of scenario names to run, or None to run them all.

    Raises ValueError, before any cycle runs, if only_scenarios names a
    scenario that isn't in gherkin_scenarios; the message lists both the
    unknown names and every available scenario name.
    """
    if only_scenarios is None:
        return None
    selected_names = set(only_scenarios)
    all_names = [_scenario_name(s, idx) for idx, s in enumerate(gherkin_scenarios, 1)]
    unknown = sorted(selected_names - set(all_names))
    if unknown:
        raise ValueError(
            f"Unknown scenario name(s): {', '.join(repr(n) for n in unknown)}. "
            f"Available scenarios: {', '.join(repr(n) for n in all_names)}"
        )
    return selected_names


def _normalized_steps(scenario) -> tuple[str, ...]:
    """A scenario's steps with the Given/When/Then/And/But keyword dropped,
    lowercased and whitespace-collapsed, so "And x" and "Given x" compare
    equal. Accepts a ScenarioSpec or a {"steps": [...]} dict."""
    raw = scenario.steps if hasattr(scenario, "steps") else scenario.get("steps", [])
    steps = []
    for step in raw or []:
        text = " ".join(str(step).split()).lower()
        for keyword in _STEP_KEYWORDS:
            if text.startswith(keyword):
                text = text[len(keyword):]
                break
        steps.append(text)
    return tuple(steps)


def _skipped_cycle(requirement: str, reason: str) -> CycleResult:
    """A CycleResult for a cycle skipped before RED (nothing was run)."""
    skip_result = PhaseResult(passed=True, output=reason)
    return CycleResult(
        success=True,
        feature_requirement=requirement,
        red_result=skip_result,
        green_result=skip_result,
        refactor_result=None,
        green_attempts=0,
        token_usage=[],
    )


def _failure_detail(result: CycleResult) -> str | None:
    """A failed cycle's reason for progress: its error, with the last GREEN
    attempt's error type when there is one, e.g. "GREEN phase failed
    (TEST_FAILED)", and for a test failure its first assertion line,
    "GREEN phase failed (TEST_FAILED: AssertionError: assert 1 == 2)"."""
    last = next((e for e in reversed(result.attempt_errors) if e), None)
    kind = last.get("type") if isinstance(last, dict) else None
    if kind == "TEST_FAILED":
        message = last.get("message") or ""
        first_e = next((line for line in message.splitlines() if line.startswith("E ")), None)
        if first_e is not None and first_e[1:].strip():
            kind = f"{kind}: {first_e[1:].strip()}"
    if result.error and kind:
        return f"{result.error} ({kind})"
    return result.error or kind
