# Built via:
#   ace tdd --feature features/tdd_cycle_runner_already_satisfied.feature \
#           --impl acezero/agents/tdd_cycle_runner.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# Real failure this addresses: a scenario the existing code already
# satisfies always ends as a failed cycle, so a build reports "Incomplete"
# even when every behaviour is present. Seen three times: audit_db_isolation
# cycle 6 ("an explicit database_url still wins"), the scenario-filter
# build's cycle 15, and patcher_ambiguous_locations cycle 8 ("a unique
# match still applies"). In each, RED wrote a test that passed at once.
# PythonLanguagePod commits a passing RED test and returns
# PhaseResult(passed=True, ...); TDDCycleRunner ignores red_result.passed
# and runs GREEN anyway, asking the model to fix code that isn't broken.
# In the patcher build it rewrote the whole module and was rejected.
#
# Change, in acezero/agents/tdd_cycle_runner.py only:
#   - CycleResult gains a last field `already_satisfied: bool = False`.
#   - In TDDCycleRunner.run, after RED and its retry/abort handling (i.e.
#     at the point GREEN would start), if `red_result.passed is True` --
#     identity, not truthiness, so test doubles returning a truthy
#     non-bool never count -- the cycle ends there:
#       CycleResult(success=True, feature_requirement=spec.feature_requirement,
#                   red_result=red_result,
#                   green_result=PhaseResult(passed=True, output=_ALREADY_SATISFIED),
#                   refactor_result=None, green_attempts=0,
#                   token_usage=<this cycle's slice, as the other returns do>,
#                   error=None, already_satisfied=True)
#     with the module constant
#       _ALREADY_SATISFIED = "Skipped GREEN/REFACTOR: the RED test passed against the existing code"
#   - No GREEN, no REFACTOR and no _learn (no Reflector or Curator call):
#     nothing was changed, so there is nothing to learn from.
#   - The test file is kept as RED committed it (it now documents the
#     scenario); it is not restored to its pre-RED content.
#   - logger.warning(f"TDDCycleRunner: cycle {n} already satisfied -- RED test passed "
#     "without any implementation change; check the test asserts the scenario"),
#     so a human can spot a vacuous test that passes for the wrong reason.
#   - self._log and _emit_cycle_completed still run. Every CYCLE_COMPLETED
#     payload gains "already_satisfied": result.already_satisfied (False on
#     the normal paths), so model routing and uplift can tell these apart.
#
# Known limit, deliberately not solved here: a vacuous RED test (e.g. one
# that asserts nothing about the scenario) is also "already satisfied".
# The warning above is the mitigation.
#
# Testing strategy: a pod double like tests/test_tdd_cycle_runner.py's
# ControlledPod, with run_red returning PhaseResult(passed=True,
# output="1 passed") and run_green/run_refactor recording their calls.
# Reflector/Curator are MagicMocks so their calls can be asserted. For
# audit, pass a MagicMock audit_client and read emit_simple's payloads.
#
# Real collaborators (import them by full path):
#   from acezero.agents.tdd_cycle_runner import CycleResult, TDDCycleRunner
#   from acezero.agents.language_pod import PhaseResult, PodSpec, TokenUsage
# PhaseResult(passed: bool, output: str, error: str | None = None)
# PodSpec(feature_requirement, test_file, implementation_file, cycle_number, ...)
# TDDCycleRunner(pod, max_green_attempts=3, reflector=None, curator=None,
#                max_red_attempts=2, playbook_id="podman_harness",
#                audit_client=None, ...).run(spec) -> CycleResult
#
# Existing tests in tests/test_tdd_cycle_runner.py, test_red_gate_cycle.py
# and the other TDDCycleRunner tests must keep passing: their RED doubles
# return passed=False, which behaves exactly as before.

Feature: A scenario the code already satisfies is not a failed cycle
  As the ace tdd runner
  I want a RED test that passes straight away to end its cycle as already satisfied
  So that a build isn't reported incomplete, and GREEN isn't asked to fix working code

  Background:
    Given a pod whose run_red returns PhaseResult(passed=True, output="1 passed")

  Scenario: The cycle succeeds and is marked already satisfied
    When TDDCycleRunner(pod).run(spec) is called
    Then the result's success is True
    And its already_satisfied is True
    And its green_attempts is 0 and its refactor_result is None and its error is None
    And its green_result is PhaseResult(passed=True, output="Skipped GREEN/REFACTOR: the RED test passed against the existing code")

  Scenario: GREEN and REFACTOR never run
    When TDDCycleRunner(pod).run(spec) is called
    Then pod.run_green was never called
    And pod.run_refactor was never called

  Scenario: Nothing is learned from an already-satisfied cycle
    Given a MagicMock reflector and a MagicMock curator
    When TDDCycleRunner(pod, reflector=reflector, curator=curator).run(spec) is called
    Then neither the reflector nor the curator was called

  Scenario: The RED test is kept
    Given spec.test_file did not exist before RED and the pod's run_red writes "def test_x(): assert True\n" to it
    When TDDCycleRunner(pod).run(spec) is called
    Then spec.test_file still contains "def test_x(): assert True\n"

  Scenario: A warning asks a human to check the test
    When TDDCycleRunner(pod).run(spec) is called with spec.cycle_number 4
    Then a WARNING is logged containing "cycle 4 already satisfied" and "check the test asserts the scenario"

  Scenario: CYCLE_COMPLETED records already_satisfied
    Given a MagicMock audit_client
    When TDDCycleRunner(pod, audit_client=audit_client).run(spec) is called
    Then the CYCLE_COMPLETED payload has "success" True and "already_satisfied" True

  Scenario: A normal cycle records already_satisfied False
    Given a pod whose run_red returns PhaseResult(passed=False, output="1 failed") and whose run_green and run_refactor return PhaseResult(passed=True, output="1 passed")
    And a MagicMock audit_client
    When TDDCycleRunner(pod, audit_client=audit_client).run(spec) is called
    Then the result's already_satisfied is False
    And pod.run_green was called once
    And the CYCLE_COMPLETED payload has "already_satisfied" False

  Scenario: A truthy non-True RED result is not treated as already satisfied
    Given a pod whose run_red returns PhaseResult(passed=1, output="1 passed") and whose run_green and run_refactor return PhaseResult(passed=True, output="1 passed")
    When TDDCycleRunner(pod).run(spec) is called
    Then pod.run_green was called
    And the result's already_satisfied is False
