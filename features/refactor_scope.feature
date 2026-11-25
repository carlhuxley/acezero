# Built via:
#   ace tdd --feature features/refactor_scope.feature \
#           --impl acezero/utils/refactor_scope.py \
#           --edit acezero/agents/python_language_pod.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# Real failure this addresses: three builds in a row (patcher_ambiguous_
# locations, tdd_cycle_runner_already_satisfied, import_filter_baseline)
# shipped refactors of code the feature never touched -- _is_abort,
# _is_stagnant, parse_multi_file_blocks, _best_fuzzy_match rewritten or
# renamed -- and each had to be reverted by hand. REFACTOR is shown the
# whole module and told to "refactor for clarity", with no limit on scope,
# so it tidies whatever it sees.
#
# Rule: REFACTOR may only change definitions that this cycle's GREEN
# changed, plus add new definitions and imports. A refactor that touches
# anything else is dropped -- the existing "REFACTOR skipped, GREEN code
# kept" path -- so the cycle still stands.
#
# 1. New pure module acezero/utils/refactor_scope.py (stdlib only: ast):
#
#    changed_units(before: str, after: str) -> set[str]
#      Splits each source into units and returns the names of units whose
#      source text differs, plus units present in only one of the two.
#      Units, from the top-level statements:
#        - a module-level def / async def: its name, e.g. "load"
#        - each def / async def directly in a module-level class body:
#          "Class.method"
#        - the rest of a module-level class (its header, decorators,
#          docstring, class attributes, nested classes): "Class"
#        - every module-level import / from-import together: "<imports>"
#        - every other module-level statement together: "<module>"
#      A unit's text is ast.get_source_segment of its nodes (decorators
#      included for defs and classes), joined with "\n" in source order.
#      Anything nested inside a function belongs to that function's unit.
#      Raises SyntaxError if either source does not parse.
#
#    out_of_scope_changes(cycle_start: str, green: str, refactored: str) -> list[str]
#      scope = changed_units(cycle_start, green)
#      touched = changed_units(green, refactored)
#      Returns sorted(touched - scope - added - {"<imports>"}), where added
#      is the units present in refactored but not in green (a new helper
#      is a legitimate extraction). An empty list means the refactor is in
#      scope. cycle_start may be "" (the module did not exist): every unit
#      of green is then in scope.
#
# 2. Wiring in acezero/agents/python_language_pod.py:
#    - In _run_green_impl, right after existing_impl is read, record it as
#      this file's cycle-start source, keyed by
#      (str(spec.implementation_file), spec.cycle_number), only if no entry
#      exists yet for that key -- GREEN retries in the same cycle must not
#      overwrite it, though a failed retry never changes the file anyway.
#      Store it in a dict attribute initialised in __init__.
#    - In run_refactor, after refactored_code is produced and passes the
#      import filter, and before the pulse: if a cycle-start entry exists
#      for (str(spec.implementation_file), spec.cycle_number), compute
#      out_of_scope_changes(cycle_start, current_code, refactored_code). If
#      it is non-empty, return self._refactor_skipped(spec,
#      f"touched code outside this cycle's change: {', '.join(names)}")
#      without pulsing. If either source fails to parse, skip the check
#      (the pulse reports the real error). With no entry, behave as today.
#
# Out of scope (follow-up): telling the REFACTOR prompt which units are in
# scope (acezero/agents/worker_agent.py), and scoping GREEN itself.
#
# Testing strategy:
# - refactor_scope scenarios are pure string-in, value-out tests.
# - Pod scenarios use tests/test_python_language_pod.py's make_pod helper
#   (MagicMock worker and orchestrator, tmp_path project): write the impl
#   file, run run_green then run_refactor with the same cycle_number, and
#   check orchestrator.pulse calls and the file on disk.
#
# Import as:
#   from acezero.utils.refactor_scope import changed_units, out_of_scope_changes
#   from acezero.agents.python_language_pod import PythonLanguagePod

Feature: REFACTOR only changes what this cycle's GREEN changed
  As the TDD cycle
  I want refactors limited to the code GREEN just wrote
  So that a build never ships unrelated rewrites a human has to revert

  Scenario: Changed functions and methods are reported by qualified name
    Given before is "def a():\n    return 1\n\ndef b():\n    return 2\n\nclass C:\n    def m(self):\n        return 3\n"
    And after is the same with "return 2" changed to "return 20" and "return 3" changed to "return 30"
    When changed_units(before, after) is called
    Then the result is {"b", "C.m"}

  Scenario: Added and removed units are reported
    Given before is "def a():\n    pass\n"
    And after is "def b():\n    pass\n"
    When changed_units(before, after) is called
    Then the result is {"a", "b"}

  Scenario: Class attributes belong to the class unit, imports and constants to their own
    Given before is "import json\n\nLIMIT = 1\n\nclass C:\n    X = 1\n\n    def m(self):\n        pass\n"
    And after is "import json\nimport re\n\nLIMIT = 2\n\nclass C:\n    X = 2\n\n    def m(self):\n        pass\n"
    When changed_units(before, after) is called
    Then the result is {"<imports>", "<module>", "C"}

  Scenario: Identical sources have no changed units
    When changed_units("def a():\n    pass\n", "def a():\n    pass\n") is called
    Then the result is an empty set

  Scenario: A refactor of only the code GREEN changed is in scope
    Given cycle_start is "def a():\n    return 1\n\ndef b():\n    return 2\n"
    And green changes b to "def b():\n    x = 2\n    return x\n"
    And refactored changes b to "def b():\n    return 2\n"
    When out_of_scope_changes(cycle_start, green, refactored) is called
    Then the result is []

  Scenario: A refactor that touches an unrelated function is out of scope
    Given cycle_start is "def a():\n    return 1\n\ndef b():\n    return 2\n"
    And green changes b to "def b():\n    return 3\n"
    And refactored also changes a to "def a():\n    value = 1\n    return value\n"
    When out_of_scope_changes(cycle_start, green, refactored) is called
    Then the result is ["a"]

  Scenario: Extracting a new helper and importing for it is in scope
    Given cycle_start is "def b():\n    return 2\n"
    And green is "def b():\n    return sum([1, 1])\n"
    And refactored is "import math\n\ndef _two():\n    return math.prod([1, 2])\n\ndef b():\n    return _two()\n"
    When out_of_scope_changes(cycle_start, green, refactored) is called
    Then the result is []

  Scenario: Removing a function GREEN didn't touch is out of scope
    Given cycle_start is "def a():\n    pass\n\ndef b():\n    return 2\n"
    And green is "def a():\n    pass\n\ndef b():\n    return 3\n"
    And refactored is "def b():\n    return 3\n"
    When out_of_scope_changes(cycle_start, green, refactored) is called
    Then the result is ["a"]

  Scenario: A new module puts everything GREEN wrote in scope
    When out_of_scope_changes("", "def a():\n    return 1\n", "def a():\n    one = 1\n    return one\n") is called
    Then the result is []

  Scenario: The pod drops an out-of-scope refactor and keeps the GREEN code
    Given the implementation file holds "def a():\n    return 1\n\ndef b():\n    return 2\n"
    And GREEN in cycle 3 returns "def a():\n    return 1\n\ndef b():\n    return 3\n"
    And REFACTOR in cycle 3 returns "def a():\n    value = 1\n    return value\n\ndef b():\n    return 3\n"
    When run_green and then run_refactor are called for cycle 3
    Then run_refactor returns passed True with output containing "touched code outside this cycle's change: a"
    And the orchestrator was pulsed once, for GREEN only
    And the implementation file holds the GREEN code

  Scenario: The pod keeps an in-scope refactor
    Given the implementation file holds "def a():\n    return 1\n\ndef b():\n    return 2\n"
    And GREEN in cycle 3 returns "def a():\n    return 1\n\ndef b():\n    x = 3\n    return x\n"
    And REFACTOR in cycle 3 returns "def a():\n    return 1\n\ndef b():\n    return 3\n"
    When run_green and then run_refactor are called for cycle 3
    Then the orchestrator was pulsed twice
    And the implementation file holds the REFACTOR code

  Scenario: The pod skips the check when GREEN did not run this cycle
    Given the implementation file holds "def a():\n    return 1\n"
    And REFACTOR in cycle 5 returns "def a():\n    one = 1\n    return one\n"
    When run_refactor is called for cycle 5 without a run_green in cycle 5
    Then the orchestrator was pulsed once
