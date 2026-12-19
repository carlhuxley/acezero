# Built 2026-12-19 via:
#   ace tdd --feature features/mutation_recheck.feature \
#           --impl acezero/utils/mutants.py \
#           --test tests/test_mutation_recheck.py
# Rebuild with --test tests/test_mutation_recheck.py --skip-passed.
#
# features/mutation_advice.feature runs mutants of the lines each cycle
# wrote, against that cycle's tests, and lists the survivors at the end of
# the build. A later cycle's tests often kill an earlier cycle's survivor,
# so the list overstates: in every build of 2026-12-17 to 2026-12-19
# (focused_view, refactor_reply_failure, extract_code_unfenced,
# refactor_scope_prompt, phase_routing) each survivor checked by hand died
# against the final tests.
#
# This adds a recheck at the end of the build: each survivor's mutant is
# made again in the final module and run against the final tests. Lines
# move between cycles, so a survivor carries its line's text and the
# mutant is found again by that text, not by its old line number.
#
# For now the recheck runs beside the per-cycle advice, which stays as it
# is ("shadow" mode): the end-of-build report gives both counts and the
# time each took, so ten or more builds can show whether the per-cycle
# runs are worth keeping before anything is removed.
#
# Rules (acezero/utils/mutants.py, a new function):
#   recheck_plan(source, survivors) -> list[dict]. survivors is a list of
#   {"line": int, "description": str, "text": str}: where a mutant
#   survived in a cycle, and that line's text then. One dict per survivor,
#   in order: {"line", "description", "text", "source"}.
#   [R1] The survivor's line is found in source by its text: the lines
#        of source whose text, stripped, equals the survivor's text,
#        stripped. Of those, the one nearest the survivor's old line
#        number is used; on a tie, the lower number. "line" is that line's
#        number in source, and "source" is the mutant line_mutants makes
#        there with the survivor's description.
#   [R2] When several survivors name the same line and description (a
#        line with two `and`s), each takes the next mutant line_mutants
#        makes there with that description, in line_mutants' order.
#   [R3] When no line of source has the survivor's text, or the found line
#        has no mutant left with that description, "line" and "source"
#        are None: the line was rewritten since, and there is nothing to
#        run.
#   [R4] "description" and "text" are the survivor's own. The result has
#        one entry per survivor, even when two survivors are identical.
#   It is pure (no file, no sandbox) and calls line_mutants(source,
#   {line}, limit=1000) for each line it uses.
#
# Glue, by hand (tests/test_mutation_recheck_wiring.py):
#   - PythonLanguagePod.mutation_advice records "text" (the survivor's line
#     of the cycle's final code) with each finding, and the cycle's spec
#     per implementation file.
#   - PythonLanguagePod.recheck_mutations() makes recheck_plan of each
#     implementation file's findings against its final code, runs the
#     mutants with a source in one session against that file's test file
#     (as mutation_advice does), and returns {"findings": the survivors
#     still alive, with their new line, "killed": count, "gone": count,
#     "errors": count, "seconds": time}. None when there are no findings.
#   - `ace tdd` prints the per-cycle count, then "still unchecked by the
#     final tests: N" and only those N, and records both lists and both
#     times in its "mutation" finish step.
#
# How the steps map onto the code:
#   from acezero.utils.mutants import recheck_plan
#   Each scenario writes its source and survivors out in full; the test
#   file defines no constants.
#
# Pinned text: none.
#
# Testing strategy: tests/test_mutation_recheck.py, plain values, no
# sandbox.

Feature: Recheck a build's mutation survivors against its final tests

  @rule-R1 @rule-R4
  Scenario: A survivor is found again on its moved line
    Given the result of recheck_plan("X = 1\n\n\ndef f(a, b):\n    return a == b\n", [{"line": 2, "description": "`==` -> `!=`", "text": "    return a == b"}])
    Then result[0]["line"] == 5
    And result[0]["source"] == "X = 1\n\n\ndef f(a, b):\n    return a != b\n"
    And result[0]["description"] == "`==` -> `!=`"
    And result[0]["text"] == "    return a == b"

  @rule-R1
  Scenario: Of two lines with the same text the nearest is used
    Given the result of recheck_plan("def f(a, b):\n    return a == b\n\n\ndef g(a, b):\n    return a == b\n", [{"line": 5, "description": "`==` -> `!=`", "text": "return a == b"}])
    Then result[0]["line"] == 6

  @rule-R1
  Scenario: A tie goes to the lower line
    Given the result of recheck_plan("def f(a, b):\n    return a == b\n\n\ndef g(a, b):\n    return a == b\n", [{"line": 4, "description": "`==` -> `!=`", "text": "return a == b"}])
    Then result[0]["line"] == 2

  @rule-R2
  Scenario: Two survivors on one line with one description take its mutants in turn
    Given the result of recheck_plan("def h(x):\n    return x > 0 and x < 9 and x != 5\n", [{"line": 2, "description": "`and` -> `or`", "text": "return x > 0 and x < 9 and x != 5"}, {"line": 2, "description": "`and` -> `or`", "text": "return x > 0 and x < 9 and x != 5"}])
    Then len(result) == 2
    And result[0]["source"] != result[1]["source"]
    And result[0]["line"] == 2 and result[1]["line"] == 2

  @rule-R3
  Scenario: A rewritten line has nothing to run
    Given the result of recheck_plan("def f(a, b):\n    return a is b\n", [{"line": 2, "description": "`==` -> `!=`", "text": "return a == b"}])
    Then result[0]["line"] is None
    And result[0]["source"] is None

  @rule-R3
  Scenario: A line with no mutant left for the description has nothing to run
    Given the result of recheck_plan("def f(a, b):\n    return a == b\n", [{"line": 2, "description": "`<` -> `>=`", "text": "return a == b"}])
    Then result[0]["source"] is None

  @rule-R4
  Scenario: No survivors, no plan
    Then recheck_plan("X = 1\n", []) == []
