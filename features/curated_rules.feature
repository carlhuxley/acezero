# Built via:
#   ace tdd --feature features/curated_rules.feature \
#           --impl acezero/utils/curated_rules.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# Serve human-reviewed playbook rules on every GREEN step, and keep them
# until a reviewed directive removes them.
#
# Today (checked 2026-10-30):
# - `ace apply-directive` adds a reviewed lesson through apply_delta, which
#   writes every bullet at confidence 0.3 (the probation band) with no
#   tag saying a human approved it. A reviewed lesson is indistinguishable
#   from one the Curator learned unsupervised.
# - With cgr3_retrieval on, GREEN guidance
#   (InstitutionalKnowledgeService.get_guidance_for_implementation) is at
#   most GREEN_TOP_K = 8 bullets: trusted ones (confidence >= 0.5) first,
#   probationary ones filling the free slots. Every candidate must also
#   clear a 0.4 semantic-similarity floor against the scenario text.
# - Reviewed lessons are mostly task-independent ("end every file with a
#   newline", "do not move existing functions"), so they are similar to no
#   scenario. Measured on the two commit_delta scenarios built 2026-10-30:
#   the eight directive lessons (ctx-02669..02676) scored -0.04 to 0.18 and
#   ranked 347th to 656th of 674 bullets; none was retrieved in any of the
#   17 cycles built after they were applied, and both builds repeated the
#   mistakes those lessons name.
# - Eviction removes the least-valuable bullets with helpful_count <=
#   harmful_count when a section is over budget. A reviewed lesson starts at
#   0/0, so budget churn can evict it before it is ever served (two builds
#   on 2026-10-30 evicted 22 bullets).
# - RED is not affected: WorkerAgent._get_test_bullets serves every
#   test_assertion_rules bullet unconditionally.
#
# Design: a bullet tagged "curated" is a rule a person approved. GREEN serves
# every curated bullet of the build's playbook first, on its own character
# budget, then the CGR3 selection over the remaining (uncurated) bullets as
# today. Curated bullets are never evicted; only a reviewed deprecation
# removes them.
#
# 1. Pure functions (acezero/utils/curated_rules.py, stdlib only). A bullet here
#    is a plain dict {"id", "section", "content", "tags", "helpful_count",
#    "harmful_count"}; "tags" may be missing or None, meaning [].
#    CURATED_TAG = "curated"
#    GREEN_SECTIONS = ("strategies_and_hard_rules", "code_snippets",
#                      "troubleshooting", "domain_knowledge")
#      The sections curated GREEN guidance draws from, in serving order.
#      test_assertion_rules is left out: RED already serves all of it.
#    is_curated(bullet) -> bool
#      CURATED_TAG is in the bullet's tags.
#    curated_guidance(bullets, *, max_chars=4000) -> dict
#      {"served": [{"id", "content"}, ...], "overflow": [id, ...]}.
#      Takes the curated bullets whose section is in GREEN_SECTIONS, ordered
#      by GREEN_SECTIONS index, then by their position in `bullets` (the
#      playbook's own order, oldest first). Walking that order, a bullet is
#      served while the running total of served content lengths stays <=
#      max_chars; once one does not fit, it and every later one go to
#      overflow, in the same order (no skipping ahead to smaller ones, and
#      no bullet is ever cut short). Both lists are always present, [] when
#      empty. ValueError when max_chars is below 1.
#    merge_guidance(curated, ranked) -> list[dict]
#      curated (the "served" list above) followed by every entry of ranked
#      ({"id", "content"} dicts, CGR3's order) whose id is not already
#      present. Neither input is mutated.
#    evictable(bullet) -> bool
#      The playbook's eviction rule plus this one: not is_curated(bullet), and
#      helpful_count <= harmful_count (a missing count is 0).
#    curated_hashes(events) -> list[str]
#      For tagging bullets that were added before this feature: the
#      payload "content_hash" of every PATTERN_LEARNED event whose payload
#      "source" is "curation_directive", in event order, each hash once.
#      Events are audit event dicts {"event_type", "payload"}; anything else
#      is ignored.
#
# Hand-written after the build (glue). PlaybookManager, the retrieval
# service, WorkerAgent and DirectiveWriter import torch or the audit store,
# which ACE's sandbox lacks.
#   - DirectiveWriter.add: the DeltaBullet carries tags [CURATED_TAG]
#     (apply_delta already copies delta.tags onto the bullet) when the
#     add is curated; since curation_directive.feature part 4 that is only
#     an add whose directive says "curated": true. The content
#     safety screen still runs; a REJECTed lesson is still not added.
#   - PlaybookManager._make_room: candidates are the bullets that are
#     evictable(...), replacing its inline helpful <= harmful test.
#   - InstitutionalKnowledgeService.get_guidance_for_implementation:
#     curated_guidance over the primary playbook's bullets, logging a
#     warning naming the overflow ids when there are any. The CGR3 and
#     probation passes run over the uncurated bullets only, so a curated
#     bullet never takes one of their slots. Its response carries the
#     merged list (curated first) in apply.
#   - WorkerAgent: curated ids are recorded in last_retrieved_bullet_ids
#     like any served bullet, so CYCLE_COMPLETED shows they were in the
#     prompt. Without CGR3 (the strategies dump), curated bullets from the
#     other GREEN_SECTIONS are added to the dump with merge_guidance.
#   - A one-off tagging script: tags every live bullet whose content hash is
#     in curated_hashes(audit events for that playbook). Idempotent; prints
#     each bullet it tags. Run once for each playbook that had directives
#     applied.
#   - Tests for this glue: tests/test_curated_rules_wiring.py, by hand.
#
# Not here:
# - A different confidence for curated bullets. Serving no longer depends
#   on confidence, and feedback may still move it.
# - A lesson that apply_delta drops as redundant (a near-duplicate already
#   exists). The existing bullet stays uncurated and the receipt says
#   "redundant"; tagging the matched bullet needs apply_delta to report it.
# - RED's unconditional dump of all test_assertion_rules (206 bullets in
#   ACE's own playbook at the time) is a separate prompt-size problem.
# - Which curated rules to drop when the budget overflows: the warning
#   asks a person, and deprecation is the only removal.
#
# Testing strategy:
# - tests/test_curated_rules.py holds every scenario here and imports only
#   acezero.utils.curated_rules (stdlib). It must never import acezero.playbook.*,
#   acezero.retrieval.*, acezero.agents.* or acezero.audit.*: ACE's sandbox cannot.
# - Bullets and events are plain dicts built in the test; no playbook file.
#
# Import as:
#   from acezero.utils.curated_rules import (
#       CURATED_TAG, GREEN_SECTIONS, TEST_SECTION, curated_guidance,
#       curated_hashes, curated_test_rules, evictable, is_curated,
#       merge_guidance)
#
# ---------------------------------------------------------------------------
# Part 2 (spec 2026-12-17): RED's curated rules. Build with the command
# above and --skip-passed; its scenarios go in tests/test_curated_rules.py
# with part 1's.
#
# RED's prompt lists every test_assertion_rules bullet under "Assertion
# contract rules:", in playbook order. Checked 2026-12-17: ACE's own
# playbook has 124 of them (39,797 characters), and its 10 curated ones sit
# at positions 64 to 123, marked no differently from the rest. Curated rule
# ctx-03876 (start every new test file with the SPDX lines) was curated on
# 2026-12-09; every one of the 6 test files RED created after that still
# needed the build's header step to add them. features/red_curated_rules.feature
# shows RED its curated rules first, in a section of their own; this part
# chooses them.
#   [R1] TEST_SECTION = "test_assertion_rules".
#        curated_test_rules(bullets, *, max_chars=4000) -> dict
#        {"served": [{"id", "content"}, ...], "overflow": [id, ...]}, with
#        bullets as in part 1. It takes the curated bullets whose section is
#        TEST_SECTION, in the order given (the playbook's own order). Its
#        budget works as curated_guidance's: walking that order, a bullet is
#        served while the running total of served content lengths stays <=
#        max_chars; once one does not fit, it and every later one go to
#        overflow, in order. Both lists are always present, [] when empty.
#        ValueError when max_chars is below 1. Neither input is mutated.
#   [R2] curated_guidance is unchanged: it still leaves TEST_SECTION out
#        (part 1's scenario "Test assertion rules are left to RED"). The
#        comment on GREEN_SECTIONS changes to say that RED serves its
#        curated rules first, through curated_test_rules.
#
# How the steps map onto the code (part 2): a bullet is a dict built in
# the test, {"id", "section", "content", "tags"}; "curated" means tags
# ["curated"], "uncurated" means tags []. "with N characters" means content
# of exactly N characters. "served ids" is [e["id"] for e in
# result["served"]].

Feature: Serve human-reviewed rules on every GREEN step
  As ACE
  I want the rules a person approved in a curation directive in every implementation prompt
  So that a reviewed lesson changes the next build instead of waiting for a similarity search that never finds it

  Scenario: A curated bullet is one tagged curated
    When is_curated is called on bullets with tags ["curated"], ["needs-review", "curated"], [], None and no tags key
    Then the results are True, True, False, False and False

  Scenario: Curated guidance serves every curated GREEN bullet in section order
    Given bullets in this order: b1 code_snippets curated, b2 strategies_and_hard_rules uncurated, b3 strategies_and_hard_rules curated, b4 domain_knowledge curated, b5 strategies_and_hard_rules curated
    When curated_guidance(bullets) is called
    Then served ids are ["b3", "b5", "b1", "b4"] with each bullet's content
    And overflow is []

  Scenario: Test assertion rules are left to RED
    Given a curated test_assertion_rules bullet t1 and a curated strategies_and_hard_rules bullet s1
    When curated_guidance is called
    Then served ids are ["s1"] and overflow is []

  Scenario: Curated guidance stops at the character budget without skipping ahead
    Given curated strategies_and_hard_rules bullets a with 30 characters, b with 30 characters and c with 5 characters, in that order
    When curated_guidance(bullets, max_chars=40) is called
    Then served ids are ["a"] and overflow is ["b", "c"]

  Scenario: A budget that fits exactly serves the bullet
    Given curated strategies_and_hard_rules bullets a with 20 characters and b with 20 characters
    When curated_guidance(bullets, max_chars=40) is called
    Then served ids are ["a", "b"] and overflow is []

  Scenario: No curated bullets gives empty lists
    When curated_guidance is called on [] and on one uncurated strategies bullet
    Then both results are {"served": [], "overflow": []}

  Scenario: A non-positive budget is refused
    When curated_guidance is called with max_chars 0
    Then it raises ValueError

  Scenario: Merged guidance puts curated rules first without duplicates
    Given curated [{"id": "c1", "content": "C1"}, {"id": "c2", "content": "C2"}] and ranked [{"id": "r1", "content": "R1"}, {"id": "c2", "content": "C2"}, {"id": "r2", "content": "R2"}]
    When merge_guidance(curated, ranked) is called
    Then the ids are ["c1", "c2", "r1", "r2"]
    And curated and ranked are unchanged

  Scenario: Curated bullets are never evictable
    When evictable is called on a curated bullet with helpful 0 and harmful 3, an uncurated one with helpful 0 and harmful 0, an uncurated one with helpful 2 and harmful 1, and an uncurated one with no counts
    Then the results are False, True, False and True

  Scenario: Curated hashes come from directive lessons in the audit log
    Given events: PATTERN_LEARNED with payload source "curation_directive" and content_hash "h1", PATTERN_LEARNED with no source and content_hash "h2", PLAYBOOK_BULLET_DEPRECATED with content_hash "h3", PATTERN_LEARNED source "curation_directive" content_hash "h4", and another with content_hash "h1"
    When curated_hashes(events) is called
    Then the result is ["h1", "h4"]

  @rule-R1
  Scenario: RED's curated rules are the curated test assertion rules, in playbook order
    Given bullets in this order: t1 test_assertion_rules curated, s1 strategies_and_hard_rules curated, t2 test_assertion_rules uncurated, t3 test_assertion_rules curated
    When curated_test_rules(bullets) is called
    Then served ids are ["t1", "t3"] with each bullet's content
    And overflow is []

  @rule-R1
  Scenario: RED's curated rules stop at the character budget without skipping ahead
    Given curated test_assertion_rules bullets a with 30 characters, b with 30 characters and c with 5 characters, in that order
    When curated_test_rules(bullets, max_chars=40) is called
    Then served ids are ["a"] and overflow is ["b", "c"]

  @rule-R1
  Scenario: A budget that fits RED's curated rules exactly serves them
    Given curated test_assertion_rules bullets a with 20 characters and b with 20 characters
    When curated_test_rules(bullets, max_chars=40) is called
    Then served ids are ["a", "b"] and overflow is []

  @rule-R1
  Scenario: No curated test rules gives empty lists
    When curated_test_rules is called on [], on one uncurated test_assertion_rules bullet and on one curated strategies_and_hard_rules bullet
    Then all three results are {"served": [], "overflow": []}

  @rule-R1
  Scenario: A non-positive budget for RED's rules is refused
    When curated_test_rules is called with max_chars 0
    Then it raises ValueError

  @rule-R2
  Scenario: GREEN's curated guidance still leaves test rules out
    Given a curated test_assertion_rules bullet t1 and a curated code_snippets bullet c1
    When curated_guidance is called
    Then served ids are ["c1"] and overflow is []
    And TEST_SECTION is "test_assertion_rules" and is not in GREEN_SECTIONS
