# Part 1 built 2026-12-19 via:
#   ace tdd --feature features/phase_routing.feature \
#           --impl acezero/utils/phase_routing.py
# Rebuild with --test tests/test_phase_routing.py --skip-passed.
# Part 2 (the glue) is written by hand afterwards.
#
# Amended 2026-12-19 after the first build: GREEN wrote its own
# validate_ladder, which accepted any string and repeated entries, so a
# phase ladder would pass checks model_ladder fails. No scenario checked
# either case. R2 now names cycle_routing's validate_ladder, with
# scenarios for a malformed entry and a repeated one.
#
# Choose the model per phase, not only per GREEN attempt.
#
# Today (checked 2026-12-19):
# - Only GREEN chooses its model. CycleRouter (acezero/agents/
#   cycle_router.py, features/per_cycle_model_routing.feature) plans each
#   cycle's GREEN attempts over config.model_ladder, starting on the
#   cheapest rung its history doesn't rule out and climbing as attempts
#   fail.
# - RED runs on the first model of that plan, and REFACTOR on whichever
#   model GREEN finished on: a cycle whose GREEN climbed to the top rung
#   also refactors on it, the dearest model doing optional work.
# - cognitive_trace is one build-wide setting, and it is checked on GREEN
#   replies only.
# - `ace interview` profiles models skill by skill. With REFACTOR told its
#   scope (features/refactor_scope_prompt.feature), Luna, Claude and
#   qwen4-35b passed both refactor tasks every run. ministral-8b passed
#   every GREEN task but wrote RED tests that fail on correct code, and
#   never produced a valid trace. qwen4-35b passed both RED tasks.
#
# Design: one ladder per phase, cheapest first, in the project config:
#
#   phase_models:
#     red:      [openrouter/qwen/qwen4-35b-a3b, openrouter/openai/gpt-6-luna-pro]
#     green:    [openrouter/mistralai/ministral-8b-2512, openrouter/openai/gpt-6-luna-pro, claude-cli/opus]
#     refactor: [openrouter/qwen/qwen4-35b-a3b, openrouter/openai/gpt-6-luna-pro]
#   top_rung_cycles: 4
#
# - GREEN keeps today's routing over phase_models.green (model_ladder stays
#   as its older spelling).
# - RED's attempt n (from 0) runs on rung n of its ladder, the last rung
#   once n passes the end. A RED retry steps up a rung; it doesn't repeat
#   the model that just failed.
# - REFACTOR tries its rungs in order. A refactor that is kept, or "no
#   changes proposed", ends REFACTOR. One that is skipped (patch did not
#   apply, model reply failed, out of scope, not valid Python) or that
#   broke the tests moves to the next rung. When every rung is used, GREEN's
#   code stays: today's "REFACTOR skipped, GREEN code kept".
# - top_rung_cycles caps how many cycles of one build may reach the top
#   rung of GREEN's ladder. Past the cap, a cycle's plan stops one rung
#   below the top. It is the cost guard for a ladder ending on a dear
#   model. 0 or absent means no cap.
# - `ace tdd --model REF` pins every phase to REF, as today.
# - With cognitive_trace on, a GREEN rung whose interview profile scores
#   trace_format under 0.8 is named in a warning before the build starts.
#   It is not refused: profiles are advice, and a model without a profile
#   gets no warning.
#
# 1. Pure functions (acezero/utils/phase_routing.py; it may import from
#    acezero.utils.cycle_routing and nothing else outside the stdlib)
#   [R1] PHASES == ("red", "green", "refactor").
#   [R2] validate_phase_models(raw) -> list[str]: one message per problem,
#        [] when valid. raw must be a dict ("phase_models must be a mapping
#        of phase to ladder"). A key not in PHASES gives "phase_models:
#        '<key>' is not a phase ace tdd runs (red, green, refactor)". Each
#        value gives validate_ladder's messages, each prefixed
#        "phase_models.<phase>: ". validate_ladder is the one in
#        acezero.utils.cycle_routing, imported, not a copy: a phase ladder
#        is checked exactly as model_ladder is (each entry a
#        "<provider>/<model>" reference, no entry twice).
#   [R3] rung_for(ladder, attempt) -> str: ladder[attempt] while attempt is
#        within the ladder, else ladder's last entry. An empty ladder, or
#        a negative attempt, raises ValueError.
#   [R4] refactor_outcome(passed, output) -> str. "no-op" when output
#        starts with "REFACTOR: no changes proposed"; "skipped" when it
#        starts with "REFACTOR skipped"; otherwise "kept" when passed is
#        True and "failed" when it is False.
#   [R5] refactor_continues(outcome) -> bool: True for "skipped" and
#        "failed" (try the next rung), False for "kept" and "no-op". Any
#        other outcome raises ValueError.
#   [R6] cap_top_rung(plan, ladder, top_cycles, cap) -> list[str]. The
#        plan unchanged when cap is 0, when top_cycles is below cap, or
#        when the ladder has one rung. Otherwise the plan with every entry
#        equal to the ladder's last rung removed; if that leaves it empty,
#        [the rung below the top].
#   [R7] trace_warnings(green_ladder, profiles, *, trace, min_score=0.8)
#        -> list[str]. [] when trace is False. Otherwise, in ladder order,
#        one message per rung whose profile (the profile in profiles whose
#        "model" equals the rung) has a "trace_format" skill scoring under
#        min_score: "<rung>: its interview scored <score with 2
#        decimals> on trace_format, and cognitive_trace is on". A rung with
#        no profile, or whose profile lacks trace_format, gives none.
#
# 2. Glue, by hand (tests/test_phase_routing_wiring.py):
#   - acezero/cli/config.py reads phase_models (validate_phase_models) and
#     top_rung_cycles (a whole number >= 0). phase_models.green and
#     model_ladder both set is an error; model_ladder alone means
#     phase_models.green.
#   - acezero/cli/factory.py builds one client per distinct ref across
#     the ladders and hands TDDCycleRunner the red and refactor ladders.
#   - TDDCycleRunner switches the pod's client (its _use_model) before each
#     RED attempt (rung_for) and before each REFACTOR rung, looping while
#     refactor_continues. With no ladder for a phase, that phase runs as
#     today.
#   - CycleRouter counts the cycles whose GREEN used its top rung (told
#     after each cycle by IterativeTDDRunner, from the cycle's
#     attempt_models: a plan may list the top rung without reaching it)
#     and applies cap_top_rung to each new plan.
#   - CYCLE_COMPLETED gains red_models, refactor_models (the refs each
#     phase used, in order) and refactor_outcome, so `ace report` can show
#     cost per passing cycle by phase and model, and a REFACTOR no-op is
#     counted apart from a kept refactor.
#   - `ace tdd` prints trace_warnings, from the interview profiles under
#     ACE_HOME, before the first cycle.
#
# Not in this spec (from the proposed policy, 2026-12-19):
# - feature_decompose and locate: ace tdd has no such phase. Locating is
#   an interview skill and a planner prototype; splitting a feature into
#   scenarios is done by the person writing the spec. Route them when a
#   phase exists, decomposition to a fixed default until a task tests it.
# - Separate ladders with the trace on and off: the trace is checked on
#   GREEN only, so one GREEN ladder plus trace_warnings covers it.
# - Retries that depend on the kind of failure (one more try on the same
#   model for an assertion failure, none for a patch that didn't apply):
#   GREEN already gives each rung ladder_attempts_per_rung tries. A
#   failure-class rule needs the failure classes recorded first.
# - Bypassing ministral-8b above 300 lines: ministral passed long_reply
#   (a 433-line module) three runs out of three. Add a per-rung size limit
#   when a build shows one is needed.
# - Refusing an identical retry: ACE doesn't detect a repeated attempt
#   yet. That's a separate check, useful with or without routing.
# - halt_for_human when every rung fails: a failed cycle already fails the
#   build, as today.
#
# How the steps map onto the code:
#   "phase_routing's validate_ladder" is acezero.utils.phase_routing's
#   attribute validate_ladder, compared by identity (is) with
#   acezero.utils.cycle_routing.validate_ladder.
#   from acezero.utils.phase_routing import (PHASES, validate_phase_models,
#       rung_for, refactor_outcome, refactor_continues, cap_top_rung,
#       trace_warnings)
#   Each scenario writes its values out in full; the test file defines no
#   constants.
#
# Pinned text: none (a new module).
#
# Testing strategy: tests/test_phase_routing.py, plain values, no model.

Feature: Each phase runs on its own model ladder

  @rule-R1
  Scenario: The phases ace tdd runs
    Then PHASES == ("red", "green", "refactor")

  @rule-R2
  Scenario: A valid phase_models has no problems
    Then validate_phase_models({"red": ["a/x", "b/y"], "refactor": ["a/x"]}) == []

  @rule-R2
  Scenario: A phase ace tdd doesn't run is named
    Then validate_phase_models({"locate": ["a/x"]}) == ["phase_models: 'locate' is not a phase ace tdd runs (red, green, refactor)"]

  @rule-R2
  Scenario: A bad ladder's problems name their phase
    Then validate_phase_models({"green": []}) == ["phase_models.green: ladder must not be empty"]

  @rule-R2
  Scenario: A phase ladder is checked exactly as model_ladder is
    Then validate_phase_models({"red": ["nomodel"]}) == ["phase_models.red: ladder[0] 'nomodel' must be a provider/model reference"]
    And validate_phase_models({"refactor": ["a/x", "a/x"]}) == ["phase_models.refactor: ladder[1] duplicate provider/model reference 'a/x'"]
    And phase_routing's validate_ladder is acezero.utils.cycle_routing.validate_ladder

  @rule-R2
  Scenario: phase_models must be a mapping
    Then validate_phase_models(["a/x"]) == ["phase_models must be a mapping of phase to ladder"]

  @rule-R3
  Scenario: Each attempt steps up a rung and stays on the last
    Then rung_for(["a/x", "b/y"], 0) == "a/x"
    And rung_for(["a/x", "b/y"], 1) == "b/y"
    And rung_for(["a/x", "b/y"], 5) == "b/y"

  @rule-R3
  Scenario: An empty ladder or a negative attempt is refused
    Then rung_for([], 0) raises ValueError
    And rung_for(["a/x"], -1) raises ValueError

  @rule-R4
  Scenario: A refactor's outcome comes from its result
    Then refactor_outcome(True, "REFACTOR: no changes proposed") == "no-op"
    And refactor_outcome(True, "REFACTOR skipped (patch did not apply: no match); GREEN code kept") == "skipped"
    And refactor_outcome(True, "4 passed") == "kept"
    And refactor_outcome(False, "1 failed") == "failed"

  @rule-R5
  Scenario: A skipped or failed refactor tries the next rung
    Then refactor_continues("skipped") is True
    And refactor_continues("failed") is True
    And refactor_continues("kept") is False
    And refactor_continues("no-op") is False
    And refactor_continues("other") raises ValueError

  @rule-R6
  Scenario: Below the cap the plan is unchanged
    Then cap_top_rung(["a/x", "a/x", "b/y", "c/z"], ["a/x", "b/y", "c/z"], 3, 4) == ["a/x", "a/x", "b/y", "c/z"]
    And cap_top_rung(["a/x", "c/z"], ["a/x", "b/y", "c/z"], 9, 0) == ["a/x", "c/z"]

  @rule-R6
  Scenario: At the cap the top rung is dropped from the plan
    Then cap_top_rung(["a/x", "a/x", "b/y", "c/z"], ["a/x", "b/y", "c/z"], 4, 4) == ["a/x", "a/x", "b/y"]

  @rule-R6
  Scenario: A plan of only the top rung falls back to the rung below
    Then cap_top_rung(["c/z", "c/z"], ["a/x", "b/y", "c/z"], 4, 4) == ["b/y"]
    And cap_top_rung(["a/x"], ["a/x"], 4, 4) == ["a/x"]

  @rule-R7
  Scenario: With the trace on, a rung that failed trace_format is named
    Then trace_warnings(["a/x", "b/y", "c/z"], [{"model": "a/x", "skills": {"trace_format": {"score": 0.0}}}, {"model": "b/y", "skills": {"trace_format": {"score": 1.0}}}], trace=True) == ["a/x: its interview scored 0.00 on trace_format, and cognitive_trace is on"]

  @rule-R7
  Scenario: With the trace off there are no warnings
    Then trace_warnings(["a/x"], [{"model": "a/x", "skills": {"trace_format": {"score": 0.0}}}], trace=False) == []
