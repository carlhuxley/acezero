# Built via:
#   ace tdd --feature features/rule_coverage.feature \
#           --impl acezero/utils/rule_coverage.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# Every rule a spec states in prose gets a scenario of its own, so RED writes
# a test for it and GREEN has to meet it.
#
# Today (checked 2026-11-03): ACE builds one cycle, and RED writes one test,
# per scenario or Examples row. A rule stated only in a spec's comment
# header gets no test unless some example happens to exercise it, and the
# rules no example exercised are the ones builds keep missing:
#   - features/red_guard.feature rebuilt with today's ACE (same spec, based on
#     an earlier commit, --no-learn, gpt-6-luna-pro): 29/29 scenarios passed and the
#     tests needed 49 lines of hand fixes (421 on 2026-10-31), but the
#     module repeated the 2026-10-31 build's misses one for one: names
#     matched by "test" instead of "test_", "changed" errors before
#     "dropped", and changed/duplicates in the wrong order. The spec states
#     each in prose; no row combines dropped with changed or uses a
#     "test"-but-not-"test_" name. A test method defined twice was listed
#     once, against "listed once for each definition".
#   - dependency_graph: neighbourhood kept depends_on order; the
#     spec sorts by (depth, path), and every example's input was sorted.
#   - flow_diagram: render_sequence collapsed its own input; the
#     spec renders events as given, and every example was already
#     collapsed.
# Playbook rules for this (ctx-02875, curated; ctx-02946 and ctx-02952) did
# not stop it: ctx-02875 was served in the red_guard rebuild.
#
# Instead: a spec marks each rule, tags the scenario that gives it a
# concrete example, and `ace tdd` refuses a spec with a marked rule no
# scenario tests. A spec with no markers builds as today.
#
# 1. Pure functions (acezero/utils/rule_coverage.py, stdlib only)
#    parse_rules(feature_text) -> list[dict]
#      [R1] A rule is a comment line (a "#", after any leading spaces),
#           spaces, "[R<digits>]", one or more spaces or tabs, then its
#           text. Each following comment line that is not
#           blank, is not itself a rule, and is indented further (more
#           spaces after its "#") continues it; the first line that does
#           not ends it. The rule's text is its lines stripped and joined
#           with one space. Returns {"id": "R2", "text": str} per rule, in
#           file order.
#      [R2] Only lines before the first "Feature:" line are read (after
#           leading spaces, any case), so text in scenarios and doc strings
#           is never a rule. Lines that are not comments end a rule's text.
#      [R3] A rule id stated twice raises ValueError("rule <id> is stated
#           twice").
#    scenario_rules(feature_text) -> list[dict]
#      [R4] {"scenario": name, "rules": [ids]} for every "Scenario:",
#           "Scenario Outline:" or "Scenario Template:" line (any case), in
#           file order; name is the text after the colon, stripped (an
#           outline's name unexpanded). rules are the ids of the
#           "@rule-<id>" tags on the tag lines (lines starting "@", after
#           leading spaces) above it, in the order written, once each;
#           blank and comment lines between them do not matter. Other tags
#           are ignored, and tags followed by anything but a scenario line
#           are dropped.
#      [R5] Lines inside a doc string (from a line starting '"""' or "```"
#           to the next line that is the same three characters) are
#           skipped, and tags before a doc string are dropped.
#    rule_coverage(feature_text) -> dict
#      [R6] {"rules": number of rules, "uncovered": ids of rules no scenario
#           is tagged with, in rule order, "unknown": [{"scenario": name,
#           "rule": id}] for each tag naming no rule, in scenario then tag
#           order}.
#    coverage_refusal(coverage, feature) -> str | None
#      [R7] None when uncovered and unknown are both []. Otherwise these
#           lines, joined with "\n":
#             "<feature>: rules with no scenario: <ids joined ', '>. Give
#              each a scenario tagged @rule-<id> with one concrete example
#              of it."   (only when uncovered is not [])
#             "<feature>: scenario '<name>' is tagged @rule-<id>, but no
#              [<id>] rule is stated."   (one per unknown, in order)
#             "Build anyway with --allow-uncovered-rules."
#           (The first two are one line each; they wrap here only.)
#
# Hand-written after the build (glue). acezero.cli.main cannot be imported in
# ACE's sandbox.
#   - `ace tdd --allow-uncovered-rules`. Before anything is built, for each
#     feature it will build: rule_coverage of its text, then
#     coverage_refusal(coverage, its path relative to the project root);
#     a refusal is printed to stderr and the command returns 1 unless the
#     flag is given. A ValueError from parse_rules is printed as
#     "error: <feature>: <message>" and returns 1 (the flag does not skip
#     it).
#   - My spec practice from now on (house style): each rule in the header
#     is marked [Rn] and has a scenario tagged @rule-Rn, with the example
#     values checked against a reference implementation as today.
#   - Tests: tests/test_rule_coverage_wiring.py, by hand: refused, allowed
#     with the flag, the ValueError, and a spec with no markers unchanged.
#
# Not here:
# - Drafting rule scenarios with a model (an `ace spec` drafter): wrong
#   expected values would be built in faithfully; the reference check stays
#   with the spec's author.
# - Showing a rule's text to the planner or RED for its tagged scenario:
#   RED already gets the whole feature file, header included.
# - Marking the existing specs: they build as today.
#
# Testing strategy:
# - tests/test_rule_coverage.py holds every scenario here and imports only
#   acezero.utils.rule_coverage, with one plain from-import.
# - Each doc string below is a feature_text, passed as written (no leading
#   indentation).
# - Call the functions with keyword arguments named exactly as above;
#   assert exact lists, dicts and strings.
#
# Import as:
#   from acezero.utils.rule_coverage import coverage_refusal, parse_rules, rule_coverage, scenario_rules

Feature: Every rule a spec states has a scenario that tests it
  As ACE
  I want a spec's marked rules checked for a scenario each before a build
  So that RED writes a test for every rule, not only for the rules the examples happen to exercise

  @rule-R1 @rule-R2
  Scenario: Rules are read from the header, with their continuation lines
    Given feature_text GUARD:
      """
      # Built via: ace tdd
      # [R1] Names start with "test_".
      # [R2] Errors list dropped
      #      before changed.
      #   [R3] Order is kept.
      # [X1] is not a rule, nor is [R4]without a space.
      #
      # [R5] Last.
      Feature: Guard
        # [R6] Not read: after Feature.

        @rule-R1
        Scenario: Prefix
          When f is called
          Then 1
      """
    When parse_rules is called with feature_text=GUARD
    Then the result is [{"id": "R1", "text": "Names start with \"test_\"."}, {"id": "R2", "text": "Errors list dropped before changed."}, {"id": "R3", "text": "Order is kept."}, {"id": "R5", "text": "Last."}]

  @rule-R1
  Scenario: A less indented or blank comment line ends a rule's text
    Given feature_text ENDS:
      """
      #   [R1] First
      #     line two
      #   line three is not part of it
      # [R2] Second
      #
      #      not part of it either
      Feature: X
      """
    When parse_rules is called with feature_text=ENDS
    Then the result is [{"id": "R1", "text": "First line two"}, {"id": "R2", "text": "Second"}]

  @rule-R2
  Scenario: A spec without markers has no rules
    When parse_rules is called with feature_text="# Just prose.\nFeature: X\n  Scenario: a\n    Then 1\n"
    Then the result is []

  @rule-R3
  Scenario: A rule stated twice is refused
    When parse_rules is called with feature_text="# [R1] a\n# [R1] b\nFeature: X\n"
    Then ValueError is raised with exactly "rule R1 is stated twice"

  @rule-R4
  Scenario: Each scenario's rule tags, in the order written
    Given feature_text TAGGED:
      """
      @depends_on(auth)
      Feature: X

        @rule-R1
        Scenario: Prefix
          Then 1

        Scenario: Plain
          Then 2

        @smoke @rule-R2 @rule-R1
        # a comment between tag lines

        @rule-R2
        Scenario Outline: Order <n>
          Then <n>

          Examples:
            | n |
            | 1 |

        @rule-R9
        Rule: tags before anything but a scenario are dropped

        scenario template: Lower case
          Then 3
      """
    When scenario_rules is called with feature_text=TAGGED
    Then the result is [{"scenario": "Prefix", "rules": ["R1"]}, {"scenario": "Plain", "rules": []}, {"scenario": "Order <n>", "rules": ["R2", "R1"]}, {"scenario": "Lower case", "rules": []}]

  @rule-R5
  Scenario: Doc strings are skipped
    Given feature_text DOCS:
      ```
      Feature: X

        @rule-R1
        Scenario: Outer
          Given the text:
            """
            @rule-R9
            Scenario: Inner
            """
          Then ok

        @rule-R2
          """
          a doc string, not a scenario
          """
        Scenario: After
          Then ok
      ```
    When scenario_rules is called with feature_text=DOCS
    Then the result is [{"scenario": "Outer", "rules": ["R1"]}, {"scenario": "After", "rules": []}]

  @rule-R6
  Scenario: Coverage lists uncovered rules and tags naming no rule
    Given feature_text PARTIAL:
      """
      # [R1] One.
      # [R2] Two.
      # [R3] Three.
      Feature: X

        @rule-R2 @rule-R7
        Scenario: Only two
          Then 2

        @rule-R8
        Scenario: Eight
          Then 8
      """
    When rule_coverage is called with feature_text=PARTIAL
    Then the result is {"rules": 3, "uncovered": ["R1", "R3"], "unknown": [{"scenario": "Only two", "rule": "R7"}, {"scenario": "Eight", "rule": "R8"}]}

  @rule-R6
  Scenario: A spec without markers or tags is fully covered
    When rule_coverage is called with feature_text="Feature: X\n  Scenario: a\n    Then 1\n"
    Then the result is {"rules": 0, "uncovered": [], "unknown": []}

  @rule-R7
  Scenario Outline: The refusal names what is missing
    When coverage_refusal is called with coverage=<coverage> and feature="features/guard.feature"
    Then the result is <result>

    Examples:
      | coverage                                                                                              | result |
      | {"rules": 3, "uncovered": ["R1", "R3"], "unknown": [{"scenario": "Only two", "rule": "R7"}]}            | "features/guard.feature: rules with no scenario: R1, R3. Give each a scenario tagged @rule-<id> with one concrete example of it.\nfeatures/guard.feature: scenario 'Only two' is tagged @rule-R7, but no [R7] rule is stated.\nBuild anyway with --allow-uncovered-rules." |
      | {"rules": 1, "uncovered": ["R1"], "unknown": []}                                                        | "features/guard.feature: rules with no scenario: R1. Give each a scenario tagged @rule-<id> with one concrete example of it.\nBuild anyway with --allow-uncovered-rules." |
      | {"rules": 0, "uncovered": [], "unknown": [{"scenario": "a", "rule": "R1"}, {"scenario": "b", "rule": "R2"}]} | "features/guard.feature: scenario 'a' is tagged @rule-R1, but no [R1] rule is stated.\nfeatures/guard.feature: scenario 'b' is tagged @rule-R2, but no [R2] rule is stated.\nBuild anyway with --allow-uncovered-rules." |
      | {"rules": 2, "uncovered": [], "unknown": []}                                                            | None |
