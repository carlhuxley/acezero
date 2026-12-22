# Built 2026-12-22 with:
#   ace tdd --feature features/rule_probes.feature \
#           --impl acezero/utils/rule_probes.py \
#           --model openrouter/openai/gpt-6-luna-pro
# The config key and the end-of-build step (below the rules) are written
# by hand: they call a model and the sandbox, which ACE's sandbox can't.
#
# Issue #54. Each scenario's test checks one example of its rule, so code
# that fits the examples passes every cycle while it breaks the rule for
# other inputs, and the build says "0 failed". On a downstream project on
# 2026-12-20 and 2026-12-21, three builds of one module all ended
# "0 failed"; hand-written tests taken from the spec's [Rn] rules then
# failed 12, 3 and 7 of 23 cases. Replaying the last build showed every
# one of those failures came from GREEN, and GREEN varies from run to run,
# so better prompts narrow this but can't close it. The mutation check
# (features/mutation_advice.feature) finds lines no test checks; it can't
# tell that a tested behaviour is the wrong one.
#
# The check: after the build, a model that did not write the code gets the
# spec's rules and the finished module, and writes one test per rule with
# inputs none of the examples use. ACE runs them in the sandbox and reports
# each rule whose test does not pass, as advice. A failing probe may be the
# probe's fault, not the code's, so nothing is added to the test file and
# the build's result does not change; the probes are kept for review.
#
# Rules, all in the new pure module acezero/utils/rule_probes.py (stdlib
# and acezero.utils only):
#   [R1] example_inputs(feature_text: str) -> list[str]: the values the
#        scenarios' examples use, in file order, each once: every
#        double-quoted string on a step line (one starting Given, When,
#        Then, And or But, after indentation), without its quotes,
#        unless it is only an outline placeholder such as "<title>"; and
#        every cell of each Examples table's rows after its header row,
#        stripped. Empty strings are left out. Nothing before the Feature:
#        line is read, so the rules' own text never counts.
#   [R2] probe_prompt(rules, module_path, module_source, examples,
#        imports) -> str, where rules is a list of {"id", "text"} as
#        rule_coverage.parse_rules gives them. In this order, separated by
#        blank lines:
#          "Write one pytest test for each rule below. The module has
#          passed tests built from examples of these rules; your tests
#          check the rules with other inputs, to find where the module
#          meets an example but not its rule."
#          "Rules:" then "[<id>] <text>" for each rule, one a line.
#          "Module (<module_path>):" then the module_source in a ```python
#          fence.
#          "Inputs the spec's examples already use (use none of these):"
#          then each example, one a line, as repr() gives it; this part is
#          left out when examples is empty.
#          "Import the module exactly as the existing tests do:" then
#          imports, a string of import lines, in a ```python fence.
#          "Name each test test_<id in lower case>_<what it checks>, such
#          as test_r6_plural_title. Assert what the rule says, not what the
#          module does. Read no file and use no network. Reply with one
#          ```python fence holding the whole test file, and nothing else."
#   [R3] parse_probes(reply: str, rule_ids) -> {"source": str, "tests":
#        {test name: rule id}}: the code is
#        acezero.utils.code_extraction.extract_code(reply). Its tests are
#        the module-level functions named test_r<digits>_..., mapped to
#        "R<digits>", kept only when that id is in rule_ids, in source
#        order. {"source": "", "tests": {}} when the code does not parse.
#   [R4] probe_outcomes(output: str, tests) -> list of {"rule", "test",
#        "outcome", "reason"}, one per entry of tests ({test name: rule
#        id}), from the output of pytest -v. A test's cases are the lines
#        containing "::<name> " or "::<name>[<id>] " followed by PASSED,
#        FAILED or ERROR; a parametrised test has one per id. Its outcome is
#        "failed" when any case failed, else "error" when any case errored,
#        else "passed"; "not run" when it has no case. The reason, for a
#        test that did not pass, comes from its first case that did not
#        pass: the first line starting "E " in that case's failure section
#        (the line of underscores around "<name>" or "<name>[<id>]"), with
#        the "E" and the spaces after it removed; else the text after " - "
#        on its short summary line "FAILED <path>::<case> - <reason>" (or
#        ERROR); else "". A parametrised case's reason starts "[<id>] ".
#        Sorted by the rule's number, then by test name. Found in the
#        acceptance run: the sandbox's pytest prints no " - <reason>" in
#        its summary, and probes are often parametrised.
#   [R5] probe_report(outcomes) -> list[str]: for each outcome that is not
#        "passed", in order, "rule <rule> may not hold: <test> <outcome>",
#        followed by ": <reason>" when the reason is not empty. [] when
#        every probe passed.
#
# Glue, by hand, with its own tests:
#   - The config key rule_probes: a model id (for example
#     "claude-cli/opus"). Absent or empty, the check is off. Pick a model
#     that did not write the code.
#   - At the end of a successful `ace tdd`, after the lint recheck, when
#     the key is set, the spec has header rules and the build's implementation file
#     exists: one call to that model with probe_prompt (the rules from
#     parse_rules, examples from example_inputs, imports the import lines
#     at the top of the build's test file); the parsed probes written as
#     test_ace_rule_probes.py and run in the sandbox once, with the
#     implementation and its sibling modules, through the pod's
#     orchestrator. The build's own tests are not run.
#   - Printed: "Rule probes (advice, <model>): <k> of <n> rule(s) may not
#     hold", with "; no probe for <ids>" when the model wrote no probe for
#     some rules, then each probe_report line. Kept as the finish step
#     "rule probes" with the outcomes, and the probe source saved as
#     .ace/runs/<feature>.probes.py for review. A failure anywhere in the
#     check is logged and never fails or changes the build.
#
# Out of scope: judging whether a failing probe is right, adding probes to
# the test file, and per-rule calls (one call covers every rule). Planned
# follow-up, if the acceptance check shows few wrong probes: a repair pass
# in which a failing probe the user accepts becomes the RED test of a new
# cycle.
#
# Acceptance check (after the build): on the downstream module from the
# 2026-12-21 build, whose hand-written rule tests fail 7 cases, run the
# check with a model that did not write it, and see which rules it flags;
# then run it on the hand-written replacement, which passes them all, to
# see how many probes are wrong.
#
# Acceptance result (2026-12-22, claude-cli/opus, two probe sets of 13,
# each run on both modules): on the hand-written module both sets flag
# only R11, reading "may end in LF, CRLF or CR" as "only these", where
# the module's str.splitlines also splits on \v, \f and others. On the
# generated module one set flags R6, R7, R9, R10, R11 and R13, the other
# R3, R5, R6, R7 and R11; both catch R6, as the hand-written rule tests
# do, and the hand-written module passes every one of those probes but
# R11. The two sets overlap only in part, so one call finds some broken
# rules, not all.
#
# Import as:
#   from acezero.utils.rule_probes import (
#       example_inputs, probe_outcomes, probe_prompt, probe_report, parse_probes,
#   )

Feature: Probe each spec rule with inputs the examples don't use
  As someone reading a build's result
  I want each spec rule tested with new inputs after the build
  So that code that only fits the examples is flagged, not passed silently

  @rule-R1
  Scenario: Quoted step values and Examples cells are the example inputs
    Given feature_text is:
      """
      # [R1] Titles name a kind: "birth" also matches "births".

      Feature: Kinds

        Scenario: A birth title
          Given a source titled "Birth Index"
          When kind("Birth Index") is called
          Then the result is "birth"

        Scenario Outline: Other titles
          When kind("<title>") is called
          Then the result is "<kind>"

          Examples:
            | title          | kind   |
            | 1939 Register  | census |
            |                | other  |
      """
    When example_inputs(feature_text) is called
    Then the result is ["Birth Index", "birth", "1939 Register", "census", "other"]

  @rule-R2
  Scenario: The prompt lists the rules, the module, the inputs to avoid and the imports
    Given rules is [{"id": "R1", "text": "Totals are rounded to cents."}, {"id": "R6", "text": "Names match in the plural."}]
    When probe_prompt(rules, "src/kinds.py", "def kind(t):\n    return 'birth'\n", ["Birth Index", "births"], "from src.kinds import kind\n") is called
    Then the prompt starts with "Write one pytest test for each rule below. The module has passed tests built from examples of these rules; your tests check the rules with other inputs, to find where the module meets an example but not its rule.\n\nRules:\n[R1] Totals are rounded to cents.\n[R6] Names match in the plural.\n\nModule (src/kinds.py):\n```python\ndef kind(t):\n    return 'birth'\n```\n\nInputs the spec's examples already use (use none of these):\n'Birth Index'\n'births'\n\nImport the module exactly as the existing tests do:\n```python\nfrom src.kinds import kind\n```\n\n"
    And the prompt ends with "Reply with one ```python fence holding the whole test file, and nothing else."
    And the prompt contains "Name each test test_<id in lower case>_<what it checks>, such as test_r6_plural_title."

  @rule-R2
  Scenario: With no examples the inputs part is left out
    When probe_prompt([{"id": "R1", "text": "x"}], "m.py", "X = 1\n", [], "import m\n") is called
    Then the prompt does not contain "Inputs the spec's examples already use"
    And the prompt contains "```python\nX = 1\n```\n\nImport the module exactly as the existing tests do:"

  @rule-R3
  Scenario: Tests are mapped to their rules, and unknown rules are dropped
    Given reply is "Here you are:\n```python\nfrom src.kinds import kind\n\ndef test_r6_plural_title():\n    assert kind('Births 1837') == 'birth'\n\ndef test_r9_unknown():\n    assert True\n\ndef helper():\n    pass\n\ndef test_r1_cents():\n    assert True\n```\n"
    When parse_probes(reply, ["R1", "R6"]) is called
    Then the tests are {"test_r6_plural_title": "R6", "test_r1_cents": "R1"} in that order
    And the source starts with "from src.kinds import kind"

  @rule-R3
  Scenario: A reply whose code does not parse gives no probes
    When parse_probes("```python\ndef test_r1_x(:\n```", ["R1"]) is called
    Then the result is {"source": "", "tests": {}}

  @rule-R4
  Scenario: Outcomes come from pytest -v lines and the short summary
    Given output is "test_ace_rule_probes.py::test_r6_plural_title FAILED [ 33%]\ntest_ace_rule_probes.py::test_r1_cents PASSED [ 66%]\ntest_ace_rule_probes.py::test_r2_order ERROR [100%]\n=== short test summary info ===\nFAILED test_ace_rule_probes.py::test_r6_plural_title - AssertionError: assert 'other' == 'birth'\nERROR test_ace_rule_probes.py::test_r2_order - NameError: name 'x' is not defined\n"
    And tests is {"test_r6_plural_title": "R6", "test_r1_cents": "R1", "test_r2_order": "R2", "test_r10_first": "R10"}
    When probe_outcomes(output, tests) is called
    Then the result is:
      | rule | test                 | outcome | reason                                   |
      | R1   | test_r1_cents        | passed  |                                          |
      | R2   | test_r2_order        | error   | NameError: name 'x' is not defined       |
      | R6   | test_r6_plural_title | failed  | AssertionError: assert 'other' == 'birth' |
      | R10  | test_r10_first       | not run |                                          |

  @rule-R4
  Scenario: A parametrised probe fails when any case fails, with the reason from its E line
    Given output is "t.py::test_r11_line_ends[lf] PASSED [ 25%]\nt.py::test_r11_line_ends[vt] FAILED [ 50%]\nt.py::test_r6_kind FAILED [ 75%]\nt.py::test_r6_kind_other PASSED [100%]\n=== FAILURES ===\n____ test_r11_line_ends[vt] ____\n\n    def test_r11_line_ends(end):\nE   AssertionError: assert 'other' == 'death'\nE     \nE     At index 0 diff\n____ test_r6_kind ____\nE   AssertionError: assert ('Births at Leeds', 'other') == ('Births at Leeds', 'birth')\n=== short test summary info ===\nFAILED t.py::test_r11_line_ends[vt]\nFAILED t.py::test_r6_kind\n"
    And tests is {"test_r11_line_ends": "R11", "test_r6_kind": "R6", "test_r6_kind_other": "R6"}
    When probe_outcomes(output, tests) is called
    Then the result is:
      | rule | test               | outcome | reason                                                                     |
      | R6   | test_r6_kind       | failed  | AssertionError: assert ('Births at Leeds', 'other') == ('Births at Leeds', 'birth') |
      | R6   | test_r6_kind_other | passed  |                                                                            |
      | R11  | test_r11_line_ends | failed  | [vt] AssertionError: assert 'other' == 'death'                             |

  @rule-R5
  Scenario: Each probe that did not pass is reported against its rule
    Given the outcomes of "Outcomes come from pytest -v lines and the short summary"
    When probe_report(outcomes) is called
    Then the result is ["rule R2 may not hold: test_r2_order error: NameError: name 'x' is not defined", "rule R6 may not hold: test_r6_plural_title failed: AssertionError: assert 'other' == 'birth'", "rule R10 may not hold: test_r10_first not run"]

  @rule-R5
  Scenario: When every probe passed there is nothing to report
    When probe_report([{"rule": "R1", "test": "test_r1_cents", "outcome": "passed", "reason": ""}]) is called
    Then the result is []
