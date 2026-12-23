# Built 2026-11-07 via `ace tdd --feature features/cognitive_trace_spec_rules.feature
#   --impl acezero/utils/cognitive_trace.py --model openrouter/openai/gpt-6-luna-pro`
#   (9/10 scenarios), then the glue below by hand. Review undid two changes
#   the build made: it let <returns>/<edge_cases> stand outside <shapes>
#   (its own test traces put them there) and let curated_ids=None skip the
#   acknowledgment check; check_reply's spec_rule_ids was added by hand.
#
# Make GREEN's cognitive trace state, by id, each spec rule the scenario is
# tagged with, the same way it already acknowledges curated playbook rules.
#
# Today (checked 2026-11-07): features/rule_coverage.feature lets a spec
# mark its rules [R1], [R2], ... and tag the scenario that tests each with
# @rule-R1. That gives every rule a test, but GREEN is still asked only to
# make the test pass. Its trace (features/cognitive_trace.feature) lists
# "the spec's requirements", and GREEN takes them from the scenario alone:
#   - features/build_cost.feature, first build (16 traces): the header
#     stated the rules but marked none. The gaps called them "not
#     specified" ("Behavior for inputs other than the supplied usage
#     entries is not specified"), and the code missed them.
#   - Second build, rules marked [R1]..[R13] (10 traces): none of the 10
#     cites a rule id. Where one example fitted both the spec's rule and a
#     rule GREEN made up, the made-up rule passed: the [R4] scenario passed
#     while unrecorded_cycles skipped already-satisfied cycles and counted
#     recorded unpriced ones, one of each, so the count was 2 either way.
# The whole feature file is in GREEN's prompt (PodSpec.gherkin_context);
# nothing makes GREEN read the rule its scenario is tagged with.
#
# Design: a <requirement> may name the spec rule it states, with a rule
# attribute: <requirement rule="R4">...</requirement>. The scenario's
# tagged rule ids are passed to validate_trace, and a trace that does not
# state each of them is rejected like one that skips a curated rule. A
# requirement with no rule attribute is still allowed, so traces for specs
# without marked rules, or requirements beyond the tagged rules, are
# accepted as today.
#
# 1. acezero/utils/cognitive_trace.py (pure, stdlib only), extending
#    features/cognitive_trace.feature's API. Everything else in that spec
#    is unchanged.
#    parse_trace(trace) -> dict
#      [R1] The result gains "requirement_rules": the rule attribute of
#           each <requirement> that has one, stripped, in document order,
#           each id once (a second requirement naming the same id adds
#           nothing). spec_requirements stays a list of the requirements'
#           texts, with or without a rule attribute. The key is always
#           present, [] when no requirement names a rule, and [] in the
#           result for a refused or malformed trace too.
#      [R2] A rule attribute that is present but blank after stripping is
#           an error "<requirement> with empty rule", reported in document
#           order with the other structural errors; that requirement's
#           text is still kept in spec_requirements.
#    validate_trace(parsed, *, curated_ids, callers=(), spec_rule_ids=())
#      [R3] After the "unknown rule <id>" errors and before "no return
#           shape": "spec rule <id> not stated" for each id in
#           spec_rule_ids that is not in requirement_rules, in
#           spec_rule_ids order, then "unknown spec rule <id>" for each id
#           in requirement_rules that is not in spec_rule_ids, in document
#           order.
#      [R4] spec_rule_ids defaults to (): a scenario with no tagged rules
#           has none to state, and a trace with no rule attributes is then
#           accepted exactly as today. With () and a requirement that does
#           name a rule, that rule is unknown ([R3]).
#    check_reply(reply, *, curated_ids, callers=(), spec_rule_ids=())
#      [R5] Passes spec_rule_ids to validate_trace unchanged, as it does
#           curated_ids and callers.
#
# 2. Hand-written after the build (glue), as for features/cognitive_trace.feature:
#    - The scenario's tagged rules: rule_coverage.parse_rules and
#      scenario_rules (acezero/utils/rule_coverage.py) on
#      PodSpec.gherkin_context, matched on PodSpec.scenario_name. None when
#      there is no Gherkin context or the scenario has no tags. A Scenario
#      Outline row is named "<outline name> [example N]"
#      (gherkin_feature_bridge), so a name with no exact match is tried
#      again without that ending. Added 2026-12-23: a downstream report
#      found every outline row got no rules, 43 of one build's 51 cycles.
#    - WorkerAgent GREEN prompts (_impl_prompt, _patch_prompt,
#      _multi_file_patch_prompt), when cognitive_trace is on and the
#      scenario has tagged rules: a section "Spec rules this scenario must
#      meet", one "[R4] <rule text>" line each, and the instruction to
#      state each as <requirement rule="R4">, saying how the change meets
#      it, including inputs no example in the test uses.
#    - PythonLanguagePod.run_green: check_reply(..., spec_rule_ids=<the
#      scenario's tagged ids>). A trace missing one fails the attempt as
#      TRACE_INVALID, fed back like any other GREEN failure.
#    - Tests for this glue: tests/test_cognitive_trace_wiring.py, by hand.
#    - tests/test_cognitive_trace.py compares two whole parse_trace results
#      (COMPLETE_PARSE and the refused result in
#      test_markup_declarations_are_refused_before_parsing); each gains
#      "requirement_rules": [], as they gained "callers" before.
#
# This does not prove GREEN meets a rule; it only makes GREEN restate it
# before writing code. Whether the code meets it is still for the tests,
# the examples chosen so only the rule passes, and review.
#
# Testing strategy: build traces as strings, as
# tests/test_cognitive_trace.py does. A minimal valid trace has one
# requirement, one assertion, one gap, empty <playbook_rules/>, one
# <returns> and one <edge_case>.

Feature: The cognitive trace states the spec rules its scenario is tagged with
  As someone reviewing what ACE built
  I want GREEN to restate, by id, each spec rule its scenario tests before it writes code
  So that a rule the spec states is not replaced by one the model made up to fit the example

  @rule-R1
  Scenario: Requirements that name a rule are listed by id
    Given a valid trace whose requirements are <requirement rule="R4">a</requirement>, <requirement>b</requirement> and <requirement rule=" R2 ">c</requirement>
    When parse_trace is called
    Then requirement_rules is ["R4", "R2"] and spec_requirements is ["a", "b", "c"]
    And errors is []

  @rule-R1
  Scenario: A rule named twice is listed once
    Given a valid trace whose requirements are <requirement rule="R4">a</requirement> and <requirement rule="R4">b</requirement>
    When parse_trace is called
    Then requirement_rules is ["R4"] and spec_requirements is ["a", "b"]

  @rule-R1
  Scenario: A trace with no rule attributes has no requirement rules
    Given a valid trace whose only requirement is <requirement>a</requirement>
    When parse_trace is called
    Then requirement_rules is []
    And parse_trace("not xml <") has requirement_rules [] alongside its malformed-trace error

  @rule-R2
  Scenario: A blank rule attribute is an error
    Given a valid trace whose requirements are <requirement rule="  ">a</requirement> and <requirement rule="R1">b</requirement>
    When parse_trace is called
    Then errors is ["<requirement> with empty rule"]
    And requirement_rules is ["R1"] and spec_requirements is ["a", "b"]

  @rule-R3
  Scenario: Every tagged spec rule must be stated
    Given a valid trace whose only rule-naming requirement names "R4"
    When validate_trace is called with curated_ids [] and spec_rule_ids ["R2", "R4", "R5"]
    Then the errors are ["spec rule R2 not stated", "spec rule R5 not stated"]

  @rule-R3
  Scenario: A rule the scenario is not tagged with is unknown
    Given a valid trace whose requirements name "R9" and then "R1"
    When validate_trace is called with curated_ids [] and spec_rule_ids ["R4"]
    Then the errors are ["spec rule R4 not stated", "unknown spec rule R9", "unknown spec rule R1"]

  @rule-R3
  Scenario: Spec rule errors come after curated rule errors and before the return shape
    Given a trace with one requirement naming no rule, no <returns>, and no curated rule acknowledged
    When validate_trace is called with curated_ids ["ctx-1"] and spec_rule_ids ["R1"]
    Then the errors are ["curated rule ctx-1 not acknowledged", "spec rule R1 not stated", "no return shape"]

  @rule-R4
  Scenario: With no tagged rules a trace is accepted as today
    Given a valid trace with no rule attributes
    When validate_trace is called with curated_ids [] and no spec_rule_ids
    Then the errors are []

  @rule-R4
  Scenario: With no tagged rules a named rule is unknown
    Given a valid trace whose only requirement is <requirement rule="R3">a</requirement>
    When validate_trace is called with curated_ids [] and no spec_rule_ids
    Then the errors are ["unknown spec rule R3"]

  @rule-R5
  Scenario: check_reply passes the tagged rules through
    Given a reply that opens with a valid trace whose requirements name no rule, followed by a code fence
    When check_reply is called with curated_ids [] and spec_rule_ids ["R3"]
    Then ok is false and errors is ["spec rule R3 not stated"]
    And with spec_rule_ids [] the same reply gives ok true
