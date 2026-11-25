# Issue #112, parts 1 and 2. Part 2 built 4 of 4 (2026-11-15, $0.06; two
# already satisfied by the first two builds). Glue and
# tests/test_spec_lint_wiring.py hand-written; on the 57 features naming
# an --impl it refused only lesson_memory.feature and lint_feedback.feature,
# false positives now cleared by naming their tests. Part 2 rebuild with:
#   ace tdd --feature features/spec_lint_pinned_text.feature
#     --impl acezero/utils/spec_lint.py
#     --scenario "A path maps to its dotted module"
#     --scenario "A path that is not a module has none"
#     --scenario "No findings, no refusal"
#     --scenario "Findings make a refusal naming the override"
#     --model openrouter/openai/gpt-6-luna-pro
# Part 1 built 13 of 13 (2026-11-14, two runs, $0.12). Review found
# that it checked only the last def of each name, so a scenario for
# same-named methods in two test classes was added; its rebuild then
# walked only class and def bodies, so a def inside an if/with/try was
# skipped, fixed by hand. Rebuild with:
#   ace tdd --feature features/spec_lint_pinned_text.feature
#     --impl acezero/utils/spec_lint.py
#     --model openrouter/openai/gpt-6-luna-pro
#
# Before any model call, find existing tests that pin, with an exact ==, a
# string the spec is about to change.
#
# Why (from a hand-tagged log of build failures): when a spec changes a
# message and an existing test asserts the old message exactly, that test
# is a guard test that fails on every correct GREEN, and the build spends
# all its attempts. It happened in rule R6 of
# features/patcher_ambiguous_locations.feature (3 cycles, fixed in an earlier commit
# by updating tests/test_patcher_ambiguous_locations.py by hand), and would
# have again in features/patcher_all_matches.feature had its header not
# named the test.
#
# A prototype of these rules, run on the specs and tests as they stood
# before those fixes, flags both. Run on every feature in features/ that
# names an --impl (55 of them) against today's tests, it flags two whose
# messages share a line but come from different data
# (lesson_memory.feature, lint_feedback.feature); naming the test in the
# spec clears each.
#
# acezero/utils/spec_lint.py (new), pure and stdlib only (ast, re), one
# public function:
#   pinned_text_findings(feature_text: str, test_files: dict[str, str],
#                        impl_module: str) -> list[str]
# feature_text is the .feature file's text; test_files maps each test
# file's path (as given, e.g. "tests/test_widget.py") to its source;
# impl_module is the dotted module the build changes, e.g.
# "acezero.utils.widget". It reads no files.
#
#   [R1] The spec's strings are the double-quoted strings on the lines after
#        the "Feature:" line whose text, after leading spaces, starts with
#        Given, When, Then, And, But or "*". Examples rows (lines starting
#        with "|") are not read: they hold one template filled with
#        different data, which the prototype flagged in three more
#        features. A quoted string runs from one " to the next " that is not
#        preceded by a backslash. In it, \n is a newline, \t a tab, \" a
#        double quote and \\ a backslash. Quoted text in the comment lines
#        before "Feature:" is not a spec string.
#   [R2] The tests looked at are the test_files whose source parses with
#        ast.parse and imports impl_module: `import <impl_module>` (or a
#        submodule of it), `from <impl_module> import ...` (or from a
#        submodule), or `from <parent package> import <last part>` (for
#        "acezero.utils.widget", `from acezero.utils import widget`). A
#        file that does not parse, or does not import it, is skipped.
#   [R3] In those tests, a pinned string is a str constant on either side
#        of a comparison with exactly one operator, ==, inside a def or
#        async def; the test's name is the nearest enclosing def's name. A
#        pinned string is reported when, for some spec string, all hold:
#        - the two are not equal and neither contains the other;
#        - they share a line: a line of each, with leading and trailing
#          whitespace removed, is the same and is at least 30 characters
#          long;
#        - the test's name does not appear anywhere in feature_text.
#        Naming the test in the spec, e.g. in a header note saying it is
#        updated by hand, is how a spec confirms the change.
#   [R4] Each reported test gives one finding, exactly:
#          f"{path}::{name} asserts an exact string that shares the line "
#          f"{line!r} with the spec but differs from it; update that test "
#          f"if this build changes the text, and name {name} in the spec"
#        where line is the first line of the pinned string, in its own
#        order, that it shares with a spec string (stripped, as in [R3]).
#        One finding per (path, name), even if several strings or spec
#        strings match; findings are sorted by path, then name. No
#        findings is [].
#   [R5] pinned_text_findings reads no files; it, module_for_path and
#        pinned_text_refusal are pure. Their only caller is ace tdd's glue
#        in acezero/cli/main.py (part 2, below).
#
# Part 2 (#112): ace tdd runs the lint before any model call. Two more
# pure functions in acezero/utils/spec_lint.py:
#   [R6] module_for_path(path: str) -> str | None: the dotted module for a
#        project-relative POSIX path, e.g. "acezero/utils/widget.py" ->
#        "acezero.utils.widget". A final "__init__" part names its package:
#        "acezero/utils/__init__.py" -> "acezero.utils". It returns None
#        when path does not end in ".py", starts with "/", or any part
#        (".py" removed) is not str.isidentifier() (so "..", "my-tool"),
#        or when no part is left ("__init__.py").
#   [R7] pinned_text_refusal(findings: list[str], feature: str) -> str | None:
#        None for no findings; otherwise, exactly,
#          f"{feature}: existing tests assert exact text this spec changes:\n"
#          + "\n".join(f"  {finding}" for finding in findings)
#          + "\nUpdate them and name them in the spec, or build anyway with "
#          + "--allow-pinned-text."
#        with no trailing newline (the caller prints it).
#
# The glue is hand-written after the build, as rule_coverage's was: ACE's
# sandbox cannot import acezero.cli.main. In _run_tdd_build, right after
# _refuse_uncovered_rules, for each feature: the targets are the impl file
# (config.impl_file, or <src_dir>/<feature stem>.py as the factory picks
# it) and each --edit file, among those that exist and are under the
# project root. For each target whose module_for_path is not None,
# pinned_text_findings runs on the feature's text with every *.py under
# config.test_dir (keyed by its project-relative POSIX path). Findings are
# merged in order without repeats, then pinned_text_refusal(findings,
# shown feature path) is printed to stderr and ace tdd returns 1 before
# building, unless --allow-pinned-text, which prints the same text and
# builds. With no findings nothing is printed. Tests:
# tests/test_spec_lint_wiring.py, using the stub runner of
# tests/test_rule_coverage_wiring.py.
#
# Tests call pinned_text_findings directly with feature_text and
# test_files written out in the test as Python strings; no files, no
# doubles. The examples use impl_module "acezero.utils.widget" and these
# two messages, each line of which is at least 30 characters:
#   OLD = "Widget failed to start because the config is missing.\nRun 'ace setup' to create the default config."
#   NEW = "Widget failed to start because the config is missing.\nThe config is read from .ace/config.yaml.\nRun 'ace setup' to create the default config."
# and a test file "tests/test_widget.py":
#   "from acezero.utils.widget import start\n\n\ndef test_missing_config_message():\n    assert start() == " + repr(OLD) + "\n"
# In a scenario's step, NEW is written with \n for each newline.
#
# Not in scope: a lint for test-double shapes (the 2026-11-14 tags show
# the failing specs already pointed at the right test file, so a text check
# would not have caught them), payload dicts compared with ==, and the
# other checks listed on #112.

Feature: Find existing tests that pin text a spec changes
  As someone about to run ace tdd on a spec that changes a message
  I want to be told which existing tests assert the old message exactly
  So that I update them before the build, instead of GREEN failing on them every attempt

  @rule-R1 @rule-R3 @rule-R4
  Scenario: A test pinning the old message is reported
    Given tests/test_widget.py asserting start() == OLD
    And a feature whose step says: Then the message is exactly "<NEW>"
    When pinned_text_findings runs with impl_module "acezero.utils.widget"
    Then it returns exactly ["tests/test_widget.py::test_missing_config_message asserts an exact string that shares the line 'Widget failed to start because the config is missing.' with the spec but differs from it; update that test if this build changes the text, and name test_missing_config_message in the spec"]

  @rule-R3
  Scenario: Naming the test in the spec clears it
    Given tests/test_widget.py asserting start() == OLD
    And a feature whose step quotes NEW and whose header says "# test_missing_config_message is updated by hand."
    When pinned_text_findings runs
    Then it returns []

  @rule-R3
  Scenario: A spec quoting part of the message is not a change
    Given tests/test_widget.py asserting start() == OLD
    And a feature whose step says: Then the message contains "Widget failed to start because the config is missing."
    When pinned_text_findings runs
    Then it returns []

  @rule-R3
  Scenario: A spec quoting the same message is not a change
    Given tests/test_widget.py asserting start() == OLD
    And a feature whose step quotes OLD exactly
    When pinned_text_findings runs
    Then it returns []

  @rule-R3
  Scenario: Shared lines shorter than 30 characters do not count
    Given a test file importing acezero.utils.widget whose test asserts start() == "Widget error.\nSee the log." in a def named test_short
    And a feature whose step quotes "Widget error.\nCheck the disk.\nSee the log."
    When pinned_text_findings runs
    Then it returns []

  @rule-R3
  Scenario: Only an exact == comparison pins a string
    Given a test file importing acezero.utils.widget whose test does assert OLD in start(), and assert start() != OLD
    And a feature whose step quotes NEW
    When pinned_text_findings runs
    Then it returns []

  @rule-R2
  Scenario: A test that does not import the module is skipped
    Given tests/test_other.py, which imports acezero.utils.gadget and asserts gadget() == OLD in test_gadget_message
    And tests/test_broken.py, whose source is "def broken(:\n"
    And a feature whose step quotes NEW
    When pinned_text_findings runs with impl_module "acezero.utils.widget"
    Then it returns []

  @rule-R2
  Scenario: Importing the module from its package counts
    Given tests/test_widget.py whose source is "from acezero.utils import widget\n\n\ndef test_missing_config_message():\n    assert widget.start() == " + repr(OLD) + "\n"
    And a feature whose step quotes NEW
    When pinned_text_findings runs with impl_module "acezero.utils.widget"
    Then it returns one finding, for tests/test_widget.py::test_missing_config_message

  @rule-R1
  Scenario: Quoted text in the header is not a spec string
    Given tests/test_widget.py asserting start() == OLD
    And a feature that quotes NEW only in a comment line before "Feature:", and whose steps quote nothing
    When pinned_text_findings runs
    Then it returns []

  @rule-R1
  Scenario: An Examples row's quoted text is not a spec string
    Given tests/test_widget.py asserting start() == OLD
    And a feature whose only quote of NEW is in an Examples row "| missing | "<NEW>" |"
    When pinned_text_findings runs
    Then it returns []

  @rule-R4
  Scenario: Findings are one per test and sorted
    Given tests/test_b.py with test_two asserting start() == OLD twice, and tests/test_a.py with test_one asserting start() == OLD, both importing acezero.utils.widget
    And a feature whose step quotes NEW
    When pinned_text_findings runs
    Then it returns two findings, for tests/test_a.py::test_one and then tests/test_b.py::test_two

  @rule-R3 @rule-R4
  Scenario: Methods with the same name in two test classes are each checked
    Given tests/test_widget.py importing acezero.utils.widget, whose class TestA has a method test_message asserting start() == OLD, and whose later class TestB has a method test_message asserting start() == 1
    And a feature whose step quotes NEW
    When pinned_text_findings runs
    Then it returns exactly one finding, for tests/test_widget.py::test_message
    And when TestB's test_message also asserts start() == OLD, it still returns exactly one finding

  @rule-R5
  Scenario: The lint reads no files
    Given test_files naming paths that do not exist on disk, holding the tests/test_widget.py source
    And a feature whose step quotes NEW
    When pinned_text_findings runs
    Then it returns one finding, without opening any file

  @rule-R6
  Scenario: A path maps to its dotted module
    When module_for_path is given "acezero/utils/widget.py", "acezero/utils/__init__.py" and "run_cycle.py"
    Then it returns "acezero.utils.widget", "acezero.utils" and "run_cycle"

  @rule-R6
  Scenario: A path that is not a module has none
    When module_for_path is given "README.md", "/abs/widget.py", "../widget.py", "scripts/my-tool.py" and "__init__.py"
    Then it returns None for each

  @rule-R7
  Scenario: No findings, no refusal
    When pinned_text_refusal is given [] and "features/widget.feature"
    Then it returns None

  @rule-R7
  Scenario: Findings make a refusal naming the override
    When pinned_text_refusal is given ["tests/test_a.py::test_one asserts ...", "tests/test_b.py::test_two asserts ..."] and "features/widget.feature"
    Then it returns exactly "features/widget.feature: existing tests assert exact text this spec changes:\n  tests/test_a.py::test_one asserts ...\n  tests/test_b.py::test_two asserts ...\nUpdate them and name them in the spec, or build anyway with --allow-pinned-text."
