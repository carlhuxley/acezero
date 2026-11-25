# STATUS (2026-10-16): BUILT BY HAND, not by ace tdd -- the ace tdd attempts
# stalled (multi-file GREEN format failures, and a RED-gate false positive
# since fixed in an earlier commit); hand-implemented to save LLM usage. Recorded as a
# MANUAL_CODE_CHANGE audit event.
#
# Specced for `ace tdd --impl acezero/agents/tdd_cycle_runner.py --edit
# acezero/agents/worker_agent.py` in the package sandbox layout (#82).
#
# Real failure this addresses: a RED test that failed in its own fixture
# setup was committed, GREEN (which may only change the implementation)
# could never pass it, and because the test stayed in the test file every
# LATER cycle's GREEN failed on it too. The pod (hand glue, imports os) now
# rejects such a RED attempt before committing it, returning
#   PhaseResult(passed=False, output="", error="RED_INVALID: <reason>")
# This feature makes TDDCycleRunner act on that, and guarantees that a cycle
# never leaves a failing test behind for the next cycle.
#
# Real collaborators (import them by full path):
#   from acezero.agents.tdd_cycle_runner import TDDCycleRunner
#   from acezero.agents.language_pod import PhaseResult, PodSpec, TokenUsage
#   from acezero.agents.worker_agent import WorkerAgent
# PhaseResult(passed: bool, output: str, error: str | None = None)  -- passed and output are REQUIRED
# PodSpec(feature_requirement: str, test_file: Path, implementation_file: Path,
#         cycle_number: int, error_output: str = "", ...)  -- cycle_number is REQUIRED; a dataclass, use dataclasses.replace
# TDDCycleRunner(pod, max_green_attempts=3, reflector=None, curator=None,
#                max_red_attempts=2, playbook_id="podman_harness", ...).run(spec) -> CycleResult
#   CycleResult has .success, .red_result, .green_result, .error
# A pod double needs run_red(spec), run_green(spec, **kwargs), run_refactor(spec)
# each returning PhaseResult, and token_usage() -> []. A pod double's run_red
# should record the spec it received and may write spec.test_file itself to
# simulate the real pod committing the test.
# reflector.reflect(task, generator_output, environment_feedback) -> ReflectorOutput;
# curator.curate(reflector_output, ...) -> CuratorOutput. MagicMock doubles are fine
# for both when the scenario only checks whether/with what they were called.
# WorkerAgent(llm_client, playbook_manager=None); its private _test_prompt(spec, existing_code) -> str
# builds the RED prompt.

Feature: A cycle never commits or leaves behind a self-broken RED test
  As the TDD cycle runner
  I want a rejected RED attempt retried with its rejection reason, and a failed cycle's test removed
  So that one broken test cannot sink every later cycle

  Scenario: A RED retry carries the previous rejection reason as error_output
    Given a pod double whose first run_red returns PhaseResult(passed=False, output="", error="RED_INVALID: test setup failed before reaching the target: 1 validation error for DeltaBullet")
    And whose second run_red returns PhaseResult(passed=False, output="1 failed")
    When TDDCycleRunner(pod, max_red_attempts=2).run(spec) is called
    Then the first run_red call received spec.error_output ""
    And the second run_red call received an error_output containing "validation error for DeltaBullet"

  Scenario: GREEN does not inherit RED's rejection reason
    Given the same pod double, whose run_green returns PhaseResult(passed=True, output="1 passed")
    When TDDCycleRunner(pod, max_red_attempts=2).run(spec) is called
    Then the first run_green call received spec.error_output ""

  Scenario: The RED prompt shows the rejection reason when error_output is set
    Given a WorkerAgent with a MagicMock llm_client
    And a PodSpec whose error_output is "RED_INVALID: test setup failed before reaching the target: 1 validation error for DeltaBullet"
    When _test_prompt(spec, "") is called
    Then the prompt contains "validation error for DeltaBullet"
    And the prompt contains "previous test was rejected"

  Scenario: The RED prompt is unchanged when error_output is empty
    Given a WorkerAgent with a MagicMock llm_client
    And a PodSpec whose error_output is ""
    When _test_prompt(spec, "") is called
    Then the prompt does not contain "previous test was rejected"

  Scenario: A failed GREEN restores the test file to its pre-RED content
    Given spec.test_file already contains "def test_old():\n    assert True\n"
    And a pod double whose run_red appends "def test_new():\n    assert False\n" to spec.test_file and returns PhaseResult(passed=False, output="1 failed")
    And whose run_green always returns PhaseResult(passed=False, output="1 failed", error="still failing")
    When TDDCycleRunner(pod, max_green_attempts=2).run(spec) is called
    Then the cycle result's success is false
    And spec.test_file's content is exactly "def test_old():\n    assert True\n"

  Scenario: A failed GREEN removes a test file that did not exist before RED
    Given spec.test_file does not exist
    And a pod double whose run_red writes "def test_new():\n    assert False\n" to spec.test_file and returns PhaseResult(passed=False, output="1 failed")
    And whose run_green always returns PhaseResult(passed=False, output="1 failed", error="still failing")
    When TDDCycleRunner(pod, max_green_attempts=2).run(spec) is called
    Then spec.test_file does not exist

  Scenario: The Reflector still sees the failed test before it is removed
    Given the setup of "A failed GREEN restores the test file to its pre-RED content"
    And a MagicMock reflector and curator, with run_green failing identically every attempt (a stagnant GREEN, which triggers LEARN)
    When TDDCycleRunner(pod, max_green_attempts=2, reflector=reflector, curator=curator).run(spec) is called
    Then reflector.reflect was called once
    And the generator_output passed to reflect has a trajectory containing "def test_new"
    And afterwards spec.test_file's content is exactly "def test_old():\n    assert True\n"

  Scenario: A passing cycle keeps its new test
    Given spec.test_file already contains "def test_old():\n    assert True\n"
    And a pod double whose run_red appends "def test_new():\n    assert True\n" and returns PhaseResult(passed=False, output="1 failed")
    And whose run_green and run_refactor return PhaseResult(passed=True, output="2 passed")
    When TDDCycleRunner(pod).run(spec) is called
    Then spec.test_file contains "def test_new"

  Scenario: A RED rejected on every attempt is learned from
    Given a pod double whose run_red always returns PhaseResult(passed=False, output="", error="RED_INVALID: test setup failed before reaching the target: 1 validation error for DeltaBullet")
    And a MagicMock reflector and curator
    When TDDCycleRunner(pod, max_red_attempts=2, reflector=reflector, curator=curator).run(spec) is called
    Then the cycle result's error starts with "RED aborted"
    And reflector.reflect was called once
    And the environment_feedback passed to reflect has feedback containing "validation error for DeltaBullet"

  Scenario: Other RED aborts are not learned from
    Given a pod double whose run_red returns PhaseResult(passed=False, output="", error="ForbiddenImport: os")
    And a MagicMock reflector and curator
    When TDDCycleRunner(pod, reflector=reflector, curator=curator).run(spec) is called
    Then reflector.reflect was not called
