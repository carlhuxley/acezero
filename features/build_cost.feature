# Built 2026-11-07 via `ace tdd --feature features/build_cost.feature
#   --impl acezero/utils/build_cost.py --model openrouter/openai/gpt-6-luna-pro`,
#   then three more runs with --skip-passed as rules were added (40/40), and
#   small hand fixes after review.
#
# Review of the first build: 18/19 scenarios passed, but it missed the rules
# this header stated with no scenario of their own. survival() and
# feature_report() raised on a deleted file or a None "after"; a bool cost
# raised and None counts raised TypeError; unrecorded_cycles used a rule
# of its own; nothing was rounded; every "#" line was dropped, not just
# SPDX lines; now defaulted to local time. Its cognitive traces took their
# requirements from the scenario alone and called this header's rules
# "not specified". The rules were then marked [R1]..[R13] (see
# features/rule_coverage.feature), each with a tagged scenario.
#
# Review of the second (29/31): the marked rules fixed the crashes, but
# examples that fit both the spec's rule and the code's own let the wrong
# rule through. The [R4] scenario passed while unrecorded_cycles still
# skipped already-satisfied cycles and counted recorded unpriced ones (one
# of each, so 2 either way). A cost with priced_calls 0 came back as the
# cost ([R2]), and no calls with cost 0.0 was complete ([R5]). The [R6]
# scenario's second example was wrong (0.03 over 3 passed is 0.01, not
# 0.003333). Each now has a scenario only the spec's rule passes. No trace
# cited a rule id (features/cognitive_trace_spec_rules.feature).
#
# After `ace report` ran on real builds (2026-11-07): survival counted
# every line of a file's "after", so a build that edits an existing module
# looked kept when its own lines were thrown away. build_cost_wiring's
# cli/main.py read 94% though every line ACE wrote there was discarded:
# the 94% was the module's existing code. Survival now counts only the
# lines a build added or changed ([R14]..[R16]).
#
# Why: ACE can show that a build passed its spec, but not what it cost or
# how much of its output people kept. The LLM clients already return token
# counts (and OpenRouter and the Claude CLI return a cost), but
# CYCLE_COMPLETED records neither, so no build or feature can be costed.
# Checked 2026-11-07: 1 of 1,307 CYCLE_COMPLETED events mentions tokens or
# cost. This module turns per-call usage into per-cycle cost, per-cycle
# cost into build totals, and a build snapshot plus today's files into a
# per-feature report: cost, attempts, outcome, and how much of the
# generated code is still there.
#
# Rule: a cost is only ever what a provider reported. ACE has no pricing
# table and never estimates (see per_cycle_model_routing.feature: the
# broker never routes on made-up numbers). A call that reported no cost is
# "unpriced"; a cycle recorded before this feature is "unrecorded". Both
# are counted and shown, never treated as free. A reported 0.0 (a free
# model) is a real price.
# The Claude CLI's total_cost_usd is the API-equivalent price; on a
# subscription it is notional, not money spent. It is recorded as reported.
#
# Pure module: no acezero.* imports, standard library only (datetime), so
# it stays importable in the sandbox.
#
#
# Public API (the module starts with the repository's two SPDX header
# lines, like every Python file):
#
#   cycle_cost(token_usage) -> dict
#     token_usage: a list of usage entries, duck-typed: input_tokens,
#     output_tokens, llm_calls, priced_calls, cost_usd, read with getattr.
#     Returns {"input_tokens", "output_tokens", "llm_calls", "priced_calls",
#     "cost_usd"}: the sums of the counts and of the costs.
#     [R1] A count that is missing or not an int counts as 0, and a bool is
#          not an int here. A cost that is missing, a bool, or not an int or
#          float counts as None and adds nothing. So older TokenUsage
#          objects without the last three fields still work, and no value
#          ever raises.
#     [R2] cost_usd is None when the summed priced_calls is 0, else the sum
#          of the costs rounded to 6 decimal places.
#
#   build_totals(cycles) -> dict
#     cycles: CYCLE_COMPLETED payload dicts. Keys:
#       cycles            len(cycles)
#       passed            success is True and already_satisfied is not True
#       already_satisfied already_satisfied is True
#       failed            the rest
#       green_attempts    sum of green_attempts
#       first_pass        passed cycles whose green_attempts == 1
#       input_tokens, output_tokens, llm_calls, priced_calls   sums
#       unrecorded_cycles see [R4]
#       cost_usd          see [R2]: None when the summed priced_calls is 0
#       cost_complete     see [R5]
#       elapsed_seconds   sum of elapsed_seconds
#       cost_per_passed_cycle  cost_usd / passed, or None when cost_usd is
#                         None or passed is 0
#     [R3] Payload values follow [R1]: a count that is not an int (a bool
#          included) counts as 0, so green_attempts True is 0 and is not a
#          first pass; a cost or elapsed_seconds that is not an int or
#          float (a bool included) counts as nothing. No value raises.
#     [R4] unrecorded_cycles is the number of payloads with no "llm_calls"
#          key, whatever else they hold: a RED abort or an already
#          satisfied cycle from before cost recording counts too.
#     [R5] cost_complete is True only when llm_calls > 0, priced_calls ==
#          llm_calls and unrecorded_cycles == 0. No cycles, or no calls,
#          is never complete.
#     [R6] cost_usd and cost_per_passed_cycle are rounded to 6 decimal
#          places and elapsed_seconds to 1, so sums of floats never show
#          noise like 0.30000000000000004.
#
#   format_totals(totals) -> str
#     "{cycles} cycle(s) ({passed} passed, {already_satisfied} already
#     satisfied, {failed} failed), {green_attempts} GREEN attempt(s),
#     {input_tokens + output_tokens} tokens, {cost}", where "cycle(s)" is
#     "cycle" for 1 and "cycles" otherwise (likewise "attempt(s)"), and
#     cost is:
#       "$0.0600"                                cost_complete
#       "$0.0120 (2 of 5 calls unpriced)"        cost known, not complete
#     When unrecorded_cycles > 0, "; 1 cycle predates cost recording" or
#     "; 3 cycles predate cost recording" is appended.
#     [R7] When cost_usd is None, cost is just "cost unknown", with no
#          "(N of N calls unpriced)" after it.
#
#   survival(generated, current) -> {"generated_lines", "surviving_lines"}
#     Lines are compared stripped of surrounding whitespace. A generated
#     line survives when the same text is any line of current (so
#     duplicates each count).
#     [R8] Only blank lines and lines starting "# SPDX-" are dropped, from
#          both texts. Other comment lines are code people kept or removed,
#          and count like any other line.
#     [R9] current None (the file is gone) means no line survives, and
#          does not raise.
#
#   changed_survival(before, after, current) -> {"generated_lines", "surviving_lines"}
#     How much of what a build added or changed is still there. survival()
#     above is kept as it is; feature_report uses this instead.
#     [R14] Lines are compared as in [R8] (stripped; blank and "# SPDX-"
#          lines dropped), and a text of None counts as "". For each
#          distinct line, generated = max(0, its count in after - its
#          count in before), and surviving = min(generated, max(0, its
#          count in current - its count in before)). The results are the
#          sums over lines. So lines that were there before the build are
#          never counted, and a copy of a line that was there before does
#          not keep a generated copy alive.
#
#   feature_report(snapshot, cycles, current_files, *, now) -> dict
#     snapshot: a .ace/runs/<stem>.snapshot.json dict (feature, model,
#     success, started_at, finished_at, files: {path: {before, after}}).
#     cycles: the build's CYCLE_COMPLETED payloads. current_files: {path:
#     text or None}. Keys:
#       feature, model, success, finished_at   copied from the snapshot
#                         (a missing model is None)
#       age_days          (now - finished_at).days, finished_at parsed
#                         with datetime.fromisoformat
#       totals            snapshot["totals"] when present, else
#                         build_totals(cycles)
#       files             {path: changed_survival(before, after, current)},
#                         see [R10], [R15] and [R16]
#       generated_lines, surviving_lines   sums over files
#       survival          see [R12]
#       cost_per_surviving_line  round(totals cost_usd / surviving_lines,
#                         6), None when the cost is None or no line survives
#     [R10] files holds only the snapshot files whose "after" is a
#          non-empty str; an "after" of None or "" is skipped, not an
#          error. A path missing from current_files, or mapped to None,
#          counts as deleted ([R9]).
#     [R15] files measures what the build wrote, not the whole file: each
#          entry is changed_survival(the snapshot's "before", its "after",
#          the current text), never survival(after, current). A file
#          entry with no "before" key counts as before None.
#     [R16] A snapshot file the build did not change (generated_lines 0,
#          for example before == after) is left out of files.
#     [R11] now is keyword-only and required: a naive UTC datetime, the
#          same clock as the snapshot's times. There is no default, so the
#          local clock never shifts a build's age.
#     [R12] survival is round(surviving_lines / generated_lines, 2), and
#          None when generated_lines is 0.
#
#   format_report(report) -> str, lines joined with "\n":
#     "{feature}  {model}  built {finished_at[:10]} ({age_days} day(s) ago)  passed|failed"
#     "  " + format_totals(totals)
#     "  {path}: {surviving}/{generated} lines survive ({pct}%)"  per file,
#                         pct = round(100 * ratio)
#     "  overall: {surviving}/{generated} lines survive ({pct}%)"
#                         or "  overall: no generated lines"
#     A model of None prints as "-". "day(s)" is "day" for 1.
#     [R13] File lines are sorted by path, whatever order files is in. The
#          overall line gains ", ${cost:.6f} per surviving line" only when
#          cost_per_surviving_line is known; when it is None nothing is
#          added.

Feature: Cost, attempts and survival of each ACE build
  As someone deciding whether ACE's output is worth what it costs
  I want each build's real cost, attempts and outcome, and how much of its code survives
  So that cost can be weighed against code people kept, not against tokens spent

  Scenario: A cycle's cost is the sum of its usage entries
    Given usage entries (input 100, output 20, llm_calls 2, priced_calls 2, cost_usd 0.0012) and (input 50, output 10, llm_calls 1, priced_calls 1, cost_usd 0.0003)
    When cycle_cost is called
    Then the result is {"input_tokens": 150, "output_tokens": 30, "llm_calls": 3, "priced_calls": 3, "cost_usd": 0.0015}

  @rule-R2
  Scenario: An unreported cost is unknown, not zero
    Given a usage entry (input 100, output 20, llm_calls 2, priced_calls 0, cost_usd None)
    When cycle_cost is called
    Then priced_calls is 0 and cost_usd is None

  Scenario: A free model's reported zero is a real price
    Given a usage entry (input 100, output 20, llm_calls 1, priced_calls 1, cost_usd 0.0)
    When cycle_cost is called
    Then cost_usd is 0.0

  Scenario: Older usage entries without call counts still work
    Given a usage entry with only input_tokens 10 and output_tokens 5
    When cycle_cost is called
    Then the result is {"input_tokens": 10, "output_tokens": 5, "llm_calls": 0, "priced_calls": 0, "cost_usd": None}

  Scenario: A build's cycles add up to its totals
    Given CYCLE_COMPLETED payloads:
      | success | already_satisfied | green_attempts | input_tokens | output_tokens | llm_calls | priced_calls | cost_usd | elapsed_seconds |
      | true    | false             | 1              | 1000         | 200           | 2         | 2            | 0.01     | 30              |
      | true    | false             | 3              | 3000         | 600           | 4         | 4            | 0.03     | 90.5            |
      | false   | false             | 4              | 2000         | 100           | 4         | 4            | 0.02     | 60              |
      | true    | true              | 0              | 0            | 0             | 0         | 0            | None     | 2               |
    When build_totals is called
    Then cycles is 4, passed 2, already_satisfied 1, failed 1, green_attempts 8 and first_pass 1
    And input_tokens is 6000, output_tokens 900, llm_calls 10, priced_calls 10 and unrecorded_cycles 0
    And cost_usd is 0.06, cost_complete is true, elapsed_seconds 182.5 and cost_per_passed_cycle 0.03

  Scenario: Partly priced calls give a partial cost
    Given two passed CYCLE_COMPLETED payloads, one with llm_calls 2, priced_calls 2, cost_usd 0.01 and one with llm_calls 3, priced_calls 1, cost_usd 0.002
    When build_totals is called
    Then cost_usd is 0.012 and cost_complete is false

  Scenario: Cycles recorded before cost recording are counted, not priced
    Given a passed CYCLE_COMPLETED payload with green_attempts 1 and no token or cost keys
    And a passed one with green_attempts 1, llm_calls 2, priced_calls 2 and cost_usd 0.01
    When build_totals is called
    Then unrecorded_cycles is 1, cost_usd is 0.01, cost_complete is false and cost_per_passed_cycle is 0.005

  Scenario: With no priced call the cost is unknown
    Given a passed CYCLE_COMPLETED payload with llm_calls 3 and priced_calls 0
    When build_totals is called
    Then cost_usd is None and cost_per_passed_cycle is None

  Scenario: Complete totals read as one line
    Given the totals of the four-cycle build above
    When format_totals is called
    Then the result is "4 cycles (2 passed, 1 already satisfied, 1 failed), 8 GREEN attempts, 6900 tokens, $0.0600"

  Scenario: Unpriced calls are named in the line
    Given two passed cycles, each with green_attempts 1: input 1000, output 200, llm_calls 2, priced_calls 2, cost_usd 0.01; and input 500, output 100, llm_calls 3, priced_calls 1, cost_usd 0.002
    When format_totals(build_totals(...)) is called
    Then the result is "2 cycles (2 passed, 0 already satisfied, 0 failed), 2 GREEN attempts, 1800 tokens, $0.0120 (2 of 5 calls unpriced)"

  Scenario: An unrecorded cycle reads as unknown cost
    Given one passed cycle with green_attempts 1 and no token or cost keys
    When format_totals(build_totals(...)) is called
    Then the result is "1 cycle (1 passed, 0 already satisfied, 0 failed), 1 GREEN attempt, 0 tokens, cost unknown; 1 cycle predates cost recording"

  Scenario: Survival counts generated lines still present
    When survival("def f():\n    return 1\n\n# SPDX-License-Identifier: Apache-2.0\n", "# header\ndef f():\n    return 2\n") is called
    Then the result is {"generated_lines": 2, "surviving_lines": 1}

  Scenario: Repeated generated lines each count
    When survival("pass\npass\n", "pass\n") is called
    Then the result is {"generated_lines": 2, "surviving_lines": 2}

  @rule-R9
  Scenario: A deleted file keeps nothing
    When survival("a = 1\nb = 2\n", None) is called
    Then the result is {"generated_lines": 2, "surviving_lines": 0}

  Scenario: A feature report weighs the build's cost against the code that survives
    Given a snapshot for "features/x.feature", model "m/1", success true, finished_at "2026-11-01 10:30:00.000000"
    And snapshot files "acezero/x.py" with after "a = 1\nb = 2\nc = 3\nd = 4\n", "tests/test_x.py" with after "t = 1\n", and "acezero/old.py" with after ""
    And one passed cycle with green_attempts 1, input 1000, output 200, llm_calls 2, priced_calls 2 and cost_usd 0.01
    And current files "acezero/x.py" = "a = 1\nb = 2\nc = 30\n" and "tests/test_x.py" = "t = 1\n"
    When feature_report is called with now 2026-11-08 09:00:00
    Then age_days is 6 and files has only "acezero/x.py" (4 generated, 2 surviving) and "tests/test_x.py" (1, 1)
    And generated_lines is 5, surviving_lines 3, survival 0.6 and cost_per_surviving_line 0.003333

  Scenario: A snapshot's own totals are preferred to the audit cycles
    Given the snapshot above with "totals" holding cost_usd 0.5 and passed 1
    When feature_report is called with no cycles
    Then totals is the snapshot's totals and cost_per_surviving_line is 0.166667

  Scenario: Unknown cost and missing files give no per-line cost
    Given the snapshot above, no cycles, and no current files
    When feature_report is called
    Then surviving_lines is 0, survival is 0.0 and cost_per_surviving_line is None

  Scenario: The report reads as a few lines
    Given the feature report above
    When format_report is called
    Then the result is the lines:
      """
      features/x.feature  m/1  built 2026-11-01 (6 days ago)  passed
        1 cycle (1 passed, 0 already satisfied, 0 failed), 1 GREEN attempt, 1200 tokens, $0.0100
        acezero/x.py: 2/4 lines survive (50%)
        tests/test_x.py: 1/1 lines survive (100%)
        overall: 3/5 lines survive (60%), $0.003333 per surviving line
      """

  Scenario: A report with no generated lines says so
    Given a snapshot with model None, finished 1 day before now, whose files all have empty after
    When format_report(feature_report(...)) is called
    Then its first line contains "  -  " and "(1 day ago)" and its last line is "  overall: no generated lines"

  @rule-R1
  Scenario: Unusable usage values add nothing and never raise
    Given usage entries (input True, output "5", llm_calls 1.5, priced_calls None, cost_usd True) and (input 10, output 2, llm_calls 1, priced_calls 1, cost_usd 0.5)
    When cycle_cost is called
    Then the result is {"input_tokens": 10, "output_tokens": 2, "llm_calls": 1, "priced_calls": 1, "cost_usd": 0.5}

  @rule-R2
  Scenario: A cycle's cost is rounded to 6 places
    Given usage entries with llm_calls 1, priced_calls 1 and cost_usd 0.1234567, and with llm_calls 1, priced_calls 1 and cost_usd 0.0000001
    When cycle_cost is called
    Then cost_usd is 0.123457

  @rule-R3
  Scenario: Unusable payload values count as nothing
    Given a CYCLE_COMPLETED payload with success true, green_attempts true, input_tokens None, llm_calls "2", cost_usd True and elapsed_seconds None
    When build_totals is called
    Then it does not raise, passed is 1 and first_pass is 0
    And green_attempts, input_tokens and llm_calls are 0, cost_usd is None and elapsed_seconds is 0.0

  @rule-R4
  Scenario: Every cycle without call counts is unrecorded
    Given CYCLE_COMPLETED payloads with no llm_calls key: one with success false and green_attempts 0, and one with success true, already_satisfied true and green_attempts 0
    And one with success true, green_attempts 1, llm_calls 2, priced_calls 0 and cost_usd None
    When build_totals is called
    Then unrecorded_cycles is 2 and cost_usd is None

  @rule-R5
  Scenario: No cycles or no calls is never a complete cost
    When build_totals is called with [], and with one passed payload with llm_calls 0 and priced_calls 0
    Then cost_complete is false both times

  @rule-R6
  Scenario: Totals are rounded so float sums stay clean
    Given three passed CYCLE_COMPLETED payloads, each with green_attempts 1, llm_calls 1, priced_calls 1, cost_usd 0.1 and elapsed_seconds 0.1
    When build_totals is called
    Then cost_usd is exactly 0.3, elapsed_seconds exactly 0.3 and cost_per_passed_cycle exactly 0.1
    And for three passed payloads with priced cost_usd 0.01, 0.0 and 0.0, cost_per_passed_cycle is 0.003333

  @rule-R7
  Scenario: An unknown cost says only that it is unknown
    Given one passed CYCLE_COMPLETED payload with green_attempts 1, input_tokens 10, output_tokens 5, llm_calls 3, priced_calls 0 and cost_usd None
    When format_totals(build_totals(...)) is called
    Then the result is "1 cycle (1 passed, 0 already satisfied, 0 failed), 1 GREEN attempt, 15 tokens, cost unknown"

  @rule-R8
  Scenario: Comment lines count, SPDX lines do not
    When survival("# a comment\n# SPDX-FileCopyrightText: 2025 X\nx = 1\n", "# a comment\n") is called
    Then the result is {"generated_lines": 2, "surviving_lines": 1}

  @rule-R10
  Scenario: Files with no generated text are skipped and missing files count as deleted
    Given a snapshot whose files are "a.py" with after None, "b.py" with after "x = 1\ny = 2\n", and "c.py" with after "z = 1\n"
    And current files {"b.py": None}
    When feature_report is called
    Then it does not raise and files is {"b.py": {"generated_lines": 2, "surviving_lines": 0}, "c.py": {"generated_lines": 1, "surviving_lines": 0}}

  @rule-R11
  Scenario: The report's clock must be given by keyword
    Given the snapshot of the feature report above
    When feature_report(snapshot, [], {}) is called with no now, and with now passed as a fourth positional argument
    Then both calls raise TypeError

  @rule-R12
  Scenario: Survival is rounded to 2 places
    Given a snapshot with one file whose after is "x = 1\ny = 2\nz = 3\n" and current text "x = 1\n"
    When feature_report is called
    Then survival is 0.33

  @rule-R13
  Scenario: Report lines are sorted by path and an unknown cost adds nothing
    Given a feature report whose files are {"b.py": 1 of 1 surviving, "a.py": 0 of 1 surviving} and whose cost_per_surviving_line is None
    When format_report is called
    Then the "a.py" line comes before the "b.py" line
    And the last line is exactly "  overall: 1/2 lines survive (50%)"

  @rule-R4
  Scenario: An already satisfied cycle from before cost recording is unrecorded
    Given only a CYCLE_COMPLETED payload with success true, already_satisfied true, green_attempts 0 and no llm_calls key
    When build_totals is called
    Then unrecorded_cycles is 1

  @rule-R4
  Scenario: A recorded cycle with unpriced calls is not unrecorded
    Given only a CYCLE_COMPLETED payload with success true, green_attempts 1, llm_calls 2, priced_calls 0 and cost_usd None
    When build_totals is called
    Then unrecorded_cycles is 0, cost_usd is None and cost_complete is false

  @rule-R2
  Scenario: A cost with no priced calls is unknown
    Given a usage entry with llm_calls 1, priced_calls 0 and cost_usd 0.5
    And a passed CYCLE_COMPLETED payload with green_attempts 1, llm_calls 1, priced_calls 0 and cost_usd 0.5
    When cycle_cost is called on the entry and build_totals on the payload
    Then both cost_usd values are None

  @rule-R5
  Scenario: A cost with no calls behind it is not complete
    Given a passed CYCLE_COMPLETED payload with green_attempts 1, llm_calls 0, priced_calls 0 and cost_usd 0.0
    When build_totals is called
    Then cost_complete is false

  @rule-R14
  Scenario: Only the lines a build added or changed count
    When changed_survival("a = 1\nb = 2\n", "a = 1\nb = 3\nc = 4\n", "a = 1\nb = 3\n") is called
    Then the result is {"generated_lines": 2, "surviving_lines": 1}

  @rule-R14
  Scenario: A line that was there before does not keep a generated copy alive
    When changed_survival("pass\n", "pass\npass\n", "pass\n") is called
    Then the result is {"generated_lines": 1, "surviving_lines": 0}

  @rule-R14
  Scenario: A new file counts all its lines, and a deleted one keeps none
    When changed_survival(None, "x = 1\ny = 2\n# SPDX-License-Identifier: Apache-2.0\n", None) is called
    Then the result is {"generated_lines": 2, "surviving_lines": 0}

  @rule-R15
  Scenario: An edited module's report counts only the build's own lines
    Given a snapshot file "acezero/m.py" with before "a = 1\nb = 2\nc = 3\n" and after "a = 1\nb = 2\nc = 3\nd = 4\ne = 5\n"
    And its current text "a = 1\nb = 2\nc = 3\n", with the build's two lines removed
    When feature_report is called
    Then files is {"acezero/m.py": {"generated_lines": 2, "surviving_lines": 0}} and survival is 0.0

  @rule-R16
  Scenario: A file the build did not change is left out
    Given snapshot files "acezero/same.py" with before and after both "a = 1\n", and "acezero/new.py" with before None and after "b = 1\n"
    And current texts equal to their after
    When feature_report is called
    Then files has only "acezero/new.py", with {"generated_lines": 1, "surviving_lines": 1}
