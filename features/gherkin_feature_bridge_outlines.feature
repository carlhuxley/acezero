# Built via:
#   ace tdd --feature features/gherkin_feature_bridge_outlines.feature \
#           --impl acezero/agents/gherkin_feature_bridge.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# Real failure this addresses: in the import_filter_baseline build, ACE
# tested one row of each Scenario Outline and the code broke the spec on
# six untested rows (bare `import os`, `from os.path import ...`,
# `from os import sep`, ...), all fixed by hand. Cause:
# GherkinFeatureBridge.parse never reads Examples tables. An outline
# becomes ONE ScenarioSpec whose steps still contain "<code>"
# placeholders, so it gets one cycle, and RED is told to append exactly
# one new test. The rows reach the model only inside the raw feature text.
#
# Fix: expand outlines at parse time, the way Cucumber does -- one
# ScenarioSpec per Examples row, placeholders filled in. Each row then gets
# its own cycle and its own test. Rows the implementation already handles
# end as "already satisfied" (TDDCycleRunner), so later rows cost
# a RED call, not a GREEN.
#
# Change, in acezero/agents/gherkin_feature_bridge.py only (stdlib, no new
# dependency):
#   - A scenario introduced by "Scenario Outline:" or "Scenario Template:"
#     collects its Examples tables: each "Examples:" or "Scenarios:" line
#     starts a table; its following lines that start with "|" are rows,
#     the first being the header. Blank lines and tag lines ("@...")
#     between them are skipped. A table ends at the next line that is not
#     a row, blank or tag. Multiple Examples tables add their rows in order.
#   - Cells: the text between unescaped "|" characters, stripped. "\|"
#     becomes "|". No other escape is processed: "\n" in a cell stays the
#     two characters backslash and n, because our features put Python
#     string literals like "import os\nos.system('x')" in cells, inside
#     quoted step text.
#   - Each row becomes ScenarioSpec(name=f"{outline name} [example {k}]",
#     steps=...) with k counting from 1 across all of the outline's tables,
#     and every "<header>" in every step replaced by that row's cell.
#     A placeholder with no matching column is left as written.
#   - A row whose cell count differs from its header's raises ValueError
#     naming the outline and the row's 1-based line number in the file.
#   - An outline with no Examples rows stays one ScenarioSpec, unexpanded,
#     as today.
#   - "|" lines in a plain Scenario (step data tables) are not Examples and
#     stay ignored, as today.
#   - Expanded scenarios take the outline's place in file order.
#
# Doc strings (same module). Today a doc string's lines are read one by
# one, so a "Scenario:" or "Feature:" line inside one is taken as real --
# drafting this very feature, an embedded example outline became a
# scenario and changed the title -- and its text never reaches a step
# (the Background of features/patcher_ambiguous_locations.feature was
# dropped this way). Gherkin rules, as Cucumber applies them:
#   - A line whose stripped text starts with three double quotes or three
#     backticks opens a doc string; anything after the delimiter on that
#     line is a content type and is ignored. The doc string ends at the
#     next line whose stripped text is exactly the same three characters.
#   - Lines inside are never matched as Feature, Scenario, Examples, step,
#     tag or table lines.
#   - Content: the lines between the delimiters, each with up to as many
#     leading spaces removed as the opening delimiter was indented (a line
#     indented less loses only the spaces it has), joined with "\n".
#     Inside, a backslash-escaped delimiter (three escaped double quotes,
#     or three escaped backticks) becomes the plain delimiter.
#   - Attached to the step just before it, when that step belongs to a
#     scenario: the step's text becomes step + "\n" + content. Outline
#     placeholders in the content are filled per Examples row like the
#     rest of the step. A doc string with no step before it in a scenario
#     (e.g. in the Feature description or a Background) is skipped.
#   - A doc string still open at the end of the file raises ValueError
#     naming the 1-based line number of its opening delimiter.
#
# The scenarios below describe doc strings in words, never with a real
# doc string: this feature is parsed by the CURRENT parser when it is built.
#
# Out of scope (follow-up): Background steps, which the parser also drops;
# letting `ace tdd --scenario "<outline name>"`
# (features/iterative_tdd_runner_scenario_filter.feature) select all of an
# outline's rows.
#
# Testing strategy: write .feature text to a file under tmp_path and call
# GherkinFeatureBridge.parse on it; never read the repo's features/ dir
# (it is not in the sandbox). Existing tests in
# tests/test_gherkin_feature_bridge.py must keep passing.
#
# Import as:
#   from acezero.agents.gherkin_feature_bridge import GherkinFeatureBridge, ScenarioSpec

Feature: Outlines expand per Examples row, and doc strings attach to their step
  As the ace tdd runner
  I want every Examples row to be its own scenario, and every doc string kept with its step
  So that each row gets its own cycle and test, and multi-line step text reaches the model intact

  Scenario: An outline expands into one scenario per row with placeholders filled in
    Given a feature file whose text is "Feature: F\n  Scenario Outline: Adding\n    When add(<a>, <b>) is called\n    Then the result is <sum>\n\n    Examples:\n      | a | b | sum |\n      | 1 | 2 | 3   |\n      | 0 | 0 | 0   |\n"
    When GherkinFeatureBridge.parse is called on it
    Then the scenarios are ScenarioSpec("Adding [example 1]", ["When add(1, 2) is called", "Then the result is 3"]) and ScenarioSpec("Adding [example 2]", ["When add(0, 0) is called", "Then the result is 0"])

  Scenario: Rows from several Examples tables are numbered across all of them
    Given an outline "Adding" with one Examples table of 2 rows, then a tag line "@edge", then a second Examples table of 1 row
    When the feature is parsed
    Then the scenario names are "Adding [example 1]", "Adding [example 2]" and "Adding [example 3]" in that order

  Scenario: Scenario Template and Scenarios keywords are accepted
    Given a "Scenario Template: T" with a "Scenarios:" table of 2 rows
    When the feature is parsed
    Then the scenario names are "T [example 1]" and "T [example 2]"

  Scenario: Backslash sequences in cells are kept literally except an escaped pipe
    Given an outline with step 'When f.check("<code>") is called' and rows "import os\nos.system('x')" and "a \| b"
    When the feature is parsed
    Then the first expanded step is the text When f.check("import os\nos.system('x')") is called, with a literal backslash followed by n
    And the second expanded step is 'When f.check("a | b") is called'

  Scenario: An empty cell becomes an empty string
    Given an outline with step 'Given AUDIT_DATABASE_URL is set to "<value>"' and a value column whose only row is empty
    When the feature is parsed
    Then the expanded step is 'Given AUDIT_DATABASE_URL is set to ""'

  Scenario: A placeholder without a matching column is left as written
    Given an outline with step "Then <outcome> happens for <a>" and an Examples table with only column "a" and row "1"
    When the feature is parsed
    Then the expanded step is "Then <outcome> happens for 1"

  Scenario: A row with the wrong number of cells is rejected
    Given an outline "Bad" whose Examples header has 2 columns and whose row on line 9 has 3 cells
    When the feature is parsed
    Then a ValueError is raised mentioning "Bad" and "line 9"

  Scenario: An outline without Examples rows stays a single scenario
    Given an outline "Lonely" with step "When <x> is used" and no Examples table
    When the feature is parsed
    Then there is one scenario named "Lonely" with step "When <x> is used"

  Scenario: Plain scenarios and their data tables are unchanged
    Given a plain "Scenario: Plain" with step "Given users" followed by the table lines "| name |" and "| ann |"
    When the feature is parsed
    Then there is one scenario named "Plain" with steps ["Given users"]

  Scenario: Expanded scenarios keep the outline's place in file order
    Given a feature with "Scenario: First", then an outline "Middle" with 2 rows, then "Scenario: Last"
    When the feature is parsed
    Then the scenario names are "First", "Middle [example 1]", "Middle [example 2]" and "Last"

  Scenario: A doc string is attached to the step before it
    Given a feature file whose scenario "S" has the step "Given the code", then a line of six spaces and three double quotes, then the lines "      x = 1" and "      y = 2", then a closing line of six spaces and three double quotes, then the step "Then it runs"
    When the feature is parsed
    Then scenario "S" has steps ["Given the code\nx = 1\ny = 2", "Then it runs"]

  Scenario: Gherkin keywords inside a doc string are not parsed
    Given a feature titled "Real" whose scenario "S" has a step "Given the text" followed by a doc string containing the lines "Feature: Fake", "Scenario: Fake one" and "Given a fake step"
    When the feature is parsed
    Then the title is "Real"
    And there is one scenario named "S" with steps ["Given the text\nFeature: Fake\nScenario: Fake one\nGiven a fake step"]

  Scenario: Indentation is removed only up to the opening delimiter's
    Given a doc string whose opening delimiter is indented 6 spaces, containing a line indented 10 spaces "return 1" and a line indented 2 spaces "end"
    When the feature is parsed
    Then the attached content is "    return 1\nend"

  Scenario: Backtick delimiters and content types are accepted, escaped delimiters unescaped
    Given a step "Given the code" followed by a doc string opened by three backticks and the word "python", containing the line "s = <three backslash-escaped double quotes>doc<three backslash-escaped double quotes>"
    When the feature is parsed
    Then the step is "Given the code" + "\n" + 's = ' + three double quotes + 'doc' + three double quotes

  Scenario: Outline placeholders inside a doc string are filled per row
    Given an outline "Code" with a step "Given the code" followed by a doc string containing "x = <value>", and an Examples table with column "value" and rows "1" and "2"
    When the feature is parsed
    Then "Code [example 1]" has step "Given the code\nx = 1" and "Code [example 2]" has step "Given the code\nx = 2"

  Scenario: An unclosed doc string is rejected
    Given a feature whose doc string opens on line 5 and is never closed
    When the feature is parsed
    Then a ValueError is raised mentioning "line 5"
