# Build with:
#   ace tdd --feature features/green_retry_attempts.feature \
#           --impl acezero/agents/python_language_pod.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# Issue #26, part 2b of 3 (build after 2a, features/green_retry_record.feature): GREEN retries can't see their previous attempt, so
# at temperature 0 they repeat it. Part 1 (features/green_retry_prompt.feature)
# taught WorkerAgent.generate_patch and generate_implementation to take
# previous_attempts (unified diffs, oldest first) and show them in the
# prompt. Part 2a gave PythonLanguagePod a record of failed attempts; this
# part wires it into single-file GREEN.
#
# Today (checked 2026-12-10), acezero/agents/python_language_pod.py,
# PythonLanguagePod._run_green_impl (single-file GREEN, the path taken when
# spec.extra_target_files is empty):
# - reads existing_impl from spec.implementation_file, then gets impl_code
#   from self._worker.generate_patch(spec, existing_code=existing_impl,
#   error_output=spec.error_output, test_code=test_code) and
#   apply_patch(existing_impl, ...), or, with no file to patch, from
#   self._worker.generate_implementation(spec, error_output=...,
#   failing_test_ids=..., test_code=..., existing_code=existing_impl);
# - runs impl_code in the sandbox (self._sandbox_run("GREEN", ...)) and
#   writes it to disk only when the result passes. A failed attempt's code
#   is dropped, so the next attempt sees the module as it was before it.
# - _patch_mode_for_cycle resets the per-file patch budget
#   (self._patch_failure_counts, self._patch_last_error) when a new cycle
#   starts for a file_key (str(spec.implementation_file)).
# - Real failure: a benchmark adding Cart.total(discount_percent=0) to an
#   existing class. With openrouter/qwen/qwen3-coder, cycle 2's three GREEN
#   attempts made the same patch, character for character; "assert 90 == 89"
#   was never fixed. 12 of 12 non-reasoning runs, across 6 models, lost a
#   cycle this way. In ACEZero's own builds with gpt-6-luna-pro, 77 of 326
#   retries after a test failure failed with the same assertion again.
#
# acezero/agents/python_language_pod.py, PythonLanguagePod, single-file GREEN.
# Part 2a (features/green_retry_record.feature) added
# self._green_attempt_diffs, its reset in _patch_mode_for_cycle,
# _record_green_attempt(spec, file_key, existing_impl, impl_code, result)
# and _previous_attempts_kwargs(file_key). This part only calls them.
#   [R1] _run_green_impl calls self._record_green_attempt(spec, file_key,
#        existing_impl, impl_code, result) once, unconditionally, on the
#        line right after the sandbox run's SecurityBreachError handling,
#        before the result is checked. So an attempt that fails before the
#        sandbox (the model reply, the trace check, a patch that doesn't
#        apply, protected signatures, the import filter) or with a
#        SecurityBreach is never recorded: its error already says what went
#        wrong.
#   [R2] Both worker calls in _run_green_impl, self._worker.generate_patch
#        and self._worker.generate_implementation, get one more argument
#        line: **self._previous_attempts_kwargs(file_key). So the keyword is
#        passed only when diffs are recorded.
#   [R3] Those three lines are the whole change: _run_green_impl is 131
#        lines and capped at 135 (features/pod_phase_events.feature [R6]
#        and [R11], pinned by tests/test_pod_phase_events.py), and it gains
#        no if, for, while, conditional expression, boolean operator or
#        except. No other method changes.
#   [R4] Nothing else changes: multi-file GREEN (_run_multi_file_green and
#        generate_multi_file_patch), RED, REFACTOR, the patch-failure budget
#        and escalation, and what a failed attempt returns.
#   [R5] acezero/agents/tdd_cycle_runner.py, TDDCycleRunner: the escalated
#        GREEN attempt (run_green(..., escalate=True), after the retry
#        budget is spent) gets dataclasses.replace(spec,
#        error_output=error_feedback), the feedback of the last normal
#        attempt. Today it reuses the loop's last retry_spec, whose
#        error_output is the attempt before that one; the pod has recorded
#        the last attempt's diff, and the prompt says the failure output is
#        from the most recent attempt.
#
# Tests use the helpers in tests/test_python_language_pod.py:
# - make_patch_pod(tmp_path, pulse_result=...) and spec(tmp_path, cycle=N),
#   whose implementation file is tmp_path/"src"/"order.py" (write it, and
#   create its parent directory, before GREEN). make_patch_pod's
#   worker.generate_patch returns
#   "<<<<<<< SEARCH\nreturn 1\n=======\nreturn 2\n>>>>>>> REPLACE", and its
#   worker.generate_implementation returns
#   "def foo():\n    return 99  # whole-file fallback\n". A failing sandbox
#   run is pulse_result=PhaseResult(passed=False, output="1 failed",
#   error=None); for a run that fails then passes, set
#   pod._orchestrator.pulse.side_effect to a list of PhaseResults. Read each
#   call's keyword arguments from pod._worker.generate_patch.call_args_list
#   (or generate_implementation's).
# - make_multi_file_pod(tmp_path, pulse_result=...), make_multi_file_spec and
#   _write_multi_file_targets for the multi-file scenario.
# - D1 below is the diff of "def foo():\n    return 1\n" to
#   "def foo():\n    return 2\n":
#   "--- a/order.py\n+++ b/order.py\n@@ -1,2 +1,2 @@\n def foo():\n-    return 1\n+    return 2\n"
#
# Not in scope: multi-file GREEN; showing attempts in RED or REFACTOR.

Feature: GREEN retries receive their earlier attempts
  As someone running ace tdd
  I want each GREEN retry to be given the changes that already failed in its cycle
  So that it makes a different change, not the same one again

  @rule-R1 @rule-R2
  Scenario: A failed attempt is passed to the next attempt
    Given a patch-mode pod whose sandbox runs fail with output "1 failed"
    And the implementation file holds "def foo():\n    return 1\n"
    When GREEN runs twice in cycle 2
    Then the first generate_patch call has no previous_attempts keyword
    And the second generate_patch call has previous_attempts equal to [D1]

  @rule-R1 @rule-R2
  Scenario: Every earlier attempt in the cycle is passed, oldest first
    Given a patch-mode pod whose sandbox runs fail with output "1 failed"
    And the implementation file holds "def foo():\n    return 1\n"
    When GREEN runs three times in cycle 2
    Then the third generate_patch call has previous_attempts equal to [D1, D1]

  @rule-R1 @rule-R2
  Scenario: A new cycle starts with no earlier attempts
    Given a patch-mode pod whose sandbox runs fail with output "1 failed"
    And the implementation file holds "def foo():\n    return 1\n"
    When GREEN runs once in cycle 2 and then once in cycle 3
    Then the generate_patch call in cycle 3 has no previous_attempts keyword

  @rule-R1 @rule-R2
  Scenario: A passing attempt clears the earlier attempts
    Given a patch-mode pod whose sandbox runs fail with output "1 failed", then pass, then pass
    And the implementation file holds "def foo():\n    return 1\n"
    When GREEN runs three times in cycle 2
    Then the third generate_patch call has no previous_attempts keyword

  @rule-R1
  Scenario: A patch that does not apply is not recorded
    Given a patch-mode pod whose sandbox runs fail with output "1 failed"
    And the implementation file holds "def foo():\n    return 7\n"
    When GREEN runs twice in cycle 2
    Then both attempts return errors starting "PATCH_APPLY_FAILED:"
    And the second generate_patch call has no previous_attempts keyword

  @rule-R1 @rule-R2
  Scenario: A whole-file attempt on a new file is passed on as a diff from nothing
    Given a patch-mode pod whose sandbox runs fail with output "1 failed"
    And no implementation file exists yet
    When GREEN runs twice in cycle 1
    Then the second generate_implementation call has previous_attempts equal to ["--- a/order.py\n+++ b/order.py\n@@ -0,0 +1,2 @@\n+def foo():\n+    return 99  # whole-file fallback\n"]

  @rule-R3
  Scenario: The GREEN functions stay within their size caps
    Given acezero/agents/python_language_pod.py parsed with ast
    Then _run_green_impl is at most 135 lines (end_lineno - lineno + 1)
    And _run_multi_file_green is at most 128 lines
    And PythonLanguagePod defines _previous_attempts_kwargs and _record_green_attempt

  @rule-R4
  Scenario: Multi-file GREEN does not pass earlier attempts
    Given a multi-file patch-mode pod whose sandbox runs fail with output "1 failed", with its target files written
    When GREEN runs twice in cycle 2
    Then no generate_multi_file_patch call has a previous_attempts keyword

  @rule-R5
  Scenario: The escalated attempt gets the last normal attempt's failure
    Given a TDDCycleRunner with max_green_attempts=2 and an escalation client, over a pod whose GREEN attempts fail with outputs "failure 1" and "failure 2"
    When the cycle runs
    Then the escalated run_green call's spec has error_output "failure 2"
