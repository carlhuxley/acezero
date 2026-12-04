# Built via:
#   ace tdd --feature features/per_cycle_model_routing.feature \
#           --impl acezero/utils/cycle_routing.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# Choose the model per TDD cycle, not per build, and escalate within a
# cycle when GREEN fails. Credit each GREEN attempt to the model that made
# it, so the audit trail (and the learn-from-commit package) can rank
# models per kind of task.
#
# Today (checked 2026-10-30):
# - `ace tdd` picks one model per build. build_agent (acezero/cli/factory.py)
#   calls _route_llm once, before the first cycle, choosing among
#   config.candidate_models with the model router; `--model` skips
#   routing entirely. Every cycle uses that one client.
# - task_type is hard-coded "python", so a model's whole history counts
#   the same for every cycle.
# - TDDCycleRunner already has a repair-ceiling escalation: one extra
#   GREEN attempt on escalation_model after max_green_attempts. Only `ace
#   project` wires it; `ace tdd` never does. When it rescues a cycle,
#   CYCLE_COMPLETED and PATTERN_LEARNED are still emitted with the base
#   model as actor_id, so the base model is credited with the pass.
#
# Design: a ladder of models, cheapest first, declared in the project
# config. Each cycle starts on the cheapest rung that its history for this
# kind of task does not rule out, and GREEN steps up the ladder as attempts
# fail. Cold start (no history) is the cheapest rung; escalation catches
# its failures. ACE has no pricing table (deliberately: the broker never
# routes on made-up numbers), so "cheapest" means the order the user
# writes; nothing here estimates cost.
#
# 1. Pure functions (acezero/utils/cycle_routing.py, stdlib only)
#    task_type_for(*, impl_exists, edit_files) -> str
#      "python/new" when the cycle's implementation file does not exist
#      yet, else "python/edit"; "/multi" appended when edit_files (the
#      cycle's extra target files, a count) is above 0. So one of
#      "python/new", "python/edit", "python/new/multi", "python/edit/multi".
#    validate_ladder(ladder) -> list[str]
#      One message per problem, [] when valid: the ladder is empty; an
#      entry is not "<provider>/<model>" with both parts non-blank (the
#      message names the entry); an entry appears twice (names it).
#    cycle_attempts(event) -> list[dict]
#      event is an audit event dict {"event_type", "actor_id", "payload"}.
#      Returns one {"model", "passed"} per GREEN attempt of a
#      CYCLE_COMPLETED event, in order; [] for any other event type.
#      - New payloads carry "attempt_models" (list of refs) and
#        "green_passed" (bool): one entry per ref, and only the last entry
#        is passed=True, when green_passed is true.
#      - Older payloads have no "attempt_models": green_attempts entries,
#        all with model actor_id, the last passed=True when success is true.
#      - already_satisfied cycles, and green_attempts 0, give [].
#    model_stats(events, task_type) -> dict
#      {model: {"attempts": int, "passes": int}} summed over cycle_attempts
#      of the CYCLE_COMPLETED events whose payload task_type equals
#      task_type. Other task types and event types are ignored.
#    choose_start(ladder, stats, *, min_samples=5, threshold=0.5) -> dict
#      Walks the ladder from index 0. A rung is skipped when its stats have
#      attempts >= min_samples and (passes + 1) / (attempts + 2) <
#      threshold; the first rung not skipped is the start. If every rung is
#      skipped, the start is the last rung. Returns {"index", "model",
#      "skipped": [refs skipped, in order], "reason"}, where reason is "no
#      history" (start rung has no stats), "too few samples (<n>)" (start
#      rung has 0 < attempts < min_samples), "rate <r:.2f> over <n>
#      attempts", or "every rung below threshold" (all skipped).
#    attempt_plan(ladder, start, *, attempts_per_rung=2, max_attempts=4)
#        -> list[str]
#      The model for each GREEN attempt: from ladder[start] upward, each
#      rung attempts_per_rung times, truncated to max_attempts. The top rung
#      is not repeated past attempts_per_rung, so the plan can be shorter
#      than max_attempts. ValueError when attempts_per_rung or max_attempts
#      is below 1 or start is not a ladder index.
#    attribution(attempt_models, green_passed) -> dict
#      The CYCLE_COMPLETED payload fields for a cycle: {"attempt_models":
#      list(attempt_models), "green_passed": green_passed, "model": the last
#      attempt's model, or None when there were no attempts}. "model" is
#      the model credited with the cycle and the event's actor_id.
#    summarize_models(events) -> dict
#      For the learn-from-commit package: {model: {"attempts", "passes",
#      "bullets_learned"}}. attempts and passes come from cycle_attempts
#      over every CYCLE_COMPLETED (any task type). bullets_learned counts
#      PATTERN_LEARNED events by payload "model", falling back to actor_id
#      when the payload has none. Models are keys only if they appear.
#
# 2. Package attribution (acezero/utils/commit_delta.py; scenarios appended to
#    features/commit_delta.feature, built there with --scenario): each
#    learned event gains "actor_id", and build_payload gains "models":
#    summarize_models(events). Schema stays ace.commit_delta/1: the fields
#    are additive.
#
# Hand-written after the build (glue). The runner modules (acezero.agents.*)
# import the audit schemas and so sqlalchemy, which ACE's sandbox lacks;
# they cannot be built or tested there.
#   - ProjectConfig (acezero/cli/config.py): model_ladder: list[str] (checked
#     with validate_ladder at load), ladder_attempts_per_rung = 2,
#     ladder_max_attempts = 4, ladder_min_samples = 5, ladder_threshold =
#     0.5. An empty ladder keeps today's behaviour exactly.
#   - build_agent: with a ladder and no --model, builds one client per rung
#     and a stats_fn(task_type) that reads CYCLE_COMPLETED events (with
#     actor_id) from the local audit DB and returns model_stats. The ladder
#     takes precedence over candidate_models (no _route_llm call) and over
#     escalation_model (a warning is logged if both are set).
#   - IterativeTDDRunner: per cycle, task_type_for(impl exists, extra target
#     count), choose_start, attempt_plan; one line printed per cycle
#     ("cycle 3 python/edit: openrouter/x (no history)"), and a
#     ROUTING_DECISION audit event {cycle, task_type, model, reason,
#     skipped, plan}.
#   - TDDCycleRunner, given a plan and the rung clients: RED on the start
#     model; GREEN attempt k on plan[k] (the pod's worker llm_client swapped
#     per attempt, as repair-ceiling escalation does); an abort still stops at once;
#     REFACTOR on the model that passed GREEN. CYCLE_COMPLETED carries
#     attribution(...) and task_type, with actor_id = its "model";
#     PATTERN_LEARNED payloads carry "model" (the GREEN model whose code the
#     Reflector learned from). Repair-ceiling escalation is not used when a plan
#     is given.
#   - `--model REF` pins the build: plan = [REF] * max_green_attempts,
#     today's behaviour, but CYCLE_COMPLETED still carries attribution.
#   - Tests for this glue: tests/test_cycle_routing_wiring.py, by hand.
#
# Not here:
# - Routing the Reflector/Curator model; they keep the build's base client.
# - A pricing table or token-cost estimate.
# - `ace project`'s per-role models.
# - Ranking models on maintainability in the external judge. The package will say
#   which model wrote each cycle and learned each bullet, but the snapshot
#   is per build, not per cycle, so a file's human_delta cannot be split
#   between the models that touched it. Per-model survival of code needs
#   per-cycle snapshots first; per-model judged bullets can use this now.
# - Folding old "python" history into the new task types: older events
#   keep task_type "python" and match none of them, so every ladder starts
#   cold.
#
# Testing strategy:
# - tests/test_per_cycle_model_routing.py holds every scenario here and
#   imports only acezero.utils.cycle_routing (stdlib). It must never import
#   acezero.agents.*, acezero.cli.factory or acezero.audit.*: ACE's
#   sandbox cannot import them (sqlalchemy, scipy).
# - Events are plain dicts built in the test; no database.
#
# Import as:
#   from acezero.utils.cycle_routing import (
#       attempt_plan, attribution, choose_start, cycle_attempts, model_stats,
#       summarize_models, task_type_for, validate_ladder)

Feature: Choose the model per TDD cycle and escalate within it
  As ACE
  I want each cycle to start on the cheapest model its history allows and step up when GREEN fails
  So that easy cycles cost little, hard ones still pass, and each pass is credited to the model that made it

  Scenario: The task type reflects a new or existing file and extra targets
    When task_type_for is called with impl_exists False and edit_files 0, True and 0, False and 2, and True and 1
    Then the results are "python/new", "python/edit", "python/new/multi" and "python/edit/multi"

  Scenario: A well-formed ladder validates cleanly
    When validate_ladder(["openrouter/qwen/qwen3-coder", "claude-cli/opus"]) is called
    Then the result is []

  Scenario: Every ladder problem is reported
    When validate_ladder is called with [], and with ["opus", "a/b", "a/b", "x/ "]
    Then the first result has one message about an empty ladder
    And the second has messages naming "opus", "a/b" as a duplicate, and "x/ "

  Scenario: Attempts are read from an attributed cycle
    Given a CYCLE_COMPLETED event with actor_id "b/2" and payload attempt_models ["a/1", "a/1", "b/2"] and green_passed true
    When cycle_attempts is called
    Then the result is a/1 failed, a/1 failed, b/2 passed

  Scenario: Attempts are read from an older cycle with no attribution
    Given a CYCLE_COMPLETED event with actor_id "a/1" and payload green_attempts 3 and success false
    When cycle_attempts is called
    Then the result is three a/1 attempts, none passed

  Scenario: Satisfied cycles and other events have no attempts
    When cycle_attempts is called on a CYCLE_COMPLETED with already_satisfied true and green_attempts 1, and on a PATTERN_LEARNED
    Then both results are []

  Scenario: Model stats count attempts and passes for one task type
    Given CYCLE_COMPLETED events for task_type "python/edit": attempt_models ["a/1", "b/2"] green_passed true, and ["a/1"] green_passed true
    And one for task_type "python/new" with attempt_models ["a/1"] green_passed false
    When model_stats(events, "python/edit") is called
    Then the result is {"a/1": {"attempts": 2, "passes": 1}, "b/2": {"attempts": 1, "passes": 1}}

  Scenario: With no history the cycle starts on the cheapest rung
    When choose_start(["a/1", "b/2", "c/3"], {}) is called
    Then the index is 0, the model is "a/1", skipped is [] and the reason is "no history"

  Scenario: A rung with too few samples is not skipped
    When choose_start(["a/1", "b/2"], {"a/1": {"attempts": 3, "passes": 0}}) is called
    Then the model is "a/1" and the reason is "too few samples (3)"

  Scenario: A rung proven weak for this task type is skipped
    When choose_start(["a/1", "b/2", "c/3"], {"a/1": {"attempts": 8, "passes": 1}, "b/2": {"attempts": 6, "passes": 5}}) is called
    Then the model is "b/2", skipped is ["a/1"] and the reason is "rate 0.75 over 6 attempts"

  Scenario: When every rung is weak the cycle starts on the strongest
    When choose_start(["a/1", "b/2"], {"a/1": {"attempts": 10, "passes": 0}, "b/2": {"attempts": 10, "passes": 1}}) is called
    Then the index is 1, skipped is ["a/1", "b/2"] and the reason is "every rung below threshold"

  Scenario: The attempt plan climbs the ladder
    When attempt_plan(["a/1", "b/2", "c/3"], 0) is called
    Then the result is ["a/1", "a/1", "b/2", "b/2"]
    And attempt_plan(["a/1", "b/2", "c/3"], 0, attempts_per_rung=1) is ["a/1", "b/2", "c/3"]
    And attempt_plan(["a/1", "b/2", "c/3"], 2) is ["c/3", "c/3"]

  Scenario: A bad attempt plan is refused
    When attempt_plan is called with attempts_per_rung 0, with max_attempts 0, and with start 3 on a three-rung ladder
    Then each raises ValueError

  Scenario: The cycle is credited to the model of its last attempt
    When attribution(["a/1", "b/2"], True) and attribution([], False) are called
    Then the first is {"attempt_models": ["a/1", "b/2"], "green_passed": true, "model": "b/2"}
    And the second's model is None

  Scenario: Models are summarized for the package
    Given a CYCLE_COMPLETED with attempt_models ["a/1", "b/2"] green_passed true, a PATTERN_LEARNED whose payload model is "b/2", and a PATTERN_LEARNED with no payload model and actor_id "a/1"
    When summarize_models is called
    Then the result is {"a/1": {"attempts": 1, "passes": 0, "bullets_learned": 1}, "b/2": {"attempts": 1, "passes": 1, "bullets_learned": 1}}
