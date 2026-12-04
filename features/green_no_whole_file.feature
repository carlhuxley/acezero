# Part 2 of the patch-budget work. Built 8 of 8 (2026-11-14, $0.11; cycle 1 built it in
# one GREEN attempt, the other 7 were already satisfied). Review: corrected
# two comments that still described the fallback; the tests build pods
# inline instead of reusing make_patch_pod, kept. This spec's commit also updated by hand
# the tests that assert today's whole-file fallback, to expect [R1] (they
# fail until the build lands, and the pre-build check leaves out guard
# tests that fail at baseline):
#   tests/test_python_language_pod.py::TestRunGreenPatchMode::
#     test_repeated_patch_failures_escalate_without_whole_file_generation
#   tests/test_python_language_pod.py::TestRunGreenProtectedShape::
#     test_reaching_the_threshold_escalates_without_a_whole_file_rewrite
#     (replaces the two whole-file protected-shape tests)
#   tests/test_green_patch_budget.py::test_cycle_three_gets_a_fresh_single_file_patch_budget,
#     test_cycle_two_escalates_after_two_unapplied_patches and
#     test_cycle_four_escalation_logs_no_fallback_warning
# Rebuild with:
#   ace tdd --feature features/green_no_whole_file.feature
#     --impl acezero/agents/python_language_pod.py
#     --model openrouter/openai/gpt-6-luna-pro
#
# Once a file exists, single-file GREEN never regenerates it whole. After
# too many patch failures in a cycle it gives up on that attempt with an
# error, as multi-file GREEN already does.
#
# Today (checked 2026-11-14), acezero/agents/python_language_pod.py:
# - _run_green_impl's single-file path patches while
#   self._patch_failure_counts[file_key] < self._patch_escalation_threshold
#   (file_key = str(spec.implementation_file); the count resets each cycle,
#   features/green_patch_budget.feature). Once the count reaches the
#   threshold it logs "PythonLanguagePod: {count} patch failure(s) on
#   {file_key} in cycle {n}; falling back to whole-file generation" and asks
#   the worker for the whole file (generate_implementation).
# - _run_multi_file_green has no whole-file fallback: at the threshold it
#   returns "MULTI_FILE_GREEN_ESCALATED: ... Last patch failure: ..."
#   without calling the worker.
# - Real failure: features/dependency_policy.feature pass 1 on
#   acezero/contracts/module_architect.py (1,166 lines). Each whole-file
#   attempt retyped the module and broke one of its triple-quoted prompt
#   templates: 9 of 9 failed, about 12k output tokens each
#   (from a hand-tagged log of build failures).
#
# acezero/agents/python_language_pod.py, PythonLanguagePod, single-file
# GREEN (no spec.extra_target_files):
#   [R1] With patch mode on and an existing implementation (the same test
#        as today: use_patch_mode is True and the file's text is not
#        empty), when the count for file_key has reached the threshold,
#        run_green neither asks the worker for a patch or for the whole
#        file, nor pulses, nor writes the file. It returns
#        PhaseResult(passed=False, output="", error=...) with error exactly:
#          f"GREEN_PATCH_ESCALATED: {count} patch failure(s) on {file_key} "
#          f"in cycle {spec.cycle_number} -- GREEN does not regenerate an "
#          f"existing file whole." + (f" Last patch failure: {last}" if last else "")
#        where count is the count for file_key and last is the error text of
#        that file's most recent patch failure in this cycle (what followed
#        "PATCH_APPLY_FAILED: " in that attempt's error), or nothing if none
#        is recorded for this cycle. The "falling back to whole-file
#        generation" WARNING is no longer logged.
#   [R2] Unchanged: whole-file generation is still used when there is no
#        file yet (or its text is empty) and when patch mode is off. The
#        count still resets each new cycle, on a passing GREEN, and when
#        run_green is called with escalate=True on a pod that has an
#        escalation client, so those calls patch as today. A patch failure still returns "PATCH_APPLY_FAILED: ..." and
#        adds 1 to the count. Multi-file GREEN, the threshold's default (2)
#        and every other phase are unchanged.
#
# Tests use the helpers in tests/test_python_language_pod.py:
# make_patch_pod(tmp_path, patch_escalation_threshold=N,
# escalation_llm_client=...) (patch mode on; its worker is a MagicMock), make_pod(tmp_path) (patch mode off) and
# spec(tmp_path, cycle=N), with the implementation file written as
# "def foo():\n    return 1\n" and a never-matching patch:
#   "<<<<<<< SEARCH\nclass TotallyUnrelated:\n    pass\n    pass\n=======\nx\n>>>>>>> REPLACE"
# A test expecting the exact error builds it from the earlier attempts'
# errors, e.g. second.error.removeprefix("PATCH_APPLY_FAILED: ").
#
# Not in scope: the Go and TypeScript pods, REFACTOR, the repair-ceiling
# escalation itself, and the whole-file path's protected-shape check, which
# stays as it is.

Feature: Single-file GREEN never regenerates an existing file whole
  As someone running ace tdd on a large existing module
  I want GREEN to stop an attempt after repeated patch failures instead of retyping the file
  So that a large file is never rewritten, broken and paid for line by line

  @rule-R1
  Scenario: Reaching the threshold escalates instead of regenerating the file
    Given a patch-mode pod with threshold 2 and an existing implementation file
    When GREEN runs three times in cycle 2 with a patch that never applies
    Then the first two attempts return PATCH_APPLY_FAILED errors
    And the third returns exactly "GREEN_PATCH_ESCALATED: 2 patch failure(s) on <implementation file> in cycle 2 -- GREEN does not regenerate an existing file whole. Last patch failure: <the second attempt's error after 'PATCH_APPLY_FAILED: '>"
    And generate_implementation is never called, generate_patch is called twice, nothing is pulsed and the file is unchanged

  @rule-R1
  Scenario: The escalation names the latest patch failure
    Given a patch-mode pod with threshold 2 and an existing implementation file
    When GREEN in cycle 2 first gets a patch whose SEARCH is "class TotallyUnrelated:\n    pass\n    pass\n", then one whose SEARCH is "def missing_function():\n    return 0\n", then runs a third time
    Then the third attempt's error ends with " Last patch failure: " followed by the second attempt's error after "PATCH_APPLY_FAILED: "
    And the third attempt's error does not contain "TotallyUnrelated"

  @rule-R1
  Scenario: With no failure recorded the escalation has no last failure
    Given a patch-mode pod with threshold 0 and an existing implementation file
    When GREEN runs once in cycle 1
    Then it returns exactly "GREEN_PATCH_ESCALATED: 0 patch failure(s) on <implementation file> in cycle 1 -- GREEN does not regenerate an existing file whole."
    And neither generate_patch nor generate_implementation is called

  @rule-R1
  Scenario: Escalating logs no whole-file fallback
    Given a patch-mode pod with threshold 2 and an existing implementation file
    When GREEN runs three times in cycle 3 with a patch that never applies
    Then no WARNING containing "falling back to whole-file generation" is logged

  @rule-R2
  Scenario: A first GREEN with no file still generates the whole file
    Given a patch-mode pod and no implementation file yet
    When GREEN runs for cycle 1
    Then generate_implementation is called once and generate_patch is not called

  @rule-R2
  Scenario: Patch mode off still generates the whole file
    Given a pod with patch mode off and an existing implementation file
    When GREEN runs for cycle 2
    Then generate_implementation is called once

  @rule-R2
  Scenario: A new cycle still gets a fresh budget after an escalation
    Given a patch-mode pod with threshold 2 and an existing implementation file
    And cycle 2's GREEN has had 2 patch failures and then an escalated attempt
    When GREEN runs for cycle 3
    Then it asks the worker for a patch
    And generate_implementation has never been called

  @rule-R2
  Scenario: escalate=True still gets a patch attempt at the threshold
    Given a patch-mode pod with threshold 1, an escalation client and an existing implementation file, as test_escalate_resets_this_files_patch_failure_count in tests/test_python_language_pod.py builds them
    And one patch failure in cycle 2
    When GREEN runs again in cycle 2 with escalate=True and a patch that applies
    Then it asks the worker for a patch, not the whole file, and the result is not an escalation error
