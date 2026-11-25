# Not built yet. Build features/file_attribution.feature first, then:
#   `ace tdd --feature features/file_history_report.feature
#     --impl acezero/utils/build_cost.py --edit acezero/utils/commit_delta.py
#     --edit acezero/cli/main.py --model openrouter/openai/gpt-6-luna-pro`
#
# `ace report` shows each file's history: the scenarios that wrote it and
# whether they passed, its survival, and the manual changes made to it
# after the build. A feature's pass or fail no longer hides which of its
# files were right.
#
# Today (checked 2026-11-07): `ace report` prints the feature's
# passed/failed and per-file survival. build_cost_wiring reads "failed"
# (1 of 11 scenarios) beside python_language_pod.py and token_efficiency.py
# at 100%, kept as written, while its cli/main.py code was discarded and
# re-specified. MANUAL_CODE_CHANGE events record those hand changes
# ({"commit", "files", "reason", ...}) but the report does not read them.
#
# Uses IMPLEMENTATION_GENERATED's "files" and "test_id"
# (features/file_attribution.feature). Events from before it have only
# "file"; they are read as files [file].
#
# 1. acezero/utils/build_cost.py (pure)
#    file_history(impl_events, cycles, manual_changes) -> dict
#      impl_events: IMPLEMENTATION_GENERATED payloads whose "files" are
#      snapshot keys (the CLI maps them, [R7]). cycles: CYCLE_COMPLETED
#      payloads. manual_changes: MANUAL_CODE_CHANGE payloads made after
#      the build.
#      [R1] {path: {"scenarios": [...], "manual_changes": [...]}} for every
#           path named in an impl event's "files" or a manual change's
#           "files". scenarios: {"scenario": name, "passed": bool or None}
#           once per name, in first-seen order, where name is the
#           impl event's test_id after its first "::" (the whole test_id
#           when it has none) and passed is the "success" of the last
#           cycle with the same test_id, None when there is none. An impl
#           event without a test_id is skipped.
#      [R2] manual_changes: {"commit": str, "reason": str} once per commit,
#           in the order given; a missing reason is "".
#    file_status(file_entry) -> str
#      file_entry: a feature_report files entry with history.
#      [R3] "changed by hand" when its manual_changes is not empty; else
#           "kept" when surviving_lines == generated_lines; else "not kept"
#           when surviving_lines is 0; else "partly kept".
#    feature_report(snapshot, cycles, current_files, *, now, history=None)
#      [R4] With history, each files entry gains "scenarios" and
#           "manual_changes" from history (both [] for a path history
#           lacks) and "status" = file_status(entry). Without history,
#           the entries are exactly as today.
#    format_report(report)
#      [R5] When the report's file entries have "status", each file line
#           becomes "  {path}: {s}/{g} lines survive ({pct}%), {status}",
#           followed by " ({commits joined ', '})" when manual_changes is
#           not empty. When "scenarios" is not empty, the next line is
#           "    scenarios: " + "; ".join(f"{name} ({passed|failed|unknown})").
#           Without "status" the lines are exactly as today.
#
# 2. acezero/utils/commit_delta.py
#      [R6] build_events(db_path, playbook_id, started_at, finished_at,
#           event_types) -> list[dict]: learned_events' query and result
#           shape, for the given event types; learned_events(...) becomes
#           build_events(..., LEARNED_EVENT_TYPES) and is otherwise
#           unchanged. manual_changes_since(db_path, playbook_id, since) ->
#           list[dict]: the payloads of MANUAL_CODE_CHANGE events with
#           timestamp > since and playbook_id equal to playbook_id or NULL
#           (older manual changes have none), by row id. Both: [] when the
#           database does not exist, which is opened read-only and never
#           created.
#
# 3. acezero/cli/main.py, cmd_report
#      [R7] For each snapshot it reads the build window's
#           IMPLEMENTATION_GENERATED events with build_events, maps each
#           event's "files" (or [file] when it has no "files") from the
#           absolute paths recorded to snapshot keys (the key k with
#           project_root / k resolving to the same path; a path that
#           matches no key is dropped), reads manual changes with
#           manual_changes_since(db, playbook_id, snapshot["finished_at"]),
#           and passes file_history(...) as history to feature_report.
#      [R8] --json reports include the history fields; the text output
#           is format_report's. With no audit database, history is
#           file_history([], [], []), and every file's status follows
#           from its survival.
#
# Testing strategy: part 1 with plain dicts. Part 2 with a temporary SQLite
# database holding an audit_events table (columns as learned_events reads
# them, plus playbook_id), as tests/test_build_report_cli.py does. Part 3
# with a temporary project and cmd_report(_build_parser().parse_args(...)),
# as tests/test_build_report_cli.py does.

Feature: ace report shows each file's history
  As someone deciding what of a build was worth keeping
  I want each file's scenarios, survival and manual changes beside the feature's outcome
  So that a failed feature's good files, and a passed feature's discarded ones, are visible

  @rule-R1
  Scenario: A file's scenarios and their outcomes come from the build's events
    Given impl events {"files": ["a.py"], "test_id": "t.py::One"}, {"files": ["a.py", "b.py"], "test_id": "t.py::Two"} and {"files": ["a.py"], "test_id": "t.py::One"}
    And cycles {"test_id": "t.py::One", "success": false} then {"test_id": "t.py::One", "success": true}, and {"test_id": "t.py::Two", "success": false}
    When file_history is called with no manual changes
    Then "a.py" has scenarios [{"scenario": "One", "passed": true}, {"scenario": "Two", "passed": false}]
    And "b.py" has scenarios [{"scenario": "Two", "passed": false}]

  @rule-R1
  Scenario: A scenario with no cycle is unknown, and an event without a test_id is skipped
    Given impl events {"files": ["a.py"], "test_id": "Three"} and {"files": ["b.py"]}
    When file_history is called with no cycles and no manual changes
    Then "a.py" has scenarios [{"scenario": "Three", "passed": None}] and "b.py" is absent

  @rule-R2
  Scenario: Manual changes are listed once per commit
    Given manual changes {"commit": "abc", "files": ["a.py", "c.py"], "reason": "fix"}, {"commit": "abc", "files": ["a.py"], "reason": "fix"} and {"commit": "def", "files": ["a.py"]}
    When file_history is called with no impl events
    Then "a.py" has manual_changes [{"commit": "abc", "reason": "fix"}, {"commit": "def", "reason": ""}] and scenarios []
    And "c.py" has manual_changes [{"commit": "abc", "reason": "fix"}]

  @rule-R3
  Scenario: A file's status follows its manual changes, then its survival
    When file_status is called on entries (2 of 2 surviving, manual change "abc"), (2 of 2, none), (0 of 2, none) and (1 of 2, none)
    Then the results are "changed by hand", "kept", "not kept" and "partly kept"

  @rule-R4
  Scenario: With history the report's files carry it
    Given a snapshot with files "a.py" and "b.py", each one line, both created by the build and both unchanged since
    And history for "a.py" only, with scenario One passed and manual change "abc"
    When feature_report is called with that history
    Then "a.py" has status "changed by hand" and its scenario and manual change
    And "b.py" has scenarios [], manual_changes [] and status "kept"
    And without history neither entry has "status"

  @rule-R5
  Scenario: The report prints each file's status, commits and scenarios
    Given the feature report above, with history
    When format_report is called
    Then it has the lines "  a.py: 1/1 lines survive (100%), changed by hand (abc)" and "    scenarios: One (passed)"
    And "  b.py: 1/1 lines survive (100%), kept" with no scenarios line after it

  @rule-R6
  Scenario: Build events and manual changes are read from the audit database
    Given an audit database with, for playbook "p", IMPLEMENTATION_GENERATED at 10:05, CYCLE_COMPLETED at 10:06, MANUAL_CODE_CHANGE at 09:00 and at 11:00, and a MANUAL_CODE_CHANGE with no playbook_id at 12:00, and one for playbook "q" at 11:30
    When build_events(db, "p", "10:00", "10:30", ("IMPLEMENTATION_GENERATED",)) and manual_changes_since(db, "p", "10:30") are called
    Then the first returns only the 10:05 event, with its payload parsed
    And the second returns the payloads of the 11:00 and 12:00 changes, in that order
    And learned_events(db, "p", "10:00", "10:30") still returns only the CYCLE_COMPLETED event

  @rule-R6
  Scenario: A missing audit database is not created
    Given a database path that does not exist, in a directory that does
    When build_events and manual_changes_since are called on it
    Then both return [] and the file still does not exist

  @rule-R7
  Scenario: ace report maps recorded paths to snapshot keys and reads later manual changes
    Given a project with snapshot x whose files are "acezero/a.py" and "acezero/b.py", finished at 10:30
    And an audit database with an IMPLEMENTATION_GENERATED event at 10:05 whose "files" is [the absolute path of acezero/b.py, "/elsewhere/c.py"] and "test_id" "t.py::One", a CYCLE_COMPLETED "t.py::One" success true at 10:06, an older event at 10:10 with only "file" = the absolute path of acezero/a.py and test_id "t.py::Two", and a MANUAL_CODE_CHANGE at 11:00 naming "acezero/a.py" with commit "abc"
    When `ace report --project DIR --feature features/x.feature --json` runs
    Then "acezero/b.py" has scenarios [{"scenario": "One", "passed": true}]
    And "acezero/a.py" has scenarios [{"scenario": "Two", "passed": null}], manual_changes [{"commit": "abc", "reason": ""}] and status "changed by hand"
    And no file "/elsewhere/c.py" appears

  @rule-R8
  Scenario: Without an audit database every file still has a status
    Given a project with snapshot x whose file "acezero/a.py" is unchanged since the build, and no audit database
    When `ace report --project DIR --feature features/x.feature` runs
    Then it exits 0 and prints "  acezero/a.py: 1/1 lines survive (100%), kept"
