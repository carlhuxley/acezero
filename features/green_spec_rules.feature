# Hand-written: WorkerAgent's prompt builders import the playbook and
# audit code, which ACE's sandbox lacks, so ace tdd can't build or test
# this. Tests: tests/test_green_spec_rules.py, by hand.
#
# Give GREEN the spec rules its scenario is tagged with, whether or not
# the cognitive trace is on.
#
# Today (checked 2026-12-20): GREEN's three prompt builders
# (WorkerAgent._impl_prompt, _patch_prompt, _multi_file_patch_prompt) add
# the scenario's tagged [Rn] rules only inside `if self.cognitive_trace:`,
# as part of the trace instructions (features/cognitive_trace_spec_rules.
# feature part 2). The feature file itself goes only to RED. With the
# trace off, which is the default, GREEN sees the scenario's examples
# and never the rules. docs/WRITING_SPECS.md says `ace tdd` "gives GREEN
# the text of the rules each scenario is tagged with", with no mention of
# the trace.
#
# Real failure (a downstream project's build, 2026-12-20, cognitive_trace
# off): 51 cycles, 0 failed, and the code broke 12
# hand-written tests taken from the spec's rules. All 30 GREEN prompts
# held only Task, Test file, Module context, Playbook guidance, Existing
# module and Test failure output. GREEN generalised from narrow examples
# where the rules were explicit: R6 said "birth, births" and "index,
# indexes, indices", and the code matched only "birth" and "index"; R10
# said the first of several records with one id is used, and the code
# merged them. Reproduced 2026-12-20 in a scratch copy: 12 failed, 62
# passed.
#
#   [R1] When the scenario has tagged rules (_scenario_spec_rules(spec),
#        unchanged), every GREEN prompt includes the section
#          "Spec rules this scenario must meet (from the spec's header;
#          the test gives one example of each, and the code must meet the
#          rule, not just the example):"
#        followed by one "[<id>] <text>" line per rule, in the spec's
#        order, whatever cognitive_trace is set to.
#   [R2] With cognitive_trace on, the section appears once, before the
#        trace block, and the trace instructions keep only their request
#        to state each rule as its own <requirement rule="ID"> with exactly
#        the tagged ids. The checks on the trace are unchanged.
#   [R3] With no tagged rules (no Gherkin context, an untagged scenario,
#        or a spec without marked rules) the prompt has no such section,
#        exactly as today.
#
# Also, by hand:
#   - docs/WRITING_SPECS.md: the sentence on GREEN getting the rules stays
#     true now; say it holds with the trace off as well, and that the
#     trace adds the requirement to restate each rule.
#
# Acceptance check, after the change: in that downstream project, rebuild
# the R6 and R10 scenarios with cognitive_trace off, and run the 23
# hand-written rule tests against the result. Whether the failures fall from 12 says whether stating the
# rules is enough, or whether a final rule check (a separate issue) is
# needed too.
#
# Not here:
# - Giving GREEN the whole feature file. The tagged rules are the part the
#   scenario is meant to establish; the rest is other scenarios' business
#   and costs tokens on every attempt.
# - RED and REFACTOR. RED already gets the feature file; REFACTOR must not
#   change behaviour.
#
# Testing strategy: WorkerAgent with a ScriptedClient and a PodSpec whose
# gherkin_context has a header with [R1] and [R2] and a scenario tagged
# @rule-R2, as tests/test_cognitive_trace_wiring.py builds them; call each
# prompt builder with cognitive_trace True and False and compare text.

Feature: GREEN is given the spec rules its scenario is tagged with
  As someone writing a spec for ACE
  I want GREEN to see the rules a scenario's examples illustrate
  So that the code meets the rule and not only the example

  @rule-R1
  Scenario: With the trace off, GREEN's prompt states the tagged rules
    Given a spec whose header states "[R1] Totals are rounded to cents" and "[R2] Names match in the plural too: birth, births", and a scenario tagged @rule-R2
    And cognitive_trace is off
    When each of GREEN's three prompts is built for that scenario
    Then each contains "Spec rules this scenario must meet" followed by the line "[R2] Names match in the plural too: birth, births"
    And none contains "[R1]"

  @rule-R2
  Scenario: With the trace on, the rules are stated once and the trace still asks for them by id
    Given the same spec and scenario
    And cognitive_trace is on
    When each of GREEN's three prompts is built for that scenario
    Then "Spec rules this scenario must meet" occurs exactly once in each, before "<cognitive_trace>"
    And each still asks to state each rule as its own <requirement rule="ID"> with exactly these ids: R2

  @rule-R3
  Scenario: A scenario without tagged rules gets no rules section
    Given the same spec and an untagged scenario
    When each of GREEN's three prompts is built for it, with cognitive_trace off and on
    Then none contains "Spec rules this scenario must meet"
