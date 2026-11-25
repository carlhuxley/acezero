# Superseded in part by features/green_no_whole_file.feature (#113 part 2):
# reaching the threshold now escalates instead of falling back to
# whole-file generation, so [R2]'s WARNING and the fallback in [R1] no
# longer happen; its tests were updated by hand in that spec's commit.
#
# Issue #113, part 1. Built 6 of 6 (2026-11-14, $0.11; 2 built in 1 GREEN
# attempt each, 4 already satisfied). Review: the tests build pods inline
# instead of reusing make_patch_pod, and the multi-file test uses a made-up
# "<<<<<<< FILE:" header rather than "### FILE:"; kept, both still pin the
# behaviour. Rebuild with:
#   ace tdd --feature features/green_patch_budget.feature
#     --impl acezero/agents/python_language_pod.py
#     --model openrouter/openai/gpt-6-luna-pro
#
# Give single-file GREEN a fresh patch budget each cycle, as multi-file GREEN
# already has (#80), and log when it falls back to whole-file generation.
#
# Today (checked 2026-11-14), acezero/agents/python_language_pod.py:
# - _run_green_impl's single-file path uses a SEARCH/REPLACE patch only
#   while self._patch_failure_counts[file_key] < self._patch_escalation_threshold
#   (file_key = str(spec.implementation_file)). Each PATCH_APPLY_FAILED adds
#   1. The count goes back to 0 only when GREEN passes, or when run_green is
#   called with escalate=True. So once one scenario's attempts reach the
#   threshold on a file, every later cycle on that file starts in whole-file
#   generation and never gets a patch attempt, until something passes.
# - _run_multi_file_green resets its count when spec.cycle_number changes
#   (self._multi_file_cycle); its comment names this exact failure.
# - Nothing is logged when the single-file path falls back to whole-file.
# - Real failure: features/dependency_policy.feature pass 1 on
#   acezero/contracts/module_architect.py (1,166 lines). Cycle 13 had two
#   ambiguous patches and then fell back; cycles 14 and 15 were whole-file on
#   all 3 attempts each. Every retype broke one of the module's triple-quoted
#   prompt templates (9 of 9 failed, about 12k output tokens per attempt).
#
# acezero/agents/python_language_pod.py, PythonLanguagePod:
#   [R1] The single-file path's patch-failure budget is per cycle. When
#        _run_green_impl runs for a file_key with a spec.cycle_number other
#        than the last one it saw for that file_key, it sets
#        self._patch_failure_counts[file_key] to 0 before deciding whether
#        to patch. Within one cycle, failures still add up and reaching the
#        threshold still falls back to whole-file generation; a passing GREEN
#        and escalate=True still reset the count as today.
#   [R2] Each time the single-file path generates the whole file because the
#        count reached the threshold (not when there is no existing file),
#        it logs one WARNING on this module's logger, exactly:
#        f"PythonLanguagePod: {count} patch failure(s) on {file_key} in cycle "
#        f"{spec.cycle_number}; falling back to whole-file generation"
#   [R3] Nothing else changes: multi-file GREEN, the threshold's default (2),
#        what a patch failure returns, and every other phase.
#
# Tests use the helpers already in tests/test_python_language_pod.py:
# make_patch_pod(tmp_path, patch_escalation_threshold=2) and
# spec(tmp_path, cycle=N), with the implementation file written as
# "def foo():\n    return 1\n" and a never-matching patch such as
# "<<<<<<< SEARCH\nclass TotallyUnrelated:\n    pass\n    pass\n=======\nx\n>>>>>>> REPLACE".
# The multi-file scenario uses make_multi_file_pod, make_multi_file_spec and
# _write_multi_file_targets from the same file.
#
# Not in scope: #113 part 2 (whether to fall back to whole-file at all on a
# large file) and part 3 (applying one SEARCH block at every match).

Feature: Single-file GREEN gets a fresh patch budget each cycle
  As someone running ace tdd on a large existing module
  I want one scenario's patch failures not to push every later scenario into whole-file regeneration
  So that later scenarios still get small patches instead of retyping the whole file

  @rule-R1
  Scenario: A new cycle gets a fresh patch budget
    Given a patch-mode pod with threshold 2 and an existing implementation file
    And cycle 2's GREEN has had 2 patch failures and then one whole-file attempt
    When GREEN runs for cycle 3
    Then it asks the worker for a patch, not the whole file
    And generate_implementation has been called only once in all

  @rule-R1
  Scenario: Within a cycle, repeated patch failures still fall back to the whole file
    Given a patch-mode pod with threshold 2 and an existing implementation file
    When GREEN runs three times in cycle 2 with a patch that never applies
    Then the first two attempts return PATCH_APPLY_FAILED errors
    And the third attempt generates the whole file without asking for a patch

  @rule-R1
  Scenario: A pass still resets the budget within a cycle
    Given a patch-mode pod with threshold 2 and an existing implementation file
    When GREEN in cycle 2 fails one patch, then passes with a patch, then fails one patch again
    Then the last attempt is a patch attempt that returns a PATCH_APPLY_FAILED error

  @rule-R2
  Scenario: Falling back to the whole file is logged
    Given a patch-mode pod with threshold 2 and an existing implementation file
    When GREEN runs three times in cycle 4 with a patch that never applies
    Then exactly one WARNING is logged, "PythonLanguagePod: 2 patch failure(s) on <implementation file> in cycle 4; falling back to whole-file generation"

  @rule-R2
  Scenario: A first GREEN with no file to patch logs no fallback
    Given a patch-mode pod and no implementation file yet
    When GREEN runs for cycle 1
    Then it generates the whole file
    And no "falling back to whole-file generation" WARNING is logged

  @rule-R3
  Scenario: Multi-file GREEN still escalates with no whole-file fallback
    Given a multi-file patch-mode pod with threshold 2 and its target files written
    When GREEN runs three times in cycle 2 with a multi-file patch that never applies
    Then the third attempt returns an error starting "MULTI_FILE_GREEN_ESCALATED:"
    And generate_implementation is never called
