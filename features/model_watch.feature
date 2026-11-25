# Not built yet. Build after part 2 of features/playbook_ids.feature, whose
# run journal and rollback_run the trial uses:
#   ace tdd --feature features/model_watch.feature \
#     --impl acezero/utils/model_watch.py \
#     --model openrouter/openai/gpt-6-luna-pro
# then the glue below by hand.
#
# Trying a new model should be cheap and safe: a build warns early when the
# model is doing badly, can stop itself, and a model with no track record
# runs as a trial whose playbook changes are undone unless it earns them.
#
# Today (checked 2026-11-12): on 2026-11-12 a patcher build was run with
# openrouter/mistralai/codestral-2508, as an experiment. The signs were
# there from the first cycle: after cycle 1 (06:20, $0.03) all 3 GREEN
# attempts had failed the trace format; after cycle 3 ($0.10) no scenario
# had passed, against about 90% for gpt-6-luna-pro on recent builds; after
# cycle 6 ($0.22) 11 of 18 attempts were format failures. Nothing said so;
# the build ran to the end (13 cycles, 3 passed, $0.50, 26 minutes). The
# larger cost was the playbook: its Reflector learned 39 rules, removed by
# hand afterwards, and evicted 47 older ones, now lost.
# - History exists: acezero/utils/cycle_routing.py's model_stats(events,
#   task_type) counts GREEN attempts and passes per model from
#   CYCLE_COMPLETED events, and acezero/agents/cycle_router.py's
#   audit_stats_fn reads them from the local audit DB. Both ship in
#   ACEZero.
# - ADR 005's cold-start calibration runs a calibration task before
#   routing; it does not watch a build or protect the playbook, so it is
#   not the base here.
# - Each cycle's CycleResult has attempt_errors: one entry per GREEN
#   attempt, None when it passed, else {"type", "message"} with types such
#   as "TRACE_INVALID", "TEST_FAILED", "PATCH_APPLY_FAILED".
#
# 1. acezero/utils/model_watch.py: pure, standard library only. A cycle is
#    a dict {"outcome": "passed" | "failed" | "already satisfied" |
#    "skipped", "attempt_errors": list[dict | None], "cost_usd": float |
#    None}. A cycle is decided when its outcome is "passed" or "failed".
#    The build's GREEN attempts are the attempt_errors entries of its
#    decided cycles; an attempt passed when its entry is None. A percentage
#    is the ratio times 100, rounded half up to a whole number.
#   [R1] format_warning(cycles, model) -> str | None. When the build has at
#        least 3 GREEN attempts and at least half of them have type
#        "TRACE_INVALID":
#        "  ! <model>: <t> of <a> GREEN attempts so far failed the trace format; the model is not following ACE's protocol, and retries rarely fix that."
#        Otherwise None.
#   [R2] pass_rate_warning(cycles, model, baseline, remaining) -> str |
#        None. None until at least 3 cycles are decided. baseline is None or
#        {"model": str, "attempts": int, "passes": int}.
#        - With a baseline, when the build's attempt pass rate is below half
#          the baseline's:
#          "  ! <model>: <p> of <d> scenarios passed so far (<x>% of GREEN attempts); <baseline model> passes <y>% on this kind of task."
#        - With no baseline, when no decided cycle passed:
#          "  ! <model>: none of the first <d> scenarios passed, and there is no history to compare with."
#        - Otherwise None.
#        When any cycle (decided or not) has a cost_usd that is not None,
#        the warning goes on with " $<spent> spent so far" (spent = the sum
#        of those costs), then, when remaining > 0, "; about $<more> more
#        for the <remaining> scenario(s) left" (more = spent / the number
#        of cycles with a cost * remaining), then "."; amounts have 2
#        decimal places, rounded half up. With no cost it ends at the
#        sentence above.
#   [R3] baseline_for(stats, model, *, min_attempts=20) -> dict | None.
#        stats is model_stats' result for the build's task type, {model:
#        {"attempts", "passes"}}. The model's own entry when it has at least
#        min_attempts attempts; else the other model with the most
#        attempts, when it has at least min_attempts (ties: the name first
#        in sorted order); else None. The result is {"model", "attempts",
#        "passes"}.
#   [R4] should_stop(cycles, stop_loss) -> bool: True when stop_loss is an
#        int >= 1 and the last stop_loss decided cycles all failed (cycles
#        that are not decided are skipped over, not counted). False when
#        stop_loss is None or fewer cycles are decided.
#   [R5] is_trial(stats, model, *, min_attempts=20) -> bool: True when the
#        model has fewer than min_attempts attempts in stats (no entry is
#        0).
#   [R6] trial_verdict(cycles, baseline) -> "keep" | "roll back". "keep"
#        when at least 3 cycles are decided and either the baseline is not
#        None and the build's attempt pass rate is at least the baseline's,
#        or the baseline is None and every decided cycle passed. Otherwise
#        "roll back" (too little evidence counts against the model).
#   [R7] trial_summary(model, verdict, cycles, *, run_id, counts=None) ->
#        str, where counts is rollback_run's result:
#        - "keep": "Trial of <model>: kept what it learned (<p> of <d> scenarios passed, <x>% of GREEN attempts)."
#        - "roll back": "Trial of <model>: rolled back run <run_id>: <archived> learned rule(s) archived, <restored> evicted rule(s) restored, <reverted> feedback change(s) undone. To keep a rule: ace playbook restore <id>."
#        With fewer than 1 decided cycle, the "keep" form's parenthesis
#        reads "(no scenario decided)".
#
# 2. Glue, by hand after the build:
#   - acezero/cli/main.py, `ace tdd`: new options --stop-loss N (default
#     none) and --trial / --no-trial (default: is_trial). Both apply to a
#     build with one model: --model, or a ladder of one rung. Ladder
#     builds with several rungs are unchanged.
#   - _TerminalProgress keeps a cycle dict per finished cycle (outcome from
#     finished(), attempt_errors from CycleResult, cost_usd from
#     cycle_cost) and, after each, prints format_warning and
#     pass_rate_warning when not None, each kind at most once per build.
#     baseline comes from baseline_for(audit_stats_fn(<audit db>)(task
#     type), model). It has should_stop(), which IterativeTDDRunner's
#     Gherkin loop calls after each cycle when the hook has it; when True,
#     no further scenario runs, the rest are False in scenario_outcomes,
#     and ace tdd prints "Stopped: <N> scenarios in a row failed
#     (--stop-loss <N>)." before its summary.
#   - Trial: before the build, ace tdd prints "Trial of <model>: no track
#     record on <task type>; what it learns is rolled back unless it does
#     as well as <baseline model>." (or "... unless every scenario
#     passes." with no baseline). After the build, in a finally block so
#     an interrupted trial is rolled back too, it calls trial_verdict and,
#     for "roll back", the build's PlaybookManager.rollback_run(playbook,
#     run_id) (features/playbook_ids.feature part 2), then prints
#     trial_summary. With --skip-learn there is nothing to roll back; the
#     summary is still printed with counts all 0.
#   - Tests: the pod-free CLI path with a stub runner that reports chosen
#     cycles: warnings printed once, a stop after N failures, a trial
#     rolled back (rollback_run called once with the run id) and kept.
#
# Not in scope: ladder builds with several models; a cost forecast before
# the build starts; changing ADR 005's calibration; ace project.
#
# Testing strategy: plain dicts in, exact strings and values out.
#
# Import as:
#   from acezero.utils.model_watch import (
#       baseline_for, format_warning, is_trial, pass_rate_warning,
#       should_stop, trial_summary, trial_verdict,
#   )

Feature: A build warns early when its model is doing badly, and a new model runs as a trial
  As someone trying a new model in ace tdd
  I want to hear early when it is failing, and its playbook changes undone unless it earns them
  So that an experiment costs little and never damages the playbook

  @rule-R1
  Scenario: Most attempts failing the trace format warns at once
    Given cycles [{"outcome": "failed", "attempt_errors": [{"type": "TRACE_INVALID", "message": "m"}, {"type": "TRACE_INVALID", "message": "m"}, {"type": "TEST_FAILED", "message": "m"}], "cost_usd": 0.03}]
    When format_warning is called with them and model "openrouter/mistralai/codestral-2508"
    Then the result is "  ! openrouter/mistralai/codestral-2508: 2 of 3 GREEN attempts so far failed the trace format; the model is not following ACE's protocol, and retries rarely fix that."

  @rule-R1
  Scenario: Few format failures, or too few attempts, give no format warning
    When format_warning is called with one failed cycle whose attempt_errors are [{"type": "TRACE_INVALID", "message": "m"}, {"type": "TEST_FAILED", "message": "m"}, {"type": "TEST_FAILED", "message": "m"}] and model "m/x"
    Then the result is None
    And with one failed cycle whose attempt_errors are [{"type": "TRACE_INVALID", "message": "m"}, {"type": "TRACE_INVALID", "message": "m"}] the result is None

  @rule-R2
  Scenario: A pass rate under half the baseline's warns, with the cost so far
    Given 3 failed cycles, each with attempt_errors of 3 {"type": "TEST_FAILED", "message": "m"} and cost_usd 0.04
    And an already satisfied cycle with attempt_errors [] and cost_usd 0.01
    When pass_rate_warning is called with them, model "m/new", baseline {"model": "openrouter/openai/gpt-6-luna-pro", "attempts": 400, "passes": 330} and remaining 9
    Then the result is "  ! m/new: 0 of 3 scenarios passed so far (0% of GREEN attempts); openrouter/openai/gpt-6-luna-pro passes 83% on this kind of task. $0.13 spent so far; about $0.29 more for the 9 scenario(s) left."

  @rule-R2
  Scenario: With no history, a build where nothing passes warns
    Given 3 failed cycles, each with attempt_errors [{"type": "TEST_FAILED", "message": "m"}] and cost_usd None
    When pass_rate_warning is called with them, model "m/new", baseline None and remaining 0
    Then the result is "  ! m/new: none of the first 3 scenarios passed, and there is no history to compare with."

  @rule-R2
  Scenario: No pass-rate warning before 3 decided cycles or when the model keeps up
    Given 2 failed cycles and 1 already satisfied cycle, the failed ones with attempt_errors [{"type": "TEST_FAILED", "message": "m"}]
    When pass_rate_warning is called with them, model "m/new", baseline None and remaining 5
    Then the result is None
    And for 3 cycles where 2 passed with attempt_errors [None] and 1 failed with [{"type": "TEST_FAILED", "message": "m"}], and baseline {"model": "b", "attempts": 100, "passes": 90}, the result is None

  @rule-R3
  Scenario: The baseline is the model's own history, else the most-used other model
    Given stats {"a": {"attempts": 25, "passes": 20}, "b": {"attempts": 300, "passes": 240}, "c": {"attempts": 300, "passes": 100}, "d": {"attempts": 5, "passes": 5}}
    Then baseline_for(stats, "a") is {"model": "a", "attempts": 25, "passes": 20}
    And baseline_for(stats, "d") is {"model": "b", "attempts": 300, "passes": 240}
    And baseline_for(stats, "new") is {"model": "b", "attempts": 300, "passes": 240}
    And baseline_for({"d": {"attempts": 5, "passes": 5}}, "new") is None

  @rule-R4
  Scenario: A build stops after N decided cycles in a row fail
    Given cycles with outcomes "passed", "failed", "already satisfied", "failed", "skipped", "failed"
    Then should_stop(cycles, 3) is True
    And should_stop(cycles, 4) is False
    And should_stop(cycles, None) is False
    And should_stop(cycles with outcomes "failed", "failed", 3) is False

  @rule-R5
  Scenario: A model without enough history is on trial
    Given stats {"a": {"attempts": 25, "passes": 20}, "d": {"attempts": 19, "passes": 19}}
    Then is_trial(stats, "a") is False
    And is_trial(stats, "d") is True
    And is_trial(stats, "new") is True

  @rule-R6
  Scenario: A trial keeps what it learned only when the model earns it
    Given 4 cycles: 3 passed with attempt_errors [None] and 1 failed with [{"type": "TEST_FAILED", "message": "m"}, {"type": "TEST_FAILED", "message": "m"}]
    Then trial_verdict(cycles, {"model": "b", "attempts": 100, "passes": 50}) is "keep"
    And trial_verdict(cycles, {"model": "b", "attempts": 100, "passes": 80}) is "roll back"
    And trial_verdict(cycles, None) is "roll back"
    And trial_verdict(the 3 passed cycles only, None) is "keep"
    And trial_verdict(2 passed cycles only, None) is "roll back"

  @rule-R7
  Scenario: The trial summary says what was kept or undone
    Given 4 cycles: 3 passed with attempt_errors [None] and 1 failed with [{"type": "TEST_FAILED", "message": "m"}, {"type": "TEST_FAILED", "message": "m"}]
    Then trial_summary("m/new", "keep", cycles, run_id="patcher@2026-11-12T06:18:02") is "Trial of m/new: kept what it learned (3 of 4 scenarios passed, 60% of GREEN attempts)."
    And trial_summary("m/new", "roll back", cycles, run_id="patcher@2026-11-12T06:18:02", counts={"archived": 39, "restored": 47, "reverted": 2}) is "Trial of m/new: rolled back run patcher@2026-11-12T06:18:02: 39 learned rule(s) archived, 47 evicted rule(s) restored, 2 feedback change(s) undone. To keep a rule: ace playbook restore <id>."
    And trial_summary("m/new", "keep", [], run_id="r") is "Trial of m/new: kept what it learned (no scenario decided)."
