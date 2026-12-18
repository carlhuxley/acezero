# Built 2026-12-17 with:
#   ace tdd --feature features/refactor_reply_failure.feature \
#           --impl acezero/agents/python_language_pod.py \
#           --test tests/test_refactor_reply_failure.py
# (--test is needed: python_language_pod.py has been built before.)
#
# REFACTOR is an optional tidy-up: by the time it runs, GREEN's code has
# passed the tests and is on disk. PythonLanguagePod already keeps that
# code and lets the cycle stand when REFACTOR's output can't be used: a
# patch that doesn't apply, output that isn't valid Python (usually a
# whole-file reply cut off on a large module), or a change outside this
# cycle's scope (features/refactor_scope.feature). Each goes through
# _refactor_skipped, which returns a passing result.
#
# A REFACTOR whose model call fails outright is not handled that way.
# _prepare_refactor's `except Exception` returns PhaseResult(passed=False),
# and TDDCycleRunner marks the cycle failed (CycleResult.success is
# refactor_result.passed), throwing away a GREEN that passed. Seen on
# 2026-12-17 in a downstream build (openrouter/qwen/qwen4-35b-a3b,
# whole-file mode): scenario 18 passed GREEN, then every REFACTOR reply
# came back cut off at the output limit ("all models exhausted without a
# usable response ... finish_reason=length"), and the scenario was
# reported failed.
#
# Rules (acezero/agents/python_language_pod.py, PythonLanguagePod):
#   [R1] When REFACTOR's model call raises (generate_refactor_patch in
#        patch mode, generate_refactor in whole-file mode) any exception
#        other than ForbiddenImportError, run_refactor returns
#        self._refactor_skipped(spec, f"model reply failed: {exc}"): a
#        passing result whose output is
#        "REFACTOR skipped (model reply failed: <exc>); GREEN code kept".
#        The implementation file is unchanged and nothing is pulsed.
#   [R2] The "model reply" gate is still recorded as failed, with str(exc)
#        as its detail, so the build's event log shows what went wrong.
#        The cycle's usage is recorded once (pod.token_usage() gains one
#        entry): _refactor_skipped records it, so the except branch must
#        not record it first.
#   [R3] A ForbiddenImportError keeps today's result: passed False and
#        error "ForbiddenImport: <exc>". A refactor that tries a blocked
#        import is reported, not quietly dropped.
#   [R4] Only the model call is covered. An exception raised after the
#        model has replied (the "model reply" gate already recorded as
#        passed, for example the patcher crashing) is an ACE bug, not a
#        model failure, and keeps today's result: passed False, error
#        str(exc), no failed "model reply" gate added, usage recorded once.
#        (Added 2026-12-17, after the first build: mutation advice showed
#        that no test reached this branch.)
#
# How the steps map onto the code:
#   from unittest.mock import MagicMock
#   from acezero.agents.import_filter import ForbiddenImportError
#   from acezero.agents.language_pod import PhaseResult, PodSpec
#   from acezero.agents.python_language_pod import PythonLanguagePod
#   As tests/test_pod_refactor_patch.py's _setup: tmp_path/src/m.py holds
#   "def total(xs):\n    result = 0\n    for x in xs:\n        result += x\n    return result\n";
#   tmp_path/tests/test_m.py holds "from m import total\n\ndef test_total():\n    assert total([1, 2]) == 3\n";
#   worker = MagicMock(); orchestrator = MagicMock() whose pulse returns
#   PhaseResult(passed=True, output="1 passed"); pod =
#   PythonLanguagePod(worker, tmp_path, orchestrator,
#   use_patch_mode=<patch mode?>); spec = PodSpec(feature_requirement="sum",
#   test_file=tmp_path/tests/test_m.py, implementation_file=tmp_path/src/m.py,
#   cycle_number=1). "the patcher fails with X after the model replies"
#   sets worker.generate_refactor_patch.return_value to
#   "<<<<<<< SEARCH\n    result = 0\n=======\n    result = 0\n>>>>>>> REPLACE\n"
#   and runs REFACTOR inside
#   unittest.mock.patch("acezero.agents.python_language_pod.apply_patch", side_effect=X).
#   "the model call fails with X" sets
#   worker.generate_refactor_patch.side_effect (patch mode) or
#   worker.generate_refactor.side_effect (whole-file mode) to X. "REFACTOR
#   runs" is result = pod.run_refactor(spec).
#
# Pinned text: none. The existing tests of skipped refactors
# (tests/test_pod_refactor_patch.py) check only that "REFACTOR skipped" is
# in the output.
#
# Not in scope: retrying REFACTOR with a smaller reply (patch mode already
# keeps replies short); REFACTOR's prompt size (features/focused_refactor.feature).
#
# Testing strategy: tests/test_refactor_reply_failure.py, mocked worker and
# orchestrator as in tests/test_pod_refactor_patch.py; no model, no sandbox.

Feature: A REFACTOR whose model call fails keeps GREEN's code and the cycle

  @rule-R1
  Scenario: In patch mode a failed model call skips REFACTOR
    Given patch mode
    And the model call fails with RuntimeError("all models exhausted: truncated")
    When REFACTOR runs
    Then result.passed is True
    And result.output == "REFACTOR skipped (model reply failed: all models exhausted: truncated); GREEN code kept"
    And the implementation file is unchanged
    And orchestrator.pulse was not called

  @rule-R1
  Scenario: In whole-file mode a failed model call skips REFACTOR
    Given whole-file mode
    And the model call fails with RuntimeError("all models exhausted: truncated")
    When REFACTOR runs
    Then result.passed is True
    And result.output == "REFACTOR skipped (model reply failed: all models exhausted: truncated); GREEN code kept"
    And the implementation file is unchanged
    And orchestrator.pulse was not called

  @rule-R2
  Scenario: The failed model reply is still recorded, and usage once
    Given patch mode
    And the model call fails with RuntimeError("all models exhausted: truncated")
    When REFACTOR runs
    Then pod.last_gates[-1] == {"gate": "model reply", "passed": False, "detail": "all models exhausted: truncated"}
    And len(pod.token_usage()) == 1

  @rule-R3
  Scenario: A blocked import in REFACTOR is still a failure
    Given patch mode
    And the model call fails with ForbiddenImportError("subprocess")
    When REFACTOR runs
    Then result.passed is False
    And result.error == "ForbiddenImport: subprocess"
    And the implementation file is unchanged

  @rule-R4
  Scenario: An error after the model replied is still a failure
    Given patch mode
    And the patcher fails with RuntimeError("patcher crashed") after the model replies
    When REFACTOR runs
    Then result.passed is False
    And result.error == "patcher crashed"
    And pod.last_gates == [{"gate": "model reply", "passed": True, "detail": ""}]
    And len(pod.token_usage()) == 1
    And the implementation file is unchanged
