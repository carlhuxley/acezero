# Built 2026-11-08 via `ace tdd --feature features/cycle_progress.feature
#   --impl acezero/cli/progress.py --model openrouter/openai/gpt-6-luna-pro`
#   (7/8 scenarios; "A passed cycle shows its time, attempts and cost"
#   failed all three GREEN attempts and its test was rolled back, though the
#   final code passes it: test added by hand), then part 2 by hand.
#
# `ace tdd` shows each scenario as it starts and how it ended, so a build
# does not look stalled while it works.
#
# Today (checked 2026-11-08): after the header (Project, Playbook, Model,
# Feature) `ace tdd` prints nothing until the build ends, then "Done — N
# cycle(s)" and the cost line. A cycle takes about 26s with
# claude-cli/haiku (README's slugify example: 2 cycles, 53-63s), longer
# with retries. The only sign of progress is a log line per cycle on
# stderr, which the README sends to ace.log. A first ACEZero user's build
# failed straight away into ace.log and they could not tell whether it was
# running.
#
# What a user sees, in the slugify example:
#
#     Feature:    features/slugify.feature
#
#       [1/2] Lowercases and joins words with hyphens
#             passed in 27s · 1 GREEN attempt · $0.0021
#       [2/2] Strips punctuation
#             passed in 26s · 1 GREEN attempt · $0.0022
#
#       Done — 2 cycle(s)
#
# 1. acezero/cli/progress.py: pure, standard library only. Each function
#    returns one line, without a newline.
#    cycle_started(position: int, total: int | None, name: str) -> str
#      [R1] "  [<position>/<total>] <name>", or "  [<position>] <name>" when
#           total is None (a build whose planner picks the cycles, so the
#           count is not known in advance). name is stripped.
#    format_duration(seconds: float) -> str
#      [R2] Rounded to the nearest whole second, halves up; a negative
#           value counts as 0. Under 60: "<s>s". Under 3600: "<m>m <ss>s",
#           seconds two digits. Otherwise "<h>h <mm>m", minutes two digits
#           and the seconds dropped.
#    format_cost(cost_usd: float | None, priced_calls: int, llm_calls: int)
#        -> str | None
#      [R3] None when llm_calls is 0 (no model was called, so there is
#           nothing to price). "cost unknown" when cost_usd is None.
#           Otherwise "$" and cost_usd to 4 decimal places, followed by
#           " (<n> of <llm_calls> calls unpriced)" when n = llm_calls -
#           priced_calls is above 0, as the build's cost line does.
#    cycle_finished(outcome: str, *, seconds: float, green_attempts: int = 0,
#        cost_usd: float | None = None, priced_calls: int = 0,
#        llm_calls: int = 0, detail: str | None = None) -> str
#      [R4] Eight spaces, then parts joined by " · ": the outcome, followed
#           by " in <format_duration(seconds)>" except for "skipped"; then
#           "1 GREEN attempt" or "<n> GREEN attempts" when green_attempts
#           is above 0; then format_cost(...) when it is not None.
#           outcome is one of "passed", "already satisfied", "failed" and
#           "skipped"; any other raises ValueError naming it.
#      [R5] When detail has a non-blank line, " — " and its first non-blank
#           line, stripped, are appended. A line over 120 characters is
#           cut to its first 119 and "…".
#
# 2. Hand-written after the build (glue):
#    - IterativeTDDRunner takes progress=None: an object with
#      started(position, total, name) and finished(outcome, *, seconds,
#      cycle=None, detail=None). Gherkin-driven runs call started before
#      each selected scenario (total = the number selected) and finished
#      after it: "skipped" with the reason for a scenario with the same
#      steps as an earlier one or an existing test; "failed" with "could
#      not plan a test for this scenario" when planning fails; otherwise
#      "already satisfied", "passed" or "failed" (with the cycle's error)
#      from the CycleResult. Planner-driven runs pass total None.
#    - acezero/cli/main.py's `ace tdd` passes a printer that writes
#      cycle_started and cycle_finished lines to stdout, flushed, with
#      seconds measured around the cycle and cost from
#      build_cost.cycle_cost(cycle.token_usage). The MCP server and
#      `ace project` pass none, so they print nothing new.
#    - Tests for the glue: tests/test_cycle_progress_wiring.py, by hand.
#    - README "Your first build": the sample output gains the progress
#      lines.
#
# Testing strategy: plain calls with literal values; compare whole lines.

Feature: Progress for each scenario while ace tdd runs
  As someone waiting on a build
  I want to see each scenario start and how it ended, with its time and cost
  So that I can tell a slow build from a stuck one

  @rule-R1
  Scenario: A cycle's start shows its place in the build
    When cycle_started is called with 1, 2 and "Lowercases and joins words with hyphens"
    And cycle_started is called with 3, None and " Strips punctuation "
    Then the lines are "  [1/2] Lowercases and joins words with hyphens" and "  [3] Strips punctuation"

  @rule-R2
  Scenario: Durations read as seconds, minutes or hours
    When format_duration is called with 0.4, 26.6, 59.5, 72, 3599.4, 3725 and -3
    Then the results are "0s", "27s", "1m 00s", "1m 12s", "59m 59s", "1h 02m" and "0s"

  @rule-R3
  Scenario: Cost reads as dollars, unknown, or partly unpriced
    When format_cost is called with (0.00214, 4, 4), (None, 0, 4), (0.0101, 3, 4), (0.0, 2, 2) and (None, 0, 0)
    Then the results are "$0.0021", "cost unknown", "$0.0101 (1 of 4 calls unpriced)", "$0.0000" and None

  @rule-R4
  Scenario: A passed cycle shows its time, attempts and cost
    When cycle_finished is called with "passed", seconds 26.6, green_attempts 1, cost_usd 0.00214, priced_calls 4 and llm_calls 4
    Then the line is "        passed in 27s · 1 GREEN attempt · $0.0021"

  @rule-R4
  Scenario: Parts with nothing to show are left out
    When cycle_finished is called with "already satisfied", seconds 9.2, green_attempts 0, cost_usd 0.0008, priced_calls 2 and llm_calls 2
    And cycle_finished is called with "failed", seconds 72, green_attempts 3, cost_usd None, priced_calls 0 and llm_calls 0
    Then the lines are "        already satisfied in 9s · $0.0008" and "        failed in 1m 12s · 3 GREEN attempts"

  @rule-R4
  Scenario: Skipped cycles show no time, and unknown outcomes are refused
    When cycle_finished is called with "skipped" and seconds 0
    Then the line is "        skipped"
    And cycle_finished with outcome "done" raises ValueError whose message contains "done"

  @rule-R5
  Scenario: A failure shows the first line of its reason
    When cycle_finished is called with "failed", seconds 72, green_attempts 3, cost_usd None, priced_calls 0, llm_calls 12 and detail "\n  TEST_FAILED: assert 'hi-there!' == 'hi-there'  \nE  more output"
    Then the line is "        failed in 1m 12s · 3 GREEN attempts · cost unknown — TEST_FAILED: assert 'hi-there!' == 'hi-there'"

  @rule-R5
  Scenario: A long reason is cut, a blank one is left out
    When cycle_finished is called with "skipped", seconds 0 and a detail of 130 "x" characters
    And cycle_finished is called with "skipped", seconds 0 and detail "  \n "
    Then the first line is "        skipped — " followed by 119 "x" characters and "…"
    And the second line is "        skipped"
