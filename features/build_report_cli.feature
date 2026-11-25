# Built 2026-11-07 via `ace tdd --feature features/build_report_cli.feature
#   --impl acezero/cli/main.py --model openrouter/openai/gpt-6-luna-pro`
#   (11/11 scenarios, 2,903,407 tokens, $0.2713), then the hand-written
#   part below.
#
# The CLI half of features/build_cost_wiring.feature, specified again
# after review. That build (2026-11-07, 10/11 scenarios) recorded cost in
# the Python pod (kept), failed the runner scenario (hand-written,
# an earlier commit), and its acezero/cli/main.py changes were discarded:
#   - at import, main.py replaced build_cost.feature_report with a wrapper
#     that rewrote string-valued snapshot files, to fit its own test double;
#   - _build_cycles ran its own SQL over every table that looked right, and
#     opened the database read-write, so a missing database was created
#     empty;
#   - `ace report` without --feature refused to run, where the spec reports
#     every build; with --json and no builds it printed [] and exited 0;
#   - it used local time for now;
#   - `ace tdd` neither saved the build's totals nor printed them; no
#     scenario tested that, so it was not built.
# Each rule below has a scenario that the discarded code fails.
#
# Uses acezero/utils/build_cost.py (features/build_cost.feature) as it is:
# build_totals, format_totals, feature_report(snapshot, cycles,
# current_files, *, now), format_report.
#
# 1. acezero/cli/main.py, built by ACE
#    _build_cycles(snapshot) -> list[dict]
#      [R1] The payloads of the CYCLE_COMPLETED events that
#           commit_delta.learned_events(db_path, snapshot["playbook_id"],
#           snapshot["started_at"], snapshot["finished_at"]) returns, in
#           its order; its other events (PATTERN_LEARNED) are left out.
#           _build_cycles runs no SQL of its own.
#      [R2] db_path is default_local_audit_url() with "sqlite:///" removed,
#           as cmd_learn_from_commit does. A database file that does not
#           exist gives [], and no file is created.
#    cmd_report(args) -> int, for `ace report [--project DIR]
#    [--feature FILE] [--json]`; --project defaults to ".".
#      [R3] With --feature, it reports DIR/.ace/runs/<stem>.snapshot.json
#           only. Without, it reports every DIR/.ace/runs/*.snapshot.json,
#           sorted by file name. Both hold with and without --json.
#      [R4] Each report is build_cost.feature_report(snapshot,
#           _build_cycles(snapshot), current_files,
#           now=datetime.now(UTC).replace(tzinfo=None)): UTC, the clock the
#           snapshot's times use. current_files has every path in
#           snapshot["files"] as a key, mapped to the text of DIR/<path>
#           when that is a file, else None.
#      [R5] Without --json it prints format_report of each report, the
#           reports separated by one blank line. With --json it prints
#           json.dumps(reports, indent=2), one list. Exit 0.
#      [R6] --feature FILE with no snapshot: on stderr "error: no snapshot
#           for FILE at PATH; run `ace tdd --feature` first" (FILE as
#           given, PATH the snapshot path), exit 1, nothing on stdout. The
#           same with --json.
#      [R7] No --feature and no snapshot (no DIR/.ace/runs, or none in
#           it): on stderr "error: no builds recorded under
#           DIR/.ace/runs", exit 1, nothing on stdout. The same with --json.
#      [R8] A snapshot that is not valid JSON: on stderr "error: could not
#           read PATH: <reason>", exit 1.
#      [R9] main.py never replaces, wraps or patches a build_cost function,
#           and passes each snapshot to feature_report as read from disk.
#           build_cost.feature_report is the same object before and after
#           importing acezero.cli.main.
#    The `report` subparser is added to _build_parser, and "report":
#    cmd_report to main()'s handlers.
#
# 2. Hand-written after the build: `ace tdd`'s totals. Its tests patch
#    acezero.cli.factory.build_agent, which cannot be imported in ACE's
#    sandbox (see tests/test_cli_main_snapshot.py), so they go in that file.
#    - After the snapshot dict is built and before _write_build_snapshot,
#      snapshot["totals"] = build_totals(_build_cycles(snapshot)), so the
#      written snapshot holds it.
#    - After the "implementation:" line, print
#      f"    cost:            {format_totals(totals)}".
#
# Testing strategy: a temporary project with .ace/runs/*.snapshot.json
# files, and a temporary SQLite audit database at AUDIT_DATABASE_URL
# (tests/conftest.py sets one per test; it does not exist until written)
# with an audit_events table holding CYCLE_COMPLETED and PATTERN_LEARNED
# rows (columns as acezero/utils/commit_delta.py's learned_events reads
# them). Call cmd_report(_build_parser().parse_args(["report", ...])) and
# read capsys. Snapshots are dicts as `ace tdd` writes them: files maps
# each path to {"before": ..., "after": ...}.

Feature: ace report prints each build's cost, attempts and surviving code
  As someone deciding whether ACE's output is worth what it costs
  I want `ace report` to read a build's snapshot and audit cycles back
  So that a feature's cost, attempts and surviving code can be checked after the fact

  @rule-R1
  Scenario: A build's cycles are its CYCLE_COMPLETED payloads in its window
    Given an audit database with CYCLE_COMPLETED rows for playbook "p" at 10:05 and 10:20, a PATTERN_LEARNED row for "p" at 10:10, one CYCLE_COMPLETED for playbook "q" at 10:15, and one for "p" at 11:00
    And a snapshot for playbook "p" from 10:00 to 10:30
    When _build_cycles is called
    Then it returns the payloads of the 10:05 and 10:20 CYCLE_COMPLETED rows, in that order

  @rule-R1
  Scenario: The cycles come from learned_events
    Given commit_delta.learned_events is replaced with a function that records its arguments and returns one CYCLE_COMPLETED event with payload {"cycle": 1} and one PATTERN_LEARNED event
    When _build_cycles is called with a snapshot for playbook "p" from "a" to "b"
    Then learned_events was called with the audit database path, "p", "a" and "b"
    And the result is [{"cycle": 1}]

  @rule-R2
  Scenario: A missing audit database gives no cycles and is not created
    Given AUDIT_DATABASE_URL names a file that does not exist, in a directory that does
    When _build_cycles is called
    Then it returns [] and the file still does not exist

  @rule-R3
  Scenario: Without --feature every build is reported, sorted by name
    Given a project with snapshots b and a
    When `ace report --project DIR` runs
    Then it exits 0 and prints a's report, a blank line, then b's report

  @rule-R3
  Scenario: With --feature only that build is reported, also as JSON
    Given a project with snapshots a and b
    When `ace report --project DIR --feature features/b.feature --json` runs
    Then it exits 0 and prints a JSON list of one report, for "features/b.feature"

  @rule-R4
  Scenario: A deleted file is reported as gone and the clock is UTC
    Given a project with snapshot a, finished "2026-11-01 01:00:00.000000", whose files are "acezero/a.py" (on disk) and "acezero/gone.py" (deleted)
    And a clock where datetime.now(UTC) is 2026-11-01 23:30 UTC and the local datetime.now() is 2026-11-02 09:30
    When `ace report --project DIR --json` runs
    Then the report's age_days is 0 and "acezero/gone.py" has surviving_lines 0
    And feature_report was given current_files with both paths as keys, "acezero/gone.py" mapped to None

  @rule-R5
  Scenario: Text output is each build's format_report
    Given a project with snapshot a and an audit database holding one CYCLE_COMPLETED row in its window
    When `ace report --project DIR --feature features/a.feature` runs
    Then it exits 0 and stdout is format_report(feature_report(...)) of that snapshot and cycle, followed by a newline

  @rule-R6
  Scenario: A missing snapshot is named on stderr, with and without --json
    Given a project with snapshot a
    When `ace report --project DIR --feature features/none.feature` runs, and again with --json
    Then both exit 1 with nothing on stdout
    And stderr starts "error: no snapshot for features/none.feature at " and ends "; run `ace tdd --feature` first"

  @rule-R7
  Scenario: No builds is an error, with and without --json
    Given a project with no .ace/runs, and another whose .ace/runs is empty
    When `ace report --project DIR` runs on each, and again with --json
    Then all four exit 1 with nothing on stdout and stderr "error: no builds recorded under DIR/.ace/runs"

  @rule-R8
  Scenario: An unreadable snapshot is an error
    Given a project whose .ace/runs/a.snapshot.json holds "{not json"
    When `ace report --project DIR` runs
    Then it exits 1 and stderr starts "error: could not read " and names the snapshot's path

  @rule-R9
  Scenario: Importing the CLI leaves build_cost untouched
    Given build_cost.feature_report, format_report, build_totals and format_totals as imported before acezero.cli.main
    When acezero.cli.main is imported (reloaded)
    Then each build_cost function is the same object as before
