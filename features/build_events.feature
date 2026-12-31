# Pass 1: the build event log, a module on its own. Nothing
# calls it yet; pass 2 wires it into ace tdd, pass 3 is ace watch.
# First run (2026-11-18): 10 of 10 ($0.14, 3 already satisfied). Review:
# GREEN added an off-spec public append(kind, **fields) writing a second
# envelope, took feature_path and cut it with Path.stem, made run_id,
# clock and emit's arguments positional, and returned the event from
# emit. Rule R7 and its scenario were added and built on their own:
#   ace tdd ... --scenario "BuildEventLog has exactly the header's methods and signatures"
# Its first build failed (3 GREEN attempts, $0.03): RED's test rendered the
# signature as text with its own spacing ("None=None" against the header's
# "None = None"), so no code could pass. The scenario now gives the exact
# tuples to compare.
#   ace tdd --feature features/build_events.feature
#     --impl acezero/ui/build_events.py
#     --test tests/test_build_events.py
#     --model openrouter/openai/gpt-6-luna-pro
#
# 2026-11-19: KINDS gains "scenario_start" and
# "scenario_end", so the log says which scenario of how many is running
# and how each ended (ace watch's progress count), and "build_step", for
# the steps before the first scenario and after the last. Delete
# test_build_events_module_is_stdlib_only_with_exact_public_api from
# tests/test_build_events.py by hand first (it pinned the 16 kinds), then:
#   ace tdd --feature features/build_events.feature
#     --impl acezero/ui/build_events.py
#     --test tests/test_build_events.py
#     --scenario "The module is standard library only and exports exactly its four names"
#     --model openrouter/openai/gpt-6-luna-pro
# By hand after it (main.py is out of the sandbox's reach): _build_feature
# wraps _TerminalProgress so that, besides printing, started(position,
# total, name) emits scenario_start (scenario name, data {"position",
# "total"}) and finished(outcome, seconds=, cycle=, detail=) emits
# scenario_end (scenario name, cycle cycle.cycle_number when there is a
# cycle, data {"position", "total", "outcome", "seconds",
# "green_attempts", "cost_usd", "detail"}). Also by hand, in main.py and
# acezero/cli/factory.py, one build_step event per step, data {"stage":
# "prepare" or "finish", "step": name, "passed": True, False or None (not
# a check), "detail": one line, plus the step's own fields}:
#   prepare, in order: "spec checks" (rule coverage and spec lint, each
#   passed or the refusal; for now only passed checks are logged: a build
#   the checks refuse stops before its log opens),
#   "scenarios" ({"all", "to_run", "skipped_passed"} name lists),
#   "models" (the routing summary per role), "playbook" ({"playbook_id",
#   "rules", "curated_served", "over_budget"}), "context" (collaborator
#   and dependency context: which modules, and their sizes in chars);
#   finish, in order: "lint" (ruff findings and fixes), "headers"
#   (licence stamps), "recheck" (tests after lint fixes, passed or not),
#   "record" (the build record and snapshot paths written).
# Steps that happen before the log can open are kept and emitted, in
# order, right after build_start.
#
# 2026-12-17: KINDS gains "mutation_advice", one per cycle, from the
# mutation gate's glue (features/mutation_advice.feature). Added by hand
# with the glue: a one-word change to the set and to the test that pins it.
#
# 2026-12-24: KINDS gains "test_planned", what the planner asked RED for
# (features/red_one_scenario.feature). Added by hand in the same way.
#
# acezero/ui/build_events.py (new). Standard library only, and it imports
# nothing from acezero (ui/ must not pull in anything else). Its public
# names are exactly SCHEMA_VERSION, KINDS, BuildEventLog and read_events;
# private helpers (leading underscore) are allowed. Exact shapes:
#   SCHEMA_VERSION = 1
#   KINDS = frozenset({"build_start", "build_end", "guard_selection",
#       "phase_start", "phase_end", "prompt_context", "test_code",
#       "code_diff", "pulse", "red_rejected", "cognitive_trace",
#       "bullets_retrieved", "bullet_learned", "bullet_retired",
#       "record_written", "reply_delta", "scenario_start",
#       "scenario_end", "build_step", "mutation_advice", "test_planned"})
#   class BuildEventLog:
#       def __init__(self, project_root: Path | str, feature_stem: str, *,
#                    run_id: str | None = None,
#                    clock: Callable[[], datetime] | None = None) -> None
#       path: Path          (attribute)
#       run_id: str         (attribute)
#       def emit(self, kind: str, *, scenario: str | None = None,
#                cycle: int | None = None, phase: str | None = None,
#                data: dict | None = None) -> None
#       def close(self) -> None
#       __enter__ returns self; __exit__ calls close() and returns None
#   def read_events(path: Path | str) -> list[dict]
#
#   [R1] The file. __init__ creates <project_root>/.ace/runs/ (parents too)
#        and opens a new file there named
#        <feature_stem>.<start>.events.jsonl, where <start> is clock() at
#        construction formatted "%Y%m%dT%H%M%SZ". It never overwrites: if
#        that name exists it tries <feature_stem>.<start>-2.events.jsonl,
#        then -3, and so on. self.path is the file opened. clock defaults to
#        datetime.now(timezone.utc); run_id defaults to uuid.uuid4().hex.
#   [R2] The ignore file. __init__ makes sure
#        <project_root>/.ace/runs/.gitignore has a line "*.events.jsonl":
#        if the file is missing it is written as "*.events.jsonl\n"; if it
#        exists without that line, the line is appended (after a newline if
#        the file does not end with one); otherwise it is left unchanged.
#        A target project's events hold its code and prompts, so they stay
#        out of its git history.
#   [R3] One event per line. emit writes one JSON object and a newline,
#        then flushes, so a reader sees each event as soon as it is
#        written. Keys, in this order: "schema" (SCHEMA_VERSION), "run_id",
#        "seq" (0 for the first event of the log, then 1, 2, ...), "time"
#        (clock() at emit, .isoformat(timespec="milliseconds")), "kind",
#        "scenario", "cycle", "phase", "data" (the dict given, or {}).
#        Written with json.dumps(..., ensure_ascii=False, default=str), so
#        a value JSON cannot encode (a Path, a datetime) is written as its
#        str(). Nothing is truncated.
#   [R4] Kinds. emit with a kind not in KINDS raises
#        ValueError(f"unknown build event kind: {kind!r}") and writes
#        nothing. That is a caller bug, the only error emit raises.
#   [R5] A log never breaks a build. An OSError while creating the
#        directory, the ignore file or the events file, or while writing
#        or flushing an event, is logged once with logging.getLogger(
#        "acezero.ui.build_events").warning and disables the log: emit and
#        close then do nothing and never raise. emit after close does
#        nothing. close twice is fine.
#   [R6] Reading. read_events(path) returns the events as dicts, in file
#        order. A last line that has no trailing newline and is not valid
#        JSON is skipped (a build still writing, or one that stopped
#        mid-line). Any other line that is not a JSON object raises
#        ValueError(f"{path}:{n}: not a JSON object"), n counting from 1.
#        An event whose "schema" is greater than SCHEMA_VERSION raises
#        ValueError(f"{path}:{n}: schema {schema} is newer than {SCHEMA_VERSION}").
#        Empty lines are skipped.
#   [R7] Exact shapes. BuildEventLog's methods are exactly __init__,
#        __enter__, __exit__, emit and close, plus private helpers whose
#        names start with one underscore; there is no other writing
#        method, so every line in a file has the R3 envelope. __init__ and
#        emit have exactly the header's parameters: names, kinds
#        (run_id, clock, scenario, cycle, phase and data keyword-only),
#        defaults and annotations as written there (compared with
#        ast.unparse). emit and close return None. feature_stem is used as
#        given, not passed through Path(...).stem.
#   [R8] Pass 2b. BuildEventLog has an attribute project_root, set
#        in __init__ to Path(project_root) before anything that can fail,
#        so it is there even when the log is disabled. Readers use it to
#        write file paths relative to the project. Nothing else changes.
#        Build: ace tdd ... --scenario "The log keeps its project root"
#
# Not in scope: calling the log from ace tdd (pass 2), the data each kind
# carries (pass 2 pins it per kind), ace watch (pass 3), the datagram
# broadcaster and dashboard (acezero/ui/broadcaster.py, dashboard.py), which
# stay unchanged.
#
# Testing strategy: tests/test_build_events.py uses pytest's tmp_path as
# project_root and a clock function defined in the test file that returns
# fixed timezone-aware UTC datetimes (e.g. from an iterator), and passes
# run_id="r1". It reads the file back with path.read_text() and
# json.loads per line (not only with read_events). An OSError is made real,
# not patched: project_root is a path whose ".ace" is an existing regular
# file, so creating .ace/runs fails; for a write failure, a test replaces
# the open file object on the log with one defined in the test whose write
# raises OSError. Logging is checked with caplog. No LLM, no sandbox, no
# other acezero module.

Feature: A build event log that records a build as it happens
  As a user watching ACE build code
  I want every step of a build written to a local file the moment it happens
  So that I can follow it live and replay it afterwards

  @rule-R1
  Scenario: The module is standard library only and exports exactly its four names
    Given acezero/ui/build_events.py is parsed with ast
    Then every import is from the standard library and none is from acezero
    And its top-level class, function and assigned names not starting with "_" are exactly {"SCHEMA_VERSION", "KINDS", "BuildEventLog", "read_events"}
    And SCHEMA_VERSION == 1 and KINDS is the frozenset of the 21 kinds in the header, "scenario_start", "scenario_end" and "build_step" among them

  @rule-R1
  Scenario: The log opens a new file named after the feature and the start time
    Given a clock returning datetime(2026, 11, 18, 16, 44, 19, 123000, tzinfo=timezone.utc)
    When log = BuildEventLog(tmp_path, "build_events", run_id="r1", clock=clock)
    Then log.path == tmp_path / ".ace/runs/build_events.20261118T164419Z.events.jsonl" and the file exists and is empty
    And log.run_id == "r1"
    And a second BuildEventLog with the same clock opens build_events.20261118T164419Z-2.events.jsonl and a third opens ...-3.events.jsonl, leaving the first file as it was

  @rule-R2
  Scenario: The runs ignore file lists the events files once
    When a BuildEventLog is opened on a project with no .ace directory
    Then tmp_path / ".ace/runs/.gitignore" reads exactly "*.events.jsonl\n"
    And opening a second log leaves it exactly "*.events.jsonl\n"
    And on a project whose .ace/runs/.gitignore is "*.patch" (no final newline), opening a log makes it "*.patch\n*.events.jsonl\n"

  @rule-R3
  Scenario: Each event is one flushed JSON line with the envelope keys in order
    Given log = BuildEventLog(tmp_path, "f", run_id="r1", clock=clock) where clock returns 16:44:19.000, then 16:44:19.250, then 16:44:20.500 UTC on 2026-11-18
    When log.emit("build_start", data={"model": "m"})
    Then before close, the file has exactly one line, and json.loads of it, as a list of keys, is ["schema", "run_id", "seq", "time", "kind", "scenario", "cycle", "phase", "data"]
    And it equals {"schema": 1, "run_id": "r1", "seq": 0, "time": "2026-11-18T16:44:19.250+00:00", "kind": "build_start", "scenario": None, "cycle": None, "phase": None, "data": {"model": "m"}}
    When log.emit("phase_end", scenario="S one", cycle=2, phase="GREEN")
    Then the second line has seq 1, time "2026-11-18T16:44:20.500+00:00", scenario "S one", cycle 2, phase "GREEN" and data {}

  @rule-R3
  Scenario: Values JSON cannot encode are written as text and nothing is truncated
    When log.emit("test_code", data={"path": Path("tests/test_x.py"), "code": "x = 1\n" * 20000, "note": "café"})
    Then the line's data is {"path": "tests/test_x.py", "code": "x = 1\n" * 20000, "note": "café"}
    And the line in the file contains "café" as written, not an escape

  @rule-R4
  Scenario: An unknown kind is refused and nothing is written
    Then log.emit("phase_begin") raises ValueError("unknown build event kind: 'phase_begin'")
    And the file is empty, and the next emit("build_start") is written with seq 0

  @rule-R5
  Scenario: A log that cannot be created stays silent
    Given tmp_path / ".ace" is a regular file
    When log = BuildEventLog(tmp_path, "f", run_id="r1", clock=clock)
    Then no exception is raised and caplog has exactly one WARNING from "acezero.ui.build_events"
    And log.emit("build_start"), log.close() and log.close() again do not raise and add no further warning

  @rule-R5
  Scenario: A write failure disables the log after one warning
    Given an open log whose file object is replaced by one whose write raises OSError("disk full")
    When log.emit("build_start") and then log.emit("build_end")
    Then neither raises, and caplog has exactly one WARNING from "acezero.ui.build_events"
    And emit after close does nothing, and with BuildEventLog(...) as log: closes the file on leaving the block

  @rule-R6
  Scenario: Reading a finished or still-running log
    Given a log with three events emitted and closed
    Then read_events(log.path) returns three dicts with seq 0, 1 and 2, equal to the parsed lines
    And when '{"schema": 1, "seq": 3, "ki' (no newline) is appended to the file, read_events still returns the three
    And when an empty line is added between the first and second events, read_events still returns the three

  @rule-R6
  Scenario: Reading refuses corrupt lines and newer schemas
    Given a file whose line 2 is "not json" followed by a newline and line 3 is a valid event
    Then read_events(path) raises ValueError(f"{path}:2: not a JSON object")
    And a file whose line 1 is "[1, 2]" and a newline raises ValueError(f"{path}:1: not a JSON object")
    And a file whose line 1 is an event with "schema": 2 raises ValueError(f"{path}:1: schema 2 is newer than 1")

  @rule-R7
  Scenario: BuildEventLog has exactly the header's methods and signatures
    Given the ClassDef BuildEventLog in acezero/ui/build_events.py, parsed with ast
    Then its method names not starting with a single underscore are exactly {"__init__", "__enter__", "__exit__", "emit", "close"}
    And for __init__ and for emit, the list of (name, kind, annotation, default) for each parameter after self, where kind is "positional" for node.args.args and "keyword" for node.args.kwonlyargs, and annotation and default are ast.unparse of the node or None when absent, equals exactly:
      | method   | name         | kind       | annotation                          | default |
      | __init__ | project_root | positional | Path \| str                         |         |
      | __init__ | feature_stem | positional | str                                 |         |
      | __init__ | run_id       | keyword    | str \| None                         | None    |
      | __init__ | clock        | keyword    | Callable[[], datetime] \| None      | None    |
      | emit     | kind         | positional | str                                 |         |
      | emit     | scenario     | keyword    | str \| None                         | None    |
      | emit     | cycle        | keyword    | int \| None                         | None    |
      | emit     | phase        | keyword    | str \| None                         | None    |
      | emit     | data         | keyword    | dict \| None                        | None    |
    And an empty default cell means None (no default), the node.args.vararg and kwarg of both are None, and ast.unparse(returns) is "None" for both
    And BuildEventLog(tmp_path, "a.b", run_id="r1", clock=clock).path.name starts with "a.b."
    And log.emit("build_start") is None and log.close() is None

  @rule-R8
  Scenario: The log keeps its project root
    When log = BuildEventLog(str(tmp_path), "f", run_id="r1", clock=clock)
    Then log.project_root == tmp_path and isinstance(log.project_root, Path)
    And for a project_root whose ".ace" is a regular file, the disabled log's project_root is still that Path
