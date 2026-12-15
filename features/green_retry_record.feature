# Build with:
#   ace tdd --feature features/green_retry_record.feature \
#           --impl acezero/agents/python_language_pod.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# Issue #26, part 2a of 3: GREEN retries can't see their previous attempt,
# so at temperature 0 they repeat it. Part 1
# (features/green_retry_prompt.feature) taught WorkerAgent.generate_patch and
# generate_implementation to take previous_attempts (unified diffs, oldest
# first). This part adds the pod's record of failed attempts, as two small
# methods and one reset. Part 2b (features/green_retry_attempts.feature)
# then calls them from _run_green_impl.
#
# Why separate: _run_green_impl is 131 lines and capped at 135
# (features/pod_phase_events.feature [R6] and [R11], pinned by
# tests/test_pod_phase_events.py). Two builds that changed it and added the
# logic in one go put the logic inline and broke the cap.
#
# Today (checked 2026-12-10), acezero/agents/python_language_pod.py:
# - PythonLanguagePod.__init__ sets self._patch_failure_counts,
#   self._patch_failure_cycles and self._patch_last_error, dicts keyed by
#   file_key (str(spec.implementation_file)).
# - _patch_mode_for_cycle(spec, existing_impl) -> (file_key, use_patch)
#   resets them when a new cycle starts for file_key, inside
#   `if self._patch_failure_cycles.get(file_key) != spec.cycle_number:`.
#
# acezero/agents/python_language_pod.py, PythonLanguagePod:
#   [R1] __init__ sets self._green_attempt_diffs: dict[str, list[str]] = {}
#        next to self._patch_last_error. _patch_mode_for_cycle empties it
#        for file_key when a new cycle starts, with one line,
#        self._green_attempt_diffs.pop(file_key, None), inside the existing
#        new-cycle `if`. Nothing else in _patch_mode_for_cycle changes, and
#        it returns what it returns today.
#   [R2] _record_green_attempt(self, spec, file_key, existing_impl,
#        impl_code, result) -> None. When result.passed, it removes
#        file_key's list (pop with a default). Otherwise it appends to
#        file_key's list (creating it) the diff
#        "".join(difflib.unified_diff(original, proposed,
#        fromfile=f"a/{name}", tofile=f"b/{name}")),
#        name = spec.implementation_file.name, where original and proposed
#        are [line + "\n" for line in <text>.splitlines()] of existing_impl
#        and impl_code. Every line ends in "\n" because WorkerAgent strips
#        a whole-file reply while files on disk end with a newline: with
#        keepends lines, an unchanged last line shows as removed and re-added,
#        and a last line without a newline runs into the next diff line.
#        Add `import difflib` to the module's imports.
#   [R3] _previous_attempts_kwargs(self, file_key) -> dict returns {} when
#        file_key has no recorded diffs, else
#        {"previous_attempts": list(<its diffs>)}: a new list each call, so a
#        caller changing it changes nothing recorded.
#   [R4] Each new method has at most 1 branch (one if or one conditional
#        expression) and a one-sentence docstring. Calling them from
#        _run_green_impl is part 2b, whose size-cap scenario checks
#        _run_green_impl and _run_multi_file_green.
#
# Tests (tests/test_green_retry_record.py) call the methods directly:
# - from acezero.agents.language_pod import PhaseResult and
#   make_patch_pod, spec from tests.test_python_language_pod
#   (make_patch_pod(tmp_path) builds a PythonLanguagePod; spec(tmp_path,
#   cycle=N) is a PodSpec whose implementation_file is
#   tmp_path/"src"/"order.py"; nothing needs writing to disk).
# - FAILED = PhaseResult(passed=False, output="1 failed", error=None) and
#   PASSED = PhaseResult(passed=True, output="1 passed", error=None).
# - KEY = str(spec(tmp_path).implementation_file).
# - D1, the diff of "def foo():\n    return 1\n" to
#   "def foo():\n    return 2\n":
#   "--- a/order.py\n+++ b/order.py\n@@ -1,2 +1,2 @@\n def foo():\n-    return 1\n+    return 2\n"
# - D2, the diff of "" to "def foo():\n    return 99\n":
#   "--- a/order.py\n+++ b/order.py\n@@ -0,0 +1,2 @@\n+def foo():\n+    return 99\n"
#
# Not in scope: calling the methods from GREEN (part 2b); multi-file GREEN.

Feature: The pod records failed GREEN attempts
  As someone running ace tdd
  I want the pod to keep the changes that already failed in a cycle
  So that a later GREEN attempt can be shown them

  @rule-R3
  Scenario: Nothing recorded gives no keyword arguments
    Given a patch-mode pod
    Then _previous_attempts_kwargs(KEY) returns {}

  @rule-R2 @rule-R3
  Scenario: A failed attempt is recorded as a diff
    Given a patch-mode pod
    When _record_green_attempt(spec(tmp_path, cycle=2), KEY, "def foo():\n    return 1\n", "def foo():\n    return 2\n", FAILED) is called
    Then _previous_attempts_kwargs(KEY) returns {"previous_attempts": [D1]}

  @rule-R2
  Scenario: A stripped whole-file reply is diffed as if it ended with a newline
    Given a patch-mode pod
    When _record_green_attempt(spec(tmp_path, cycle=2), KEY, "def foo():\n    return 1\n", "def foo():\n    return 2", FAILED) is called
    Then _previous_attempts_kwargs(KEY) returns {"previous_attempts": [D1]}

  @rule-R2
  Scenario: A last line without a newline does not run into the next diff line
    Given a patch-mode pod
    When _record_green_attempt(spec(tmp_path, cycle=2), KEY, "def foo():\n    return 1", "def foo():\n    return 2", FAILED) is called
    Then _previous_attempts_kwargs(KEY) returns {"previous_attempts": [D1]}

  @rule-R2 @rule-R3
  Scenario: Failed attempts are kept oldest first
    Given a patch-mode pod
    When _record_green_attempt is called with ("def foo():\n    return 1\n", "def foo():\n    return 2\n", FAILED) and then with ("", "def foo():\n    return 99\n", FAILED), both for spec(tmp_path, cycle=2) and KEY
    Then _previous_attempts_kwargs(KEY) returns {"previous_attempts": [D1, D2]}

  @rule-R2
  Scenario: A passing attempt clears the record
    Given a patch-mode pod
    When _record_green_attempt records D1 with FAILED and then is called with PASSED for the same KEY
    Then _previous_attempts_kwargs(KEY) returns {}

  @rule-R3
  Scenario: The returned list is a copy
    Given a patch-mode pod that has recorded D1 for KEY
    When the list in _previous_attempts_kwargs(KEY)["previous_attempts"] is appended "x"
    Then _previous_attempts_kwargs(KEY) still returns {"previous_attempts": [D1]}

  @rule-R2 @rule-R3
  Scenario: Records are kept per file
    Given a patch-mode pod that has recorded D1 for KEY
    Then _previous_attempts_kwargs("other.py") returns {}

  @rule-R1
  Scenario: A new cycle empties the record
    Given a patch-mode pod
    And _patch_mode_for_cycle(spec(tmp_path, cycle=2), "def foo():\n    return 1\n") has been called
    And D1 has been recorded for KEY
    When _patch_mode_for_cycle(spec(tmp_path, cycle=3), "def foo():\n    return 1\n") is called
    Then _previous_attempts_kwargs(KEY) returns {}

  @rule-R1
  Scenario: The same cycle keeps the record
    Given a patch-mode pod
    And _patch_mode_for_cycle(spec(tmp_path, cycle=2), "def foo():\n    return 1\n") has been called
    And D1 has been recorded for KEY
    When _patch_mode_for_cycle(spec(tmp_path, cycle=2), "def foo():\n    return 1\n") is called again
    Then _previous_attempts_kwargs(KEY) returns {"previous_attempts": [D1]}

  @rule-R4
  Scenario: The new methods stay small
    Given acezero/agents/python_language_pod.py parsed with ast
    Then _record_green_attempt and _previous_attempts_kwargs each contain at most 1 ast.If or ast.IfExp node
    And each has a docstring
