# Built 2026-11-07, in part: `ace tdd --feature features/build_cost_wiring.feature
#   --impl acezero/analytics/token_efficiency.py
#   --edit acezero/agents/python_language_pod.py
#   --edit acezero/agents/tdd_cycle_runner.py
#   --edit acezero/cli/main.py --model openrouter/openai/gpt-6-luna-pro`
#   passed 10 of 11 scenarios. Kept: parts 1 and 2. Part 3 failed
#   in the build and was hand-written. Part 4's cli/main.py
#   changes were discarded and are re-specified, with rules, in
#   features/build_report_cli.feature; its scenarios here are superseded.
#
# Puts acezero/utils/build_cost.py (features/build_cost.feature) to work:
# record each cycle's tokens and reported cost in the audit log, total
# them for each `ace tdd` build, and add `ace report`.
#
# 1. acezero/analytics/token_efficiency.py: TokenUsage gains
#      llm_calls: int = 0
#      priced_calls: int = 0
#      cost_usd: float | None = None
#    after its existing fields. The defaults keep every other pod (Go,
#    TypeScript, simulation) working unchanged; their cycles then show as
#    unpriced, which is true. Wiring them is a follow-up.
#
# 2. acezero/agents/python_language_pod.py: _intercept_tokens's wrapper
#    also counts each generate() call in self._llm_calls, and, when the
#    result's "cost_usd" is an int or float (not a bool) and >= 0, adds it
#    to self._cost_usd and counts it in self._priced_calls. _record_usage
#    passes llm_calls, priced_calls and cost_usd (None when priced_calls
#    is 0) to TokenUsage, and resets all three with the token counts.
#    __init__ starts them at 0, 0 and 0.0.
#
# 3. acezero/agents/tdd_cycle_runner.py, _emit_cycle_completed: the
#    payload is updated with cycle_cost(result.token_usage), adding
#    input_tokens, output_tokens, llm_calls, priced_calls and cost_usd.
#    Replace the comment saying cost is deliberately omitted with: cost is
#    only what the provider reported (None when it reported none), never
#    estimated; quality_score and complexity are still omitted.
#
# 4. acezero/cli/main.py:
#    - _build_cycles(snapshot) -> list[dict]: the CYCLE_COMPLETED payloads
#      of the build, read with commit_delta.learned_events(db_path,
#      snapshot["playbook_id"], snapshot["started_at"],
#      snapshot["finished_at"]), where db_path comes from
#      default_local_audit_url() as cmd_learn_from_commit does. [] when
#      the database is missing.
#    - ace tdd: after building the snapshot dict and before writing it,
#      sets snapshot["totals"] = build_totals(_build_cycles(snapshot)),
#      and after the existing "Done"/"Incomplete" lines prints
#      f"    cost:            {format_totals(totals)}".
#    - New subcommand `ace report [--project DIR] [--feature FILE] [--json]`
#      (cmd_report). --project defaults to ".". With --feature it reports
#      .ace/runs/<stem>.snapshot.json; without, every *.snapshot.json under
#      .ace/runs, sorted by name. For each snapshot it calls
#      feature_report(snapshot, _build_cycles(snapshot), current_files,
#      now=datetime.now(UTC).replace(tzinfo=None)), where current_files
#      reads each snapshot file path under the project (None when missing).
#      It prints format_report for each, separated by a blank line, or with
#      --json one JSON list of the report dicts. Exit 0. With --feature and
#      no snapshot: "error: no snapshot for FILE at PATH; run `ace tdd
#      --feature` first" on stderr, exit 1. Without --feature and no
#      snapshots: "no builds recorded under DIR/.ace/runs" on stderr, exit 1.
#
# Known limit: builds from before the src/ -> acezero/ rename name their
# files under src/, which no longer exist, so they show 0% survival.
# `ace report` does not map renames (learn-from-commit's --renamed does).
#
# Testing strategy: the pod with a fake llm_client whose generate() returns
# dicts, as tests/test_python_language_pod*.py do; the runner with a pod
# double whose token_usage holds TokenUsage entries and a recording audit
# client; the CLI with a temporary project and a temporary SQLite audit
# database (AUDIT_DATABASE_URL, which tests/conftest.py already sets per
# test) holding CYCLE_COMPLETED rows.

Feature: Record each build's cost and report it per feature
  As someone deciding whether ACE's output is worth what it costs
  I want every cycle's tokens and reported cost in the audit log, and `ace report` to read them back
  So that a feature's cost, attempts and surviving code can be checked after the fact

  Scenario: TokenUsage has call counts and cost with safe defaults
    When TokenUsage(cycle_number=1, input_tokens=10, output_tokens=5) is created
    Then llm_calls is 0, priced_calls is 0 and cost_usd is None

  Scenario: The Python pod counts calls and adds up reported cost
    Given a Python pod whose LLM client returns (prompt 100, completion 20, cost_usd 0.001), (100, 20, cost_usd 0.002) and (50, 10, no cost_usd)
    When three calls are made and _record_usage(1) is called
    Then the recorded TokenUsage has input_tokens 250, output_tokens 50, llm_calls 3, priced_calls 2 and cost_usd 0.003

  Scenario: A boolean or negative cost is not a price
    Given a Python pod whose LLM client returns cost_usd True, then cost_usd -1.0
    When two calls are made and _record_usage(1) is called
    Then llm_calls is 2, priced_calls is 0 and cost_usd is None

  Scenario: Recording usage starts the next cycle from zero
    Given the pod above after _record_usage(1)
    When _record_usage(2) is called with no calls in between
    Then the second TokenUsage has 0 tokens, llm_calls 0, priced_calls 0 and cost_usd None

  Scenario: CYCLE_COMPLETED carries the cycle's tokens and cost
    Given a runner whose pod's token usage is (input 100, output 20, llm_calls 2, priced_calls 2, cost_usd 0.0012)
    When a cycle completes
    Then the CYCLE_COMPLETED payload has input_tokens 100, output_tokens 20, llm_calls 2, priced_calls 2 and cost_usd 0.0012

  Scenario: A build's cycles are read from its audit window
    Given an audit database with CYCLE_COMPLETED rows for playbook "p" at 10:05 and 10:20, one for playbook "q" at 10:10, and one for "p" at 11:00
    And a snapshot for playbook "p" from 10:00 to 10:30
    When _build_cycles is called
    Then it returns the payloads of the 10:05 and 10:20 rows, in order

  Scenario: With no audit database a build has no cycles
    Given AUDIT_DATABASE_URL points at a file that does not exist
    When _build_cycles is called
    Then it returns []

  Scenario: ace report prints a feature's report
    Given a project with .ace/runs/x.snapshot.json and its generated file on disk
    When `ace report --project DIR --feature features/x.feature` runs
    Then it exits 0 and prints format_report of that build's feature_report

  Scenario: ace report --json prints the report dicts
    Given a project with snapshots x and y
    When `ace report --project DIR --json` runs
    Then it exits 0 and prints a JSON list of two reports, x before y

  Scenario: ace report names a missing snapshot
    When `ace report --project DIR --feature features/none.feature` runs on a project with no such snapshot
    Then it exits 1 and stderr contains "no snapshot for features/none.feature"

  Scenario: ace report with no builds says so
    When `ace report --project DIR` runs on a project with no .ace/runs
    Then it exits 1 and stderr contains "no builds recorded under"
