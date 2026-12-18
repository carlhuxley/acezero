# Not built yet. Build after features/curated_rules.feature part 2, with:
#   ace tdd --feature features/red_curated_rules.feature \
#           --impl acezero/agents/worker_agent.py \
#           --test tests/test_red_curated_rules.py
# (--test is needed: worker_agent.py has been built before, so without it
# the build would write into tests/test_worker_agent.py.)
#
# A person curates a playbook rule so that every build follows it. GREEN
# gets its curated rules first, in their own budget, with their ids
# (features/curated_rules.feature). RED doesn't. Checked 2026-12-17:
# - RED's prompt (WorkerAgent._test_prompt) lists the built-in default
#   rules and then every test_assertion_rules bullet of the playbook under
#   "Assertion contract rules:", in playbook order. In ACE's own playbook
#   that is 124 rules (39,797 characters). Its 10 curated ones sit at
#   positions 64 to 123, marked no differently from the rest and without
#   their ids.
# - Curated rule ctx-03876 (start every new test file with the two SPDX
#   lines) was curated on 2026-12-09. Each of the 6 test files RED created
#   after that still lacked the lines, and the build's header step added
#   them.
# - RED's prompt_context build event reports bullet_ids and curated_ids
#   left over from the worker's previous GREEN call, not what RED was given.
#   Of 271 RED events in this month's build logs, the ids made RED look as
#   if it had been served 2,917 strategy bullets that were never in its
#   prompt.
#
# Rules:
#   [R1] When the build's playbook has curated test_assertion_rules
#        bullets, RED's prompt shows the ones curated_test_rules serves
#        (features/curated_rules.feature part 2) in a section of their own,
#        in that order, each with its id, under the heading
#        "Reviewed test rules (a person approved each one; follow every one):".
#        Each rule is one entry, "- [<id>] <content>", its content as
#        stored (a rule may span several lines). The section comes
#        immediately before "Assertion contract rules:", separated from it
#        by one blank line, as the prompt's other sections are.
#   [R2] A rule in that section is not repeated under "Assertion contract
#        rules:". That section is otherwise as today: the built-in defaults
#        first, then every other test_assertion_rules bullet in playbook
#        order. A curated rule over the budget (curated_test_rules'
#        overflow) stays under "Assertion contract rules:" where it is
#        today, so no rule leaves RED's prompt, and the worker logs a
#        warning:
#        "Curated test rules in playbook <playbook_id> exceed their character budget; not served first: <ids, comma-separated>"
#   [R3] RED's prompt is exactly as today, with no "Reviewed test rules"
#        section, when the worker has no playbook manager or no playbook_id,
#        when the playbook isn't found, when looking it up raises (for
#        example a playbook manager without get_playbook), or when it has no
#        curated test_assertion_rules bullets.
#   [R4] RED's prompt_context event says what RED was given: curated_ids is
#        the ids shown in its "Reviewed test rules" section, in order ([]
#        when there is none), and bullet_ids is [] (RED's rules are not a
#        retrieval selection). generate_test leaves the worker's
#        last_curated_ids, last_retrieved_bullet_ids and last_bullet_ids as
#        they were: GREEN's acknowledgement check and the cycle's audit
#        record read them after GREEN.
#
# How the steps map onto the code:
#   from types import SimpleNamespace
#   from unittest.mock import MagicMock
#   from acezero.agents.language_pod import PodSpec
#   from acezero.agents.worker_agent import WorkerAgent
#   "the playbook" is SimpleNamespace(sections={...}) with these bullets,
#   each a SimpleNamespace(id, section, content, tags, helpful_count=0,
#   harmful_count=0), "curated" meaning tags ["curated"] and "uncurated"
#   tags []:
#     test_assertion_rules, in this order:
#       ctx-1 uncurated "Check the full error message."
#       ctx-2 curated   "Start every new test file with the two SPDX lines."
#       ctx-3 uncurated "Use tmp_path for files."
#       ctx-4 curated   "Never import helpers from another test module."
#     strategies_and_hard_rules:
#       ctx-5 curated   "Keep the diff small."
#   A step that changes a bullet ("ctx-2's content is 3,990 characters")
#   changes that bullet before the worker is made.
#   "a playbook manager" is an object whose get_playbook(playbook_id)
#   returns the playbook for "acezero" and None for any other id, and whose
#   get_bullets(section, playbook_id=None) returns the contents of that
#   section's bullets in order ([] for a section the playbook lacks), as
#   PlaybookManager's do. "a playbook manager without get_playbook" has
#   only get_bullets.
#   "a RED worker" is WorkerAgent(client, playbook_manager=<manager>,
#   playbook_id="acezero"), where client is a MagicMock whose generate
#   returns {"content": "```python\ndef test_x():\n    assert True\n```",
#   "tokens_used": 1, "latency_ms": 1, "model": "m"}, and whose event_sink
#   appends (kind, data) to a list; "the prompt_context event" is the data
#   of the one ("prompt_context", data) pair generate_test sends.
#   "a RED worker with no playbook manager" is WorkerAgent(client);
#   "a RED worker with playbook_id "other"" passes playbook_id="other";
#   "whose ctx-2 and ctx-4 are uncurated" gives those bullets tags [];
#   "whose last GREEN call left ..." sets those attributes on the worker
#   before generate_test.
#   The spec is PodSpec(feature_requirement="Process an order",
#   test_file=tmp_path / "test_order.py",
#   implementation_file=tmp_path / "order.py", cycle_number=1).
#   "RED asks for a test" is worker.generate_test(spec); "the prompt" is
#   client.generate.call_args[0][0] after it.
#   A text in a doc string is its doc string exactly, with no newline
#   added. "the prompt contains:" checks that it is a substring of the
#   prompt. "appears once" counts str.count over the whole prompt.
#   The warning is checked with pytest's caplog, at WARNING, as the exact
#   message of one record.
#
# Pinned text: none. tests/test_curator_test_rules_section.py uses a
# playbook manager with only get_bullets (R3 keeps its prompts as they
# are), and the tests that call _test_prompt or generate_test without a
# playbook manager get today's prompt. tests/test_worker_prompt_context.py
# expects bullet_ids [] and curated_ids [] from a worker with no playbook,
# which R4 keeps.
#
# Not in scope: the size of "Assertion contract rules:" (124 rules); a
# reviewed rules section for GREEN, which features/curated_rules.feature
# already serves as "Playbook guidance:"; naming the new heading as a prompt
# section, which is features/prompt_sections.feature part 3; the TypeScript
# worker's test rules.
#
# Testing strategy: WorkerAgent with a MagicMock client and a playbook
# manager built in the test; no model, no sandbox, no playbook file.

Feature: RED sees the test rules a person approved first, apart from the rest

  @rule-R1
  Scenario: RED's curated rules come first, with their ids, right before the other rules
    Given a playbook manager
    And a RED worker
    When RED asks for a test
    Then the prompt contains:
      """

      Reviewed test rules (a person approved each one; follow every one):
      - [ctx-2] Start every new test file with the two SPDX lines.
      - [ctx-4] Never import helpers from another test module.

      Assertion contract rules:
      """

  @rule-R1
  Scenario: A curated rule from another section is not one of RED's
    Given a playbook manager
    And a RED worker
    When RED asks for a test
    Then the prompt does not contain "Keep the diff small."

  @rule-R1
  Scenario: A rule that spans lines is shown as stored
    Given ctx-2's content is "Start every new test file with:\n# SPDX-License-Identifier: Apache-2.0"
    And a playbook manager
    And a RED worker
    When RED asks for a test
    Then the prompt contains:
      """
      - [ctx-2] Start every new test file with:
      # SPDX-License-Identifier: Apache-2.0
      - [ctx-4] Never import helpers from another test module.
      """

  @rule-R2
  Scenario: A rule shown first is not repeated, and the other rules keep their place
    Given a playbook manager
    And a RED worker
    When RED asks for a test
    Then "Start every new test file with the two SPDX lines." appears once in the prompt
    And "Never import helpers from another test module." appears once in the prompt
    And the prompt contains:
      """
      - Never assert a specific path or ordering when the algorithm may produce any valid path of equal quality
      - Check the full error message.
      - Use tmp_path for files.
      """

  @rule-R2
  Scenario: A curated rule over the budget stays with the other rules, with a warning
    Given ctx-2's content is 3,990 characters long
    And a playbook manager
    And a RED worker
    When RED asks for a test
    Then the prompt contains:
      """
      - Use tmp_path for files.
      - Never import helpers from another test module.
      """
    And "Never import helpers from another test module." appears once in the prompt
    And the warning "Curated test rules in playbook acezero exceed their character budget; not served first: ctx-4" is logged

  @rule-R3
  Scenario: A worker without a playbook gets today's prompt
    Given a RED worker with no playbook manager
    When RED asks for a test
    Then the prompt does not contain "Reviewed test rules"
    And the prompt contains:
      """

      Assertion contract rules:
      - Assert PROPERTIES not exact value
      """

  @rule-R3
  Scenario: A playbook manager without get_playbook gives today's prompt
    Given a playbook manager without get_playbook
    And a RED worker
    When RED asks for a test
    Then the prompt does not contain "Reviewed test rules"
    And the prompt contains:
      """
      - Check the full error message.
      - Start every new test file with the two SPDX lines.
      - Use tmp_path for files.
      - Never import helpers from another test module.
      """

  @rule-R3
  Scenario: An unknown playbook or no curated test rules give today's prompt
    Given a playbook manager
    When a RED worker with playbook_id "other" asks for a test, and a RED worker whose ctx-2 and ctx-4 are uncurated asks for a test
    Then neither prompt contains "Reviewed test rules"

  @rule-R4
  Scenario: RED's prompt_context event reports RED's own rules
    Given a playbook manager
    And a RED worker whose last GREEN call left last_curated_ids ["ctx-5"], last_retrieved_bullet_ids ["g1"] and last_bullet_ids ["g1"]
    When RED asks for a test
    Then the prompt_context event has curated_ids ["ctx-2", "ctx-4"] and bullet_ids []
    And the worker's last_curated_ids is still ["ctx-5"], last_retrieved_bullet_ids ["g1"] and last_bullet_ids ["g1"]

  @rule-R4
  Scenario: RED with no curated rules reports none
    Given a playbook manager
    And a RED worker whose ctx-2 and ctx-4 are uncurated and whose last GREEN call left last_curated_ids ["ctx-5"] and last_retrieved_bullet_ids ["g1"]
    When RED asks for a test
    Then the prompt_context event has curated_ids [] and bullet_ids []
