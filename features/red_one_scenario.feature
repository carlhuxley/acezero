# First build (2026-12-24, 12 of 13, $0.15) discarded: it lost its place in
# a doc string holding the other kind of delimiter, was one 150-line
# function, and took this header's stand-in for three quotes literally.
# RED drifted in it too, so the new wording (below) went in before the
# rebuild. Rebuilt the same day: 13 of 14, then the doc string scenario
# alone, $0.14 in all. By hand after it: _filter_example_rows and
# scenario_view split up and shortened, and a file without scenarios.
# Acceptance check below: 25 of 25 tests are for their own scenario, where
# the build that showed the drift left 4 scenarios without one.
# Build with:
#   ace tdd --feature features/red_one_scenario.feature \
#           --impl acezero/utils/scenario_view.py \
#           --test tests/test_scenario_view.py
# The prompts and the build log (below the rules) are written by hand:
# prompts and wiring are glue that ACE's sandbox can't test.
#
# Issue #65. RED can write a test for a different scenario from the one its
# cycle is for. In a 25-scenario build on 2026-12-24 the code already
# handled scenario 7, so RED tested scenario 8's case; in scenario 8 that
# case was taken, so it tested scenario 19's, which the code didn't handle,
# and the cycle failed. Scenario 7's own case has no test.
#
# RED's prompt pulls two ways. It holds the whole feature file and says the
# test should fail, and the planner may describe the scenario as one that
# "already passes ... so it cannot serve as a RED test". Replaying RED for
# scenario 7, 16 times per prompt, it tested the right scenario 11 times as
# things are, 16 when it saw only that scenario, and 16 when it saw them
# all without "should fail". This does both.
#
# This module makes the text RED sees: the feature file with one scenario.
#
# Rules (acezero/utils/scenario_view.py):
#   [R1] scenario_view(feature_text, scenario_name) -> str: feature_text
#        without its other scenarios. Kept, line for line and in order:
#        everything before the first scenario (the header comments with the
#        spec's rules, the Feature line, its description and any
#        Background) and the named scenario's block. A scenario's block is
#        its Scenario line, the unbroken run of tag and comment lines
#        directly above it, and every line after it up to the next block.
#        Trailing blank lines are dropped and the result ends in one "\n".
#        Keywords are read as GherkinFeatureBridge reads them: in any
#        letter case, "Scenario Template:" for "Scenario Outline:" and
#        "Scenarios:" for "Examples:". The work is split into small
#        functions, none with a cyclomatic complexity over 10.
#   [R2] scenario_name is a name as GherkinFeatureBridge gives it. For
#        "<name> [example N]", when no scenario has that whole name, the
#        block is Scenario Outline <name>'s with only its Nth example row:
#        rows are counted from 1 across all of the outline's Examples
#        tables, without their header rows. The table holding the row keeps
#        its "Examples:" line and header row. Any other Examples table is
#        left out, from its "Examples:" line to its last row. Tables under
#        a step are not Examples and are kept.
#   [R3] A line inside a doc string is only text: it never starts a
#        scenario or an Examples table. A doc string opens at a line that
#        starts with three double quotes or three backticks, and closes at
#        the next line that is exactly that same delimiter. A line of the
#        other delimiter inside it is text too.
#   [R4] feature_text is returned unchanged when the scenario can't be told
#        for certain: scenario_name is None or empty, no scenario has that
#        name, more than one has it, or an outline has no Nth row. RED then
#        sees the whole file, as it does today.
#   [R5] It is pure: it reads no file, and imports only the standard
#        library and acezero.utils.
#
# How the steps map onto the code:
#   from acezero.utils.scenario_view import scenario_view
#   Doc strings are the exact text, joined with "\n" and ending in "\n".
#   FEATURE, OUTLINE and QUOTED are module-level constants of the test
#   file. Inside a doc string, \"\"\" is Gherkin's way of writing three
#   double quotes: QUOTED holds the quotes themselves, no backslashes.
#   Build QUOTED as "\n".join([...]) of single-quoted lines, with the
#   delimiter lines '      ' + '"' * 3, never as a triple-quoted string.
#   "imports" are the module names in the ast.Import and ast.ImportFrom
#   nodes of inspect.getsource(acezero.utils.scenario_view). Never open the
#   module by a file path.
#
# Pinned text: none (a new module).
#
# Hand-written after the build, with tests in
# tests/test_red_one_scenario_wiring.py:
#   - WorkerAgent._test_prompt puts scenario_view(spec.gherkin_context,
#     spec.scenario_name) in its "Acceptance criteria" section, headed
#     "Acceptance criteria (Gherkin — this scenario only; use its exact
#     values):" when the view is shorter than the file, and as today when
#     it is not. (prompt_sections matches the words before the bracket.)
#   - Its "It should FAIL against the current code (RED phase). ..."
#     becomes "Test this scenario and no other. If the code already does
#     what it asks, the test will pass, and that is fine: the cycle is
#     recorded as already satisfied. Never reply without a new test."
#   - IncrementalPlanner.next_increment_for_scenario: "Plan ONE failing"
#     loses "failing"; "2. FAIL against the current implementation (RED
#     phase)" becomes "2. Test this scenario and no other, even if the
#     current implementation already passes it"; the feature file in the
#     prompt is the view, headed "The feature file, with only this
#     scenario:". The whole text still goes to _format_codebase_context,
#     which reads the modules it names.
#   - TypeScriptWorkerAgent._test_prompt gets the same view and wording.
#   - spec.gherkin_context itself stays the whole file: the import fix-ups
#     and the trace's spec rules read it.
#   - Build log: a new event kind "test_planned", {"test_name",
#     "description"}, emitted once the planner has answered, so a drifted
#     cycle can be traced (features/build_events.feature R4's KINDS,
#     amended to match).
#   - No config key: showing RED other scenarios has no use to keep.
#
# Not in scope: checking that a finished test holds its scenario's values;
# choosing the next scenario (next_increment, where the planner picks);
# GREEN's and REFACTOR's prompts; features with Rule: blocks, which the
# bridge doesn't read.
#
# Acceptance check, after the wiring: rebuild the 25 detector scenarios of
# the 2026-12-24 build in a scratch copy and count the cycles whose test
# doesn't hold its own scenario's source text. Expect none. That build had
# at least three.
#
# Testing strategy: tests/test_scenario_view.py, plain strings, no model.

Feature: RED sees only the scenario it is writing a test for
  As someone building from a spec
  I want each cycle's test to be for that cycle's scenario
  So that a scenario is never passed or failed on another one's test

  Background:
    Given FEATURE is
      """
      # Rules:
      #   [R1] add(a, b) returns the sum.

      Feature: Sums
        As a clerk

        Background:
          Given a calculator

        @rule-R1
        Scenario: Two numbers
          When add(1, 2) is called
          Then the result is 3

        # Zero is a number too.
        @rule-R1
        Scenario: Zero
          When add(0, 2) is called
          Then the result is 2

      """
    And OUTLINE is
      """
      Feature: Sums

        Scenario Outline: Many
          Given a table
            | a |
          When add(<a>, <b>) is called
          Then the result is <c>

          Examples:
            | a | b | c |
            | 1 | 2 | 3 |
            | 4 | 5 | 9 |

          Examples:
            | a | b | c |
            | 7 | 1 | 8 |

        Scenario: Last
          Then stop
      """

  @rule-R1
  Scenario: The first scenario is shown without the second or its comment
    When scenario_view(FEATURE, "Two numbers") is called
    Then the result is
      """
      # Rules:
      #   [R1] add(a, b) returns the sum.

      Feature: Sums
        As a clerk

        Background:
          Given a calculator

        @rule-R1
        Scenario: Two numbers
          When add(1, 2) is called
          Then the result is 3
      """

  @rule-R1
  Scenario: A later scenario keeps the header, the Background and its own comment
    When scenario_view(FEATURE, "Zero") is called
    Then the result is
      """
      # Rules:
      #   [R1] add(a, b) returns the sum.

      Feature: Sums
        As a clerk

        Background:
          Given a calculator

        # Zero is a number too.
        @rule-R1
        Scenario: Zero
          When add(0, 2) is called
          Then the result is 2
      """

  @rule-R2
  Scenario: An outline is shown with only the row of this cycle
    When scenario_view(OUTLINE, "Many [example 2]") is called
    Then the result is
      """
      Feature: Sums

        Scenario Outline: Many
          Given a table
            | a |
          When add(<a>, <b>) is called
          Then the result is <c>

          Examples:
            | a | b | c |
            | 4 | 5 | 9 |
      """

  @rule-R2
  Scenario: Rows are counted across Examples tables
    When scenario_view(OUTLINE, "Many [example 3]") is called
    Then the result contains "| 7 | 1 | 8 |", and one of its lines is exactly "      | a |"
    And it contains "Examples:" once and "| a | b | c |" once
    And it contains neither "| 1 | 2 | 3 |", "| 4 | 5 | 9 |" nor "Last"

  @rule-R3
  Scenario: A scenario quoted in a doc string is text
    Given QUOTED is
      """
      Feature: F

        Scenario: Outer
          Given text
            \"\"\"
            ```
            Scenario: Inner
            Examples:
            \"\"\"
          Then done

        Scenario: Next
          Then stop
      """
    When scenario_view(QUOTED, "Outer") is called
    Then the result contains "Scenario: Inner", "Examples:" and "Then done", and does not contain "Scenario: Next"
    And scenario_view(QUOTED, "Inner") is QUOTED

  @rule-R1
  Scenario: Keywords are read in any case, with their other names
    Given OTHER is OUTLINE with "Scenario Outline:" replaced by "scenario template:" and "Examples:" by "Scenarios:"
    When scenario_view(OTHER, "Many [example 3]") is called
    Then the result contains "scenario template: Many", "Scenarios:" once and "| 7 | 1 | 8 |"
    And it contains neither "| 1 | 2 | 3 |" nor "Last"

  @rule-R4
  Scenario Outline: The whole file is shown when the scenario is not certain
    When scenario_view(OUTLINE, <name>) is called
    Then the result is OUTLINE

    Examples:
      | name                |
      | None                |
      | ""                  |
      | "Missing"           |
      | "Many [example 4]"  |
      | "Many [example 0]"  |
      | "Last [example 1]"  |

  @rule-R4
  Scenario: A file without scenarios is shown whole
    When scenario_view("Feature: Empty\n", "Zero") is called
    Then the result is "Feature: Empty\n"

  @rule-R4
  Scenario: Two scenarios with one name are not told apart
    Given TWICE is FEATURE with "Scenario: Zero" replaced by "Scenario: Two numbers"
    When scenario_view(TWICE, "Two numbers") is called
    Then the result is TWICE

  @rule-R5
  Scenario: The module is pure
    Then every module it imports is in the standard library or starts with "acezero.utils"
