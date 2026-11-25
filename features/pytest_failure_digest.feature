# Built 2026-11-09 via `ace tdd --feature features/pytest_failure_digest.feature
#   --impl acezero/utils/pytest_digest.py --model openrouter/openai/gpt-6-luna-pro`
#   (6/6 scenarios), then part 2 by hand. Review fixed one gap against [R2]:
#   any line starting "E" (e.g. "Exception ...") ended the location search,
#   not only "E " lines; tests/test_pytest_digest.py now covers it.
# Part 3 (failing frame's locals, [R6]-[R7]) built 2026-11-12 on gpt-6-luna-pro
#   (3/3, the last scenario added after the first build kept bare "E"
#   lines). --showlocals added to the sandbox's pytest command by hand the
#   same day. Built with:
#   ace tdd --feature features/pytest_failure_digest.feature \
#     --impl acezero/utils/pytest_digest.py \
#     --scenario "A failing frame's locals are kept after its E lines" \
#     --scenario "Locals are left out, last first, before anything else is cut" \
#     --scenario "A bare E line is still left out when locals are kept" \
#     --model openrouter/openai/gpt-6-luna-pro
#   then part 3's glue by hand.
#
# A failed GREEN attempt's recorded message says which tests failed and
# why, not only how many.
#
# Today (checked 2026-11-09): attempt_error (acezero/agents/
# tdd_cycle_runner.py) records a test failure as {"type": "TEST_FAILED",
# "message": <the last 500 characters of pytest's output>}, since pytest
# prints its summary last. CYCLE_COMPLETED's attempt_errors carries it to
# the audit log, and `ace tdd`'s progress line names its type. But pytest
# prints the failures before the warnings summary, so with warnings in the
# output the last 500 characters are warnings and the summary line alone.
# features/cycle_progress.feature's build (2026-11-08): scenario "A passed
# cycle shows its time, attempts and cost" failed all three GREEN attempts,
# and each recorded message was a Pydantic deprecation warning, the
# warnings docs link, "FAILED tests/test_progress.py::test_cycle_finished_
# formats_passed_cycle_with_time_attempt_and_cost" and "1 failed, 3
# passed, 9 warnings in 1.37s". Why it failed was not recorded anywhere.
#
# The sandbox runs `pytest -v --tb=short` (acezero/agents/podman_runner.py).
# Its output for two failures, one test passing, with warnings
# (pytest 9.1, checked 2026-11-09; the header and warning paths cut):
#
#   =================================== FAILURES ===================================
#   _________________________________ test_strips __________________________________
#   test_x.py:9: in test_strips
#       assert result == "hi-there"
#   E   AssertionError: assert 'hi,-there!' == 'hi-there'
#   E
#   E     - hi-there
#   E     + hi,-there!
#   __________________________________ test_boom ___________________________________
#   test_x.py:11: in test_boom
#       {}["missing"]
#   E   KeyError: 'missing'
#   =============================== warnings summary ===============================
#   test_x.py::test_ok
#     test_x.py:4: DeprecationWarning: old api
#   =========================== short test summary info ============================
#   FAILED test_x.py::test_strips - AssertionError: assert 'hi,-there!' == 'hi-th...
#   FAILED test_x.py::test_boom - KeyError: 'missing'
#   =================== 2 failed, 1 passed, 2 warnings in 0.02s ====================
#
# A module that fails to import shows under ERRORS instead, as a block
# named "ERROR collecting test_y.py" whose traceback ends
# "test_y.py:1: in <module>" and "E   ModuleNotFoundError: ...", and the
# last line is "=============================== 1 error in 0.09s ===".
#
# 1. acezero/utils/pytest_digest.py: pure, standard library only.
#    failure_digest(output: str, limit: int) -> str, limit at least 200.
#      [R1] A heading is a line that, stripped, is one or more "=", a
#           space, some text, a space and one or more "=". A section runs
#           from a heading whose text is "FAILURES" or "ERRORS" to the
#           next heading or the end of the output. Only these sections
#           are read for [R2].
#      [R2] In those sections, a line that, stripped, is one or more "_",
#           a space, a name, a space and one or more "_" starts a block
#           with that name. Each block gives, in order: the line "<name>",
#           or "<name> (<path>:<n>)" when a line before the block's first
#           "E" line starts "<path>:<n>: in " (path without spaces, the
#           last such line); then each of its lines that starts "E ",
#           right-stripped, leaving out any that are just "E" once
#           stripped.
#      [R3] The summary is the text of the last heading in the whole
#           output whose text contains " failed" or " error"; there may be
#           none.
#      [R4] The digest is the blocks' lines, in order, then the summary,
#           joined with "\n". When that is over limit characters, the
#           blocks' part is cut to its first limit - len(summary) - 2
#           characters followed by "…", so the summary is always whole;
#           with no summary, the digest is cut to its first limit - 1
#           characters and "…".
#      [R5] When the output has no FAILURES or ERRORS section, or those
#           sections have no blocks, the digest is the last limit
#           characters of the output, as attempt_error records today.
#
# 2. Hand-written after the build (glue):
#    - attempt_error's TEST_FAILED message is
#      failure_digest(result.output, _ATTEMPT_MESSAGE_LIMIT); its docstring
#      says so. Other types keep the start of their error.
#    - IterativeTDDRunner's progress detail for a failed cycle
#      (_failure_detail): when the last attempt error is TEST_FAILED and
#      its message has an "E " line, the first one, without the "E" and
#      the spaces after it, follows the type: "GREEN phase failed
#      (TEST_FAILED: AssertionError: assert 'hi,-there!' == 'hi-there')".
#    - tests/test_red_guard_wiring.py keeps passing unchanged: its
#      TEST_FAILED outputs have no FAILURES section ([R5]). Add one test
#      there that a real -v --tb=short output with warnings records its
#      digest, and one in tests/test_cycle_progress_wiring.py for the
#      detail.
#
# Not in scope: _refactor_failure's last 3000 characters, and the GREEN
# retry prompt, which already carries the whole output.
#
# Testing strategy: outputs as multi-line strings shaped like the sample
# above; whole-string comparisons.
#
# 3. The failing frame's locals (2026-11-12).
#
# Today (checked 2026-11-12): a failed test shows the failing line and its
# "E" lines, never the values involved. pre_build_check's scenario "ace
# tdd reports the check" failed twice on a MagicMock: the CLI tests' fake
# result had no pre_build_error set, so result.pre_build_error was a
# truthy MagicMock and `ace tdd` took the failed-check path in 24 guard
# tests. GREEN saw only which assertions failed, never that value.
#
# With --showlocals added, `pytest -v --tb=short` prints the locals of the
# frame that raised, after its E lines, each indented 8 spaces as
# f"{name:<10} = {repr}" (repr cut by pytest; checked with pytest 9.1,
# 2026-11-12):
#
#   ____________________________________ test_a ____________________________________
#   test_x.py:7: in test_a
#       report(MagicMock())
#   test_x.py:5: in report
#       assert err is None, "check should pass"
#   E   AssertionError: check should pass
#   E   assert <MagicMock name='mock.pre_build_error' id='1364'> is None
#           count      = 3
#           err        = <MagicMock name='mock.pre_build_error' id='1364'>
#           result     = <MagicMock id='1363'>
#
#   [R6] A locals line is a line in a block, after the block's first "E "
#        line, that starts with 8 spaces and, after them, is a Python
#        identifier, one or more spaces, "= " and anything. [R2]'s block
#        lines become its "E " lines and its locals lines, in output
#        order, each right-stripped (locals lines keep their 8 spaces).
#   [R7] When the digest is over limit and has locals lines, they are left
#        out one at a time, starting with the last block's last one, until
#        the digest fits or none is left; [R4] then applies to what
#        remains. Test names, locations and "E " lines are never left out
#        for locals' sake.
#
# Glue, by hand after the build:
#   - acezero/agents/podman_runner.py, send_pulse: "--showlocals" after
#     "--tb=short". One test in tests/test_podman_runner.py (real podman,
#     shared_podman_runner): a failing pulse's stdout has a locals line for
#     a local of the failing test.
#   - The GREEN retry prompt already carries the whole output, so GREEN sees
#     the locals with no further change; attempt_error's 500-character
#     message keeps them when they fit ([R7]).
#   - tests/test_red_failure_classifier.py, tests/test_red_guard_wiring.py
#     and the digest's own tests keep passing unchanged.
#
# Not in scope: locals of frames other than the one that raised (pytest's
# short style prints only those); TypeScript and Go runners.

Feature: A failed test run is recorded by what failed and why
  As someone finding out why a cycle failed
  I want each failed GREEN attempt to record its failing tests' locations and assertion lines
  So that the reason survives pytest's warnings at the end of the output

  @rule-R1 @rule-R2 @rule-R3
  Scenario: Failures are read from the FAILURES section, past the warnings
    Given the output
      """
      test_x.py::test_ok PASSED
      =================================== FAILURES ===================================
      _________________________________ test_strips __________________________________
      test_x.py:9: in test_strips
          assert result == "hi-there"
      E   AssertionError: assert 'hi,-there!' == 'hi-there'
      E
      E     - hi-there
      __________________________________ test_boom ___________________________________
      test_x.py:11: in test_boom
          {}["missing"]
      E   KeyError: 'missing'
      =============================== warnings summary ===============================
      test_x.py::test_ok
        test_x.py:4: DeprecationWarning: old api
      E   not a failure line
      =========================== short test summary info ============================
      FAILED test_x.py::test_strips - AssertionError: assert 'hi,-there!' == 'hi-th...
      =================== 2 failed, 1 passed, 2 warnings in 0.02s ====================
      """
    When failure_digest is called with limit 500
    Then the digest is
      """
      test_strips (test_x.py:9)
      E   AssertionError: assert 'hi,-there!' == 'hi-there'
      E     - hi-there
      test_boom (test_x.py:11)
      E   KeyError: 'missing'
      2 failed, 1 passed, 2 warnings in 0.02s
      """

  @rule-R1 @rule-R2 @rule-R3
  Scenario: A module that fails to import is read from the ERRORS section
    Given the output
      """
      ==================================== ERRORS ====================================
      __________________________ ERROR collecting test_y.py __________________________
      Traceback:
      /usr/lib/python3.12/importlib/__init__.py:90: in import_module
          return _bootstrap._gcd_import(name[level:], package, level)
      test_y.py:1: in <module>
          from slugify_nope import slugify
      E   ModuleNotFoundError: No module named 'slugify_nope'
      =========================== short test summary info ============================
      ERROR test_y.py
      !!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
      =============================== 1 error in 0.09s ===============================
      """
    When failure_digest is called with limit 500
    Then the digest is
      """
      ERROR collecting test_y.py (test_y.py:1)
      E   ModuleNotFoundError: No module named 'slugify_nope'
      1 error in 0.09s
      """

  @rule-R2
  Scenario: A block with no location or E lines still names its test
    Given the output
      """
      =================================== FAILURES ===================================
      ___________________________________ test_a ____________________________________
      something went wrong
      ___________________________________ test_b ____________________________________
      E   ValueError: bad
      ================================ 2 failed in 0.01s =============================
      """
    When failure_digest is called with limit 500
    Then the digest is
      """
      test_a
      test_b
      E   ValueError: bad
      2 failed in 0.01s
      """

  @rule-R4
  Scenario: A long digest is cut before the summary, which stays whole
    Given an output whose FAILURES section has one block "test_long" with 40 lines "E   assert 1234567890 == 0"
    And whose last line is "================ 1 failed in 0.50s ================"
    When failure_digest is called with limit 200
    Then the digest is 200 characters long
    And it starts "test_long\nE   assert 1234567890 == 0"
    And it ends "…\n1 failed in 0.50s"

  @rule-R4
  Scenario: Without a summary the whole digest is cut
    Given an output whose FAILURES section has one block "test_long" with 40 lines "E   assert 1234567890 == 0" and no heading after it
    When failure_digest is called with limit 200
    Then the digest is the first 199 characters of the uncut digest followed by "…"

  @rule-R5
  Scenario: Output without a failures section keeps its end, as today
    Given the outputs "1 failed: assert 0 == 4" and 600 "y" characters followed by " 1 failed"
    And an output with a FAILURES heading but no block
    When failure_digest is called on each with limit 500
    Then the first digest is "1 failed: assert 0 == 4"
    And the second is the last 500 characters of its output
    And the third is the last 500 characters of its output, or all of it when shorter

  @rule-R6
  Scenario: A failing frame's locals are kept after its E lines
    Given the output
      """
      =================================== FAILURES ===================================
      ____________________________________ test_a ____________________________________
      test_x.py:7: in test_a
          report(MagicMock())
      test_x.py:5: in report
          assert err is None, "check should pass"
      E   AssertionError: check should pass
      E   assert <MagicMock name='mock.pre_build_error' id='1364'> is None
              count      = 3
              err        = <MagicMock name='mock.pre_build_error' id='1364'>
              result     = <MagicMock id='1363'>
      ____________________________________ test_b ____________________________________
      test_y.py:4: in test_b
          assert x["k"] == 2
      E   assert 1 == 2
              a_very_long_local_name = [0, 1, 2, 3, 4, 5, ...]
              x          = {'k': 1}
          not a local, only 4 spaces = 1
      =========================== short test summary info ============================
      FAILED test_x.py::test_a - AssertionError: check should pass
      ============================== 2 failed in 0.05s ===============================
      """
    When failure_digest is called with limit 2000
    Then the digest is
      """
      test_a (test_x.py:5)
      E   AssertionError: check should pass
      E   assert <MagicMock name='mock.pre_build_error' id='1364'> is None
              count      = 3
              err        = <MagicMock name='mock.pre_build_error' id='1364'>
              result     = <MagicMock id='1363'>
      test_b (test_y.py:4)
      E   assert 1 == 2
              a_very_long_local_name = [0, 1, 2, 3, 4, 5, ...]
              x          = {'k': 1}
      2 failed in 0.05s
      """

  @rule-R7
  Scenario: Locals are left out, last first, before anything else is cut
    Given the output
      """
      =================================== FAILURES ===================================
      ____________________________________ test_a ____________________________________
      test_x.py:5: in test_a
          assert value == 2
      E   assert 1 == 2
              first      = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'
              second     = 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb'
              third      = 'ccccccccccccccccccccccccccccccccccccc'
      ============================== 1 failed in 0.01s ===============================
      """
    When failure_digest is called with limit 150
    Then the digest is
      """
      test_a (test_x.py:5)
      E   assert 1 == 2
              first      = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'
      1 failed in 0.01s
      """
    When failure_digest is called with limit 56
    Then the digest is
      """
      test_a (test_x.py:5)
      E   assert 1 == 2
      1 failed in 0.01s
      """

  @rule-R2 @rule-R6
  Scenario: A bare E line is still left out when locals are kept
    # Added 2026-11-12: the first build of part 3 kept bare "E" lines,
    # which [R2] leaves out; no scenario covered them.
    Given the output
      """
      =================================== FAILURES ===================================
      ____________________________________ test_a ____________________________________
      test_x.py:3: in test_a
          assert f() == {'a': 1}
      E   AssertionError: assert {} == {'a': 1}
      E   
      E     Right contains 1 more item
              x          = 5
      ============================== 1 failed in 0.01s ===============================
      """
    When failure_digest is called with limit 2000
    Then the digest is
      """
      test_a (test_x.py:3)
      E   AssertionError: assert {} == {'a': 1}
      E     Right contains 1 more item
              x          = 5
      1 failed in 0.01s
      """
