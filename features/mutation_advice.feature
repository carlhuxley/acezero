# Part 1 built 2026-12-17 with:
#   ace tdd --feature features/mutation_advice.feature \
#           --impl acezero/utils/mutants.py
# Rebuild with --test tests/test_mutants.py --skip-passed.
#
# A cycle's tests can pass without pinning down the code the cycle wrote.
# In the red_curated_rules build (2026-12-17) RED wrote tests that checked
# the wrong text, and GREEN bent production code to match them; nothing
# in ACE asks the other way round: if this line were wrong, would a test
# fail? Mutation testing asks exactly that. Make a small change (a mutant)
# to a line, run the tests, and if they still pass the mutant "survived":
# no test depends on that line behaving as written.
#
# acezero/ui/watch_page.py has described a "mutation" gate since 0.1.0
# ("checks the tests catch small changes to the lines this cycle wrote"),
# but no gate was ever built. This builds it as advice: it reports the
# survivors and never fails a cycle. Whether it should later feed RED or
# block a cycle depends on how noisy it turns out to be.
#
# Part 1 (built here): acezero/utils/mutants.py, pure, stdlib only.
#   [R1] changed_lines(before: str, after: str) -> frozenset[int]: the
#        1-based numbers of the lines of after that difflib.SequenceMatcher
#        (autojunk=False, over before.splitlines() and after.splitlines())
#        reports as replaced or inserted. Every line when before is "";
#        none when the two are equal.
#   [R2] line_mutants(source: str, lines, *, limit: int = 10) -> list of
#        {"line": int, "description": str, "source": str}. It makes one
#        mutant for each of these, found on a line in lines (a node's line
#        is its first line):
#          - each operator of a comparison swapped: == and !=, < and >=,
#            > and <=, in and not in, is and is not ("`<=` -> `>`");
#          - and/or swapped ("`or` -> `and`");
#          - a `not` removed, keeping its operand ("`not` removed");
#          - True and False swapped ("`False` -> `True`");
#          - an int literal n, not a bool, made n + 1 ("`0` -> `1`");
#          - a return with a value other than None made `return None`
#            ("return value -> `None`").
#        Strings are never changed, so docstrings never are. A bare return
#        and `return None` are left alone.
#   [R3] Order: within a line, by column, then in the order of the list in
#        R2. Across lines, mutants are taken a round at a time: each line's
#        first mutant (lines in ascending order), then each line's second,
#        and so on, until limit are taken or none are left. So every
#        changed line gets a mutant before any gets two, and a smaller
#        limit gives a prefix of a larger one's list.
#   [R4] A mutant's source is source with that one change made in its
#        text: the operator, keyword, literal or returned expression is
#        replaced where it stands (a removed `not` leaves the spaces around
#        it). Every other character is kept, so comments survive and every
#        line keeps its number: a survivor's line is the line in the file.
#        Every mutant's source parses.
#   [R5] Source that does not parse gives []. ValueError when limit is
#        below 1. It is pure and deterministic, reads no file, and imports
#        only ast and difflib.
#   [R6] mutation_report(path: str, survivors) -> str: one line per
#        survivor, "<path>:<line>: <description> survived", joined with
#        "\n", in the order given; "" for none. survivors is a list of
#        dicts with "line" and "description".
#
# Hand-written after the build (glue: ACE's sandbox and CLI):
#   - .ace/config.yaml keys mutation_advice (bool, default false) and
#     mutation_limit (int, default 10), read by acezero/cli/config.py.
#   - PythonLanguagePod.mutation_advice(spec), called by TDDCycleRunner
#     once a cycle's code is final (after REFACTOR, or after GREEN when
#     REFACTOR made no change), and only when the cycle changed the
#     implementation: lines = changed_lines(the implementation at the
#     cycle's start, its final text); for each of line_mutants(final,
#     lines, limit=mutation_limit): the module's own test file
#     (spec.test_file) run once per mutant, with the mutant in place of the
#     implementation. The guard tests of other modules are not run.
#     All the mutants run in one sandbox session (PodmanRunner.run_mutants,
#     through PodmanOrchestrator.run_mutants): the workspace is written
#     once, with acezero/harness/ace_mutate.py and each mutant's source as
#     a file, and that driver runs the tests first against the code as it
#     stands, then once per mutant in its own pytest process, with an
#     import hook that loads the mutant in place of the module. No bandit
#     and no hash check: a mutant swaps an operator or a constant in code
#     that has already passed both. A run that passes is a survivor; one
#     that fails, can't be collected or times out killed its mutant;
#     anything else is an error. When the tests fail without a mutant,
#     nothing is reported (every mutant would be "killed"). A runner
#     without run_mutants (NotImplementedError) falls back to one pulse
#     per mutant. Measured 2026-12-17 on the first real build: about 23 s
#     a mutant as one pulse each (182 files rewritten and bandit-scanned
#     per pulse, on half a CPU).
#   - TDDCycleRunner logs a "mutation_advice" event per cycle: mutants
#     run, killed, errors (a run that could not finish, which kills
#     nothing), survivors ({line, description}), seconds (all the
#     mutants), "skipped" with the reason when the tests failed without a
#     mutant, and gate: {"gate":
#     "mutation", "passed": no survivors, "detail": mutation_report(...)}.
#     The gate is in this event, not in a phase's gate list: mutation runs
#     after REFACTOR, outside any phase, and a separate phase would confuse
#     everything that counts phases. acezero/ui/watch_page.py doesn't show
#     the event yet. Nothing here changes the cycle's outcome or its files,
#     and an exception is logged, never raised.
#   - At the end of a build, `ace tdd` prints the survivors after the lint
#     findings ("Mutation advice: N line(s) no test checks", then
#     "<path>:<line>: <description> survived" each) and logs a
#     build_step "mutation" with them.
#   - Tests: tests/test_mutation_advice_wiring.py, by hand.
#   - Turn it on for this repository, and after a few builds compare the
#     survivors with what review finds: how many point at a real gap in a
#     test, and how many are equivalent mutants (a change that doesn't
#     alter behaviour). That decides whether survivors should go back to
#     RED for one more assertion.
#
# How the steps map onto the code:
#   from acezero.utils.mutants import changed_lines, line_mutants, mutation_report
#   "the module" is the Background's doc string followed by one newline.
#   Each test defines it itself, as a local variable (a test must define
#   every name it uses; a constant another test defined is not there). In
#   the steps, AFTER is the module. "the mutants of lines {a, b}" is
#   line_mutants(AFTER, {a, b}) (limit as stated, else
#   the default); "their lines and descriptions" is
#   [(m["line"], m["description"]) for m in result].
#
# Pinned text: none (a new module).
#
# Not in scope: other languages; mutating code the cycle didn't change;
# arithmetic operators and string literals (later, if the advice proves
# useful); feeding survivors to RED.
#
# Testing strategy: tests/test_mutants.py, plain strings; no files, no
# sandbox.

Feature: Mutants of the lines a cycle changed show which of them no test checks

  Background:
    Given the module:
      ```
      def price(qty, member=False):
          """Price for qty items."""
          if qty <= 0 or not member:
              return 0
          total = qty * 2
          if total >= 100 and member:
              total -= 5
          return total
      ```

  @rule-R1
  Scenario: Only the lines that changed are reported
    Given before is the module with line 6 written as "    if total > 100:"
    Then changed_lines(before, AFTER) == frozenset({6})

  @rule-R1
  Scenario: A new file has every line changed, an unchanged one none
    Then changed_lines("", AFTER) == frozenset(range(1, 9))
    And changed_lines(AFTER, AFTER) == frozenset()

  @rule-R2 @rule-R3
  Scenario: Every kind of mutant on one line, in column order
    Then the mutants of lines {3}, their lines and descriptions, are:
      | line | description      |
      | 3    | `<=` -> `>`      |
      | 3    | `or` -> `and`    |
      | 3    | `0` -> `1`       |
      | 3    | `not` removed    |

  @rule-R2
  Scenario: Return values, booleans and literals elsewhere
    Then the mutants of lines {1, 4, 8}, their lines and descriptions, are:
      | line | description            |
      | 1    | `False` -> `True`      |
      | 4    | return value -> `None` |
      | 8    | return value -> `None` |
      | 4    | `0` -> `1`             |

  @rule-R2
  Scenario: Docstrings and returns of None are never mutated
    Then line_mutants(AFTER, {2}) == []
    And line_mutants("def f():\n    return None\n", {2}) == []
    And line_mutants("def f():\n    return\n", {2}) == []

  @rule-R3
  Scenario: A limit takes one mutant from each line before a second from any
    Then the mutants of lines {3, 6} with limit=4, their lines and descriptions, are:
      | line | description   |
      | 3    | `<=` -> `>`   |
      | 6    | `>=` -> `<`   |
      | 3    | `or` -> `and` |
      | 6    | `and` -> `or` |

  @rule-R4
  Scenario: A mutant is the whole module with one change
    Then line_mutants(AFTER, {3}, limit=1)[0]["source"] is:
      ```
      def price(qty, member=False):
          """Price for qty items."""
          if qty > 0 or not member:
              return 0
          total = qty * 2
          if total >= 100 and member:
              total -= 5
          return total
      ```

  @rule-R4
  Scenario: Every mutant parses
    Then every source in line_mutants(AFTER, set(range(1, 9)), limit=50) parses with ast.parse

  @rule-R5
  Scenario: Source that does not parse has no mutants, and the limit must be positive
    Then line_mutants("def f(:\n", {1}) == []
    And line_mutants(AFTER, {3}, limit=0) raises ValueError

  @rule-R5
  Scenario: The same input gives the same mutants
    Then line_mutants(AFTER, {3, 6}) == line_mutants(AFTER, {3, 6})

  @rule-R6
  Scenario: Survivors are reported one per line
    Then mutation_report("acezero/x.py", [{"line": 3, "description": "`<=` -> `>`"}, {"line": 8, "description": "return value -> `None`"}]) == "acezero/x.py:3: `<=` -> `>` survived\nacezero/x.py:8: return value -> `None` survived"
    And mutation_report("acezero/x.py", []) == ""
