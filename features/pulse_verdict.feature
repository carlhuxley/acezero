# A Python pulse passes only when pytest's own end-of-run report says
# every collected test finished and none failed.
#
# Build:
#   ace tdd --feature features/pulse_verdict.feature
#     --impl acezero/utils/pulse_verdict.py
#     --test tests/test_pulse_verdict.py
#     --model openrouter/openai/gpt-6-luna-pro
# then the glue in features/pulse_isolation.feature ([R6]-[R7] there).
#
# Today (checked 2026-12-02 at an earlier commit): PodmanRunner.send_pulse returns
# pytest's process exit code as PulseResult.exit_code, and every caller
# treats 0 as "the tests passed". The code under test runs inside that
# pytest process, so it can end the process with code 0 before pytest
# reports the failures it has seen. Reproduced against the real harness
# image, each next to a failing test, each giving exit_code 0:
#   - os._exit(0) in a test (reached as `from pathlib import os`, which
#     the import filter allows);
#   - pytest.exit("done", returncode=0) in a test.
# The import filter can't close this: it is a guide for the model, and both
# forms pass it.
#
# The fix: a pytest plugin that ACE supplies (acezero/harness/ace_verdict.py,
# loaded with `-p _ace_verdict`) counts what actually happened and, at the
# very end of the run, prints one line to the real stdout:
#   ACE-VERDICT {"token": "...", "collected": 3, "finished": 3, "failed": 0, "completed": true}
# - token: a random value the host makes for this pulse and passes in
#   ACE_VERDICT_TOKEN. It tells the plugin's line apart from text a test
#   prints (for example, tests of this module, whose output quotes report
#   lines).
# - collected: tests pytest collected.
# - finished: tests whose teardown ran (every test that ran to the end,
#   whatever its outcome).
# - failed: tests with any failed phase (setup, call or teardown).
# - completed: pytest's test loop returned normally. pytest.exit, an
#   interrupt or -x style stopping leave it false.
# os._exit leaves no line at all. pytest.exit leaves completed false and
# the running test unfinished.
#
# This module is the host side: it reads that line and decides. It does not
# make the verdict proof against code written to forge it. Code in the same
# process can read the token and print a matching line. It closes the
# accidental and the plausible ways to a false pass, which is what the
# documentation will claim, and no more.
#
# acezero/utils/pulse_verdict.py (new; stdlib only):
#   [R1] REPORT_PREFIX == "ACE-VERDICT ". A frozen dataclass
#        VerdictCheck(passed: bool, reason: str, stdout: str).
#   [R2] check_pulse(exit_code: int, stdout: str, token: str) ->
#        VerdictCheck. Its stdout is the given stdout with every line that
#        starts with REPORT_PREFIX removed, whatever its token; every other
#        line is kept exactly, line ending included.
#   [R3] The report is the last line that starts with REPORT_PREFIX, whose
#        remainder parses as a JSON object, and whose "token" equals token.
#        Lines with another token, or that don't parse, are ignored.
#   [R4] The checks, in this order; the first that applies decides:
#        1. exit_code != 0: passed False, reason "" (pytest's own failure
#           stands).
#        2. no report: passed False, reason "no end-of-run report: the test
#           process ended before pytest finished".
#        3. report["completed"] is not True: passed False, reason "the test
#           run was stopped before it finished".
#        4. report["collected"] == 0: passed False, reason "no tests were
#           collected".
#        5. report["failed"] > 0: passed False, reason
#           f"{failed} failed test(s) although pytest exited 0".
#        6. report["finished"] != report["collected"]: passed False, reason
#           f"{finished} of {collected} collected tests finished".
#        7. otherwise passed True, reason "".
#        A report missing any of the four keys counts as no report.
#
# In the scenarios, OK means
#   'ACE-VERDICT {"token": "tok", "collected": 2, "finished": 2, "failed": 0, "completed": true}\n'
# and a report "with" some fields is OK with those fields changed.

Feature: Pulse verdict check
  As ACE
  I want a pulse to pass only when pytest's own report shows every collected test finished and none failed
  So that generated code can't turn a failing run into a pass by ending the process early

  @rule-R2 @rule-R4
  Scenario: A complete, clean report passes and is removed from the output
    When check = check_pulse(0, "test_a.py::test_a PASSED\n" + OK + "2 passed\n", "tok")
    Then check == VerdictCheck(passed=True, reason="", stdout="test_a.py::test_a PASSED\n2 passed\n")

  @rule-R4
  Scenario: A nonzero exit code stands, and the report is still removed
    When check = check_pulse(1, "F\n" + OK, "tok")
    Then check == VerdictCheck(passed=False, reason="", stdout="F\n")

  @rule-R4
  Scenario: No report means the process ended early
    When check = check_pulse(0, "test_a.py::test_a FAILED\n", "tok")
    Then check.passed is False
    And check.reason == "no end-of-run report: the test process ended before pytest finished"
    And check.stdout == "test_a.py::test_a FAILED\n"

  @rule-R3 @rule-R4
  Scenario: A report with the wrong token is ignored and removed
    When check = check_pulse(0, OK.replace('"tok"', '"other"'), "tok")
    Then check == VerdictCheck(passed=False, reason="no end-of-run report: the test process ended before pytest finished", stdout="")

  @rule-R3 @rule-R4
  Scenario: A line that isn't JSON is ignored and removed
    When check = check_pulse(0, "ACE-VERDICT not json\n", "tok")
    Then check == VerdictCheck(passed=False, reason="no end-of-run report: the test process ended before pytest finished", stdout="")

  @rule-R3
  Scenario: The last matching report decides
    When check = check_pulse(0, OK + OK.replace('"failed": 0', '"failed": 1'), "tok")
    Then check.passed is False
    And check.reason == "1 failed test(s) although pytest exited 0"
    And check.stdout == ""

  @rule-R3
  Scenario: A report missing a key counts as no report
    When check = check_pulse(0, 'ACE-VERDICT {"token": "tok", "collected": 1, "finished": 1, "completed": true}\n', "tok")
    Then check.reason == "no end-of-run report: the test process ended before pytest finished"

  @rule-R4
  Scenario Outline: Each problem in the report fails the pulse with its reason
    When check = check_pulse(0, OK.replace(<from>, <to>), "tok")
    Then check.passed is False
    And check.reason == <reason>

    Examples:
      | from                | to                   | reason                                             |
      | '"completed": true' | '"completed": false' | "the test run was stopped before it finished"      |
      | '"collected": 2'    | '"collected": 0'     | "no tests were collected"                          |
      | '"failed": 0'       | '"failed": 2'        | "2 failed test(s) although pytest exited 0"        |
      | '"finished": 2'     | '"finished": 1'      | "1 of 2 collected tests finished"                  |

  @rule-R4
  Scenario: The checks apply in order
    When check = check_pulse(0, OK.replace('"completed": true', '"completed": false').replace('"failed": 0', '"failed": 1'), "tok")
    Then check.reason == "the test run was stopped before it finished"

  @rule-R1 @rule-R2
  Scenario: Line endings and other lines are kept exactly
    When check = check_pulse(0, "a\r\n" + OK + "b", "tok")
    Then check.stdout == "a\r\nb"
    And REPORT_PREFIX == "ACE-VERDICT "
