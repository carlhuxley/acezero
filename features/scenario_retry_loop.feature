# Not built yet. To build: `ace tdd` (one .feature -> one fresh scenario_retry_loop.py /
# test_scenario_retry_loop.py pair under acezero/agents/).
#
# Real failure this addresses: in a project ACE builds, finishing one feature
# took repeated manual loops of "ace tdd -> incomplete -> read the
# reflection -> rerun with --impl --diff-editing -> commit". Every rerun
# re-ran ALL scenarios (IterativeTDDRunner._run_gherkin_driven has no
# scenario filter), which re-touched passing code and let one cycle drift
# out of scope on a scenario that was already satisfied. Retrying blindly
# also wastes money when the cause is in the spec (a generated test read
# tests/src/worker_daemon.py three GREEN attempts in a row).
#
# run_until_green is a pure orchestrator. It never touches the sandbox, the
# LLM, git or the filesystem itself, and in particular it NEVER edits the
# .feature file: when a failure repeats it stops and reports, leaving any
# spec change to a human. Every effect goes through injected callables:
#
#   run_scenarios(names: list[str], escalated: bool) -> dict[str, Outcome]
#       Runs exactly the named scenarios, in the order given, and returns
#       one Outcome per scenario it ran. The host wires it to
#       IterativeTDDRunner with the scenario list filtered to `names`,
#       and to config.escalation_model when escalated=True.
#   checkpoint(name: str) -> None            (optional)
#       Called once, right after a scenario first passes, so the host can
#       commit/stash the passing state before any later attempt.
#
# Outcome is a frozen dataclass defined in this module:
#   Outcome(success: bool, error: str = "")
#
# Failure signature: the Outcome's error with every run of digits replaced
# by "N" and every run of whitespace collapsed to one space, stripped.
# Two failures "repeat" when their signatures are equal.
#
# run_until_green(scenario_names, run_scenarios, *, max_retries=2,
#                 checkpoint=None, can_escalate=False) -> RetryLoopResult
# RetryLoopResult is a frozen dataclass:
#   passed: tuple[str, ...]        in the order the scenarios first passed
#   stuck: dict[str, str]          name -> repeated failure signature
#   exhausted: tuple[str, ...]     failed with a new signature on the last allowed attempt
#   rounds: int                    number of run_scenarios calls made
#   success: bool property         True iff stuck and exhausted are both empty
#
# Out of scope (follow-up): wiring into the CLI as
# `ace tdd --retry-failed N`, adding a scenario filter to
# IterativeTDDRunner.run_from_feature, and the git checkpoint itself.
#
# Import as: from acezero.agents.scenario_retry_loop import Outcome, RetryLoopResult, run_until_green

Feature: Retry only the failed scenarios of a feature, with bounded attempts
  As the ace tdd command
  I want failed scenarios retried on their own until they pass or clearly won't
  So that an incomplete run can finish without a human rerunning it, and stops when only a human can fix it

  Background:
    Given a fake run_scenarios that returns scripted Outcomes per round and records every (names, escalated) call
    And a fake checkpoint that records every name it is called with

  Scenario: Everything passes on the first round
    Given scenarios ["A", "B", "C"] all succeed in round 1
    When run_until_green(["A", "B", "C"], run_scenarios, checkpoint=checkpoint) is called
    Then run_scenarios was called once with (["A", "B", "C"], False)
    And checkpoint was called with "A", "B", "C" in that order
    And the result's passed is ("A", "B", "C") and its success is true and its rounds is 1

  Scenario: Only the failed scenarios are retried
    Given in round 1 "A" and "C" succeed and "B" fails with error "AssertionError at line 12"
    And in round 2 "B" succeeds
    When run_until_green(["A", "B", "C"], run_scenarios, checkpoint=checkpoint) is called
    Then the second run_scenarios call was with (["B"], False)
    And checkpoint was called with "A", "C", "B" in that order
    And the result's passed is ("A", "C", "B") and its success is true and its rounds is 2

  Scenario: Retries keep the feature file's scenario order
    Given in round 1 "A" succeeds and "C" and "B" fail with different errors
    When run_until_green(["A", "B", "C"], run_scenarios, max_retries=1) is called
    Then the second run_scenarios call was with (["B", "C"], False)

  Scenario: A repeated failure stops retrying early
    Given "B" fails in every round with error "FileNotFoundError: tests/src/worker_daemon.py"
    When run_until_green(["B"], run_scenarios, max_retries=5) is called
    Then run_scenarios was called exactly 2 times
    And the result's stuck is {"B": "FileNotFoundError: tests/src/worker_daemon.py"}
    And the result's success is false

  Scenario: Failures differing only in numbers and whitespace count as repeats
    Given "B" fails in round 1 with error "assert 3 == 4 (line 17, 0.42s)"
    And "B" fails in round 2 with error "assert  5 == 6 (line 18,   1.07s)"
    When run_until_green(["B"], run_scenarios, max_retries=5) is called
    Then run_scenarios was called exactly 2 times
    And the result's stuck is {"B": "assert N == N (line N, N.Ns)"}

  Scenario: Retries are bounded when every failure is new
    Given "B" fails in rounds 1, 2 and 3 with errors "first", "second" and "third"
    When run_until_green(["B"], run_scenarios, max_retries=2) is called
    Then run_scenarios was called exactly 3 times
    And the result's exhausted is ("B",) and its stuck is empty and its success is false

  Scenario: max_retries=0 runs once and never retries
    Given "B" fails in round 1 with error "boom"
    When run_until_green(["B"], run_scenarios, max_retries=0) is called
    Then run_scenarios was called exactly 1 time
    And the result's exhausted is ("B",)

  Scenario: A stuck scenario gets one escalated attempt when escalation is available
    Given "B" fails in rounds 1 and 2 with error "same cause"
    And "B" succeeds in round 3
    When run_until_green(["B"], run_scenarios, max_retries=5, checkpoint=checkpoint, can_escalate=True) is called
    Then the third run_scenarios call was with (["B"], True)
    And checkpoint was called with "B"
    And the result's passed is ("B",) and its success is true

  Scenario: A scenario that still fails after escalation is stuck
    Given "B" fails in every round with error "same cause"
    When run_until_green(["B"], run_scenarios, max_retries=5, can_escalate=True) is called
    Then run_scenarios was called exactly 3 times
    And exactly one call had escalated=True
    And the result's stuck is {"B": "same cause"}

  Scenario: A scenario the runner returns no outcome for counts as a failure
    Given in round 1 run_scenarios returns an Outcome for "A" only, succeeding, and nothing for "B"
    And in round 2 "B" succeeds
    When run_until_green(["A", "B"], run_scenarios) is called
    Then the second run_scenarios call was with (["B"], False)
    And the result's passed is ("A", "B")

  Scenario: Checkpoint is never called for a failing scenario
    Given "B" fails in every round with error "same cause"
    When run_until_green(["B"], run_scenarios, checkpoint=checkpoint) is called
    Then checkpoint was never called
