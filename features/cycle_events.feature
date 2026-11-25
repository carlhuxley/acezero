# Issue #128 pass 2a: ace tdd writes its phases and code to the build
# event log (acezero/ui/build_events.py, pass 1). Two passes and a hand
# step, so each build keeps its guard tests passing:
#   Pass 1, the cycle runner ([R1]-[R6]):
#   ace tdd --feature features/cycle_events.feature
#     --impl acezero/agents/tdd_cycle_runner.py
#     --test tests/test_cycle_events.py
#     --scenario "The phase wrapper keeps its docstring and hands events to helpers"
#     --scenario "Without an event log a cycle runs as today"
#     --scenario "Each phase attempt has a start and an end event"
#     --scenario "RED's test is recorded when it changes the test file"
#     --scenario "GREEN and REFACTOR record a diff of each file they changed"
#     --scenario "A RED rejected before it ran is recorded with its reason"
#     --scenario "An event log that raises does not break the cycle"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 2, the iterative runner ([R7]):
#   ace tdd --feature features/cycle_events.feature
#     --impl acezero/agents/iterative_tdd_runner.py
#     --test tests/test_cycle_events_wiring.py
#     --scenario "The iterative runner hands its event log to each cycle"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 3, more of the cycle (#128 pass 2b, [R10]-[R15]); build
#   features/build_events.feature's R8 first:
#   ace tdd --feature features/cycle_events.feature
#     --impl acezero/agents/tdd_cycle_runner.py
#     --test tests/test_cycle_events_detail.py
#     --scenario "Paths in events are relative to the project"
#     --scenario "Each phase end lists the model calls it made"
#     --scenario "GREEN's retrieved bullets are recorded"
#     --scenario "A failed attempt's code is recorded but not kept"
#     --scenario "Learned bullets are recorded with their playbook"
#     --scenario "Each audit record written is recorded"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 4 (#128 pass 2c): delete
#   test_r15_audit_records_are_logged_in_order_and_audit_failures_do_not_break_cycle
#   from tests/test_cycle_events_detail.py by hand first (it asserted
#   cycle None), then
#   ace tdd --feature features/cycle_events.feature
#     --impl acezero/agents/tdd_cycle_runner.py
#     --test tests/test_cycle_events_detail.py
#     --scenario "Each audit record written is recorded"
#     --scenario "A cycle's audit record names the files it built"
#     --model openrouter/openai/gpt-6-luna-pro
#   and, after features/pod_phase_events.feature is built:
#   ace tdd --feature features/cycle_events.feature
#     --impl acezero/agents/iterative_tdd_runner.py
#     --test tests/test_cycle_events_wiring.py
#     --scenario "The iterative runner records the guard selection"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 5 (#128 pass 2d), after features/broadcaster_listeners.feature
#   and features/pod_phase_events.feature R7-R10 are built:
#   ace tdd --feature features/cycle_events.feature
#     --impl acezero/agents/tdd_cycle_runner.py
#     --test tests/test_cycle_events_live.py
#     --scenario "A phase hands the pod a sink and logs the sandbox's lines"
#     --scenario "A phase's gates end it, and nothing is left attached"
#     --model openrouter/openai/gpt-6-luna-pro
#   By hand after pass 2 (main.py is out of the sandbox's reach):
#   _build_feature in acezero/cli/main.py opens
#   BuildEventLog(config.project_root, feature_path.stem) after
#   build_agent, sets handle.runner.event_log to it, emits build_start
#   (data: feature, test, implementation, model, playbook_id,
#   base_commit, only_scenarios, and since 2026-11-19 issues, the "#NNN"
#   numbers in the feature's header comments, and issue_url, the GitHub
#   issues URL of the origin remote or None) before build_from_feature and build_end
#   (data: success, iterations) right after it, and closes it in the
#   finally that stops the handle. Totals stay in the snapshot.
#
# Pass 1, first run (2026-11-18): 6 of 6 ($0.23), reverted. Review: GREEN
# replaced _run_phase's 25-line docstring with one line, put all the event
# code inline (_run_phase grew from about 10 lines to about 90) though the
# Structure note asked for helpers, recorded a GREEN diff only when GREEN
# passed, emitted events without a spec, and renamed a loop variable in
# run(). Rules R8 and R9 and their scenario (built first, so its test
# guards every later cycle) and the R2/R4 lines below were added.
# Second run: 6 of 7 ($0.40; scenario 2's REFACTOR broke the R8/R9 test
# and was discarded, so the guard worked). Review: the docstring lost
# "dashboard (`ace dashboard`)." and gained a sentence calling the event
# log the dashboard's, and red_rejected was emitted from run(), which also
# reset _phase_attempts. The R8/R9 scenario now checks both; it and
# scenario 2 were rerun on their own. Third run (2 of 2, $0.09): GREEN
# moved the run() lines into module-level wrappers (_reset_phase_attempts,
# _record_red_rejection) whose names the AST check did not cover. The
# run() check went back to its first form, and the R5 scenario now calls
# _run_phase on its own, so red_rejected must come from _run_phase and a
# second copy from run() breaks R5's exact event list.
#
# Today (checked 2026-11-18 at an earlier commit): TDDCycleRunner.run
# (acezero/agents/tdd_cycle_runner.py) calls every phase through
# self._run_phase(phase, call, cycle_number), RED up to max_red_attempts
# times, GREEN once per attempt (and once more when escalating), REFACTOR
# once. _run_phase broadcasts ExecutionStreamEvents and returns call()'s
# PhaseResult. _green_targets(spec) lists the files GREEN may change
# (implementation_file, then spec.extra_target_files). _test_id(spec)
# uses spec.scenario_name or spec.feature_requirement. A new
# TDDCycleRunner is made for every cycle (IterativeTDDRunner._cycle_runner).
#
# acezero/agents/tdd_cycle_runner.py:
#   [R1] TDDCycleRunner.__init__ gains a keyword parameter event_log=None,
#        last in its list, kept as self._event_log. An event log is any
#        object with emit(kind, *, scenario=None, cycle=None, phase=None,
#        data=None), such as acezero.ui.build_events.BuildEventLog; this
#        module does not import build_events. With event_log None, run()
#        and _run_phase behave exactly as today: same pod calls, same
#        CycleResult, same audit events, no extra file reads.
#   [R2] _run_phase gains a keyword parameter spec: PodSpec | None = None,
#        and every _run_phase call in run() passes spec=spec (the cycle's
#        own spec, also for retries). With an event log and a spec,
#        _run_phase emits, around call():
#        phase_start with data {"attempt": n}, and after call() returns,
#        phase_end with data {"attempt": n, "passed": result.passed is True,
#        "error": result.error, "seconds": elapsed rounded to 3 places,
#        "output": the last 4000 characters of result.output,
#        "files": {str(path): sha256 hex of the file's bytes, or None when
#        it does not exist}} for the paths [spec.test_file] followed by
#        _green_targets(spec), without repeats, read after call().
#        Every event of a phase has scenario = spec.scenario_name or
#        spec.feature_requirement, cycle = spec.cycle_number and
#        phase = the phase name. n counts the _run_phase calls this runner
#        has made for that phase in that cycle, from 1 (RED 1, RED 2,
#        GREEN 1, 2, 3, the escalation 4, REFACTOR 1). If call() raises,
#        no phase_end is emitted and the exception propagates, as today.
#        Without a spec (spec None), _run_phase emits nothing.
#   [R3] After phase_end of a RED phase whose test file's text differs from
#        its text before call() (a missing file reads as ""), it emits
#        test_code with data {"path": str(spec.test_file), "code": the
#        new text}.
#   [R4] After phase_end of a GREEN or REFACTOR phase, for each path in
#        _green_targets(spec) whose text differs from its text before
#        call(), in that order, it emits code_diff with data
#        {"path": str(path), "diff": "".join(difflib.unified_diff(
#        before.splitlines(keepends=True), after.splitlines(keepends=True),
#        fromfile=f"a/{path}", tofile=f"b/{path}"))}, a missing file
#        reading as "", whether the phase passed or failed. Only changes
#        on disk are recorded here; a failed
#        attempt's code, which the pod never writes, comes in pass 2b.
#   [R5] After phase_end of a RED phase that never reached the sandbox
#        (result.output == "" and result.error), it emits red_rejected
#        with data {"attempt": n, "reason": result.error}.
#   [R6] An exception raised by event_log.emit is caught, logged once per
#        runner with logger.warning (the module's logger), and the cycle
#        carries on as if the event had been written; later emits are
#        still tried.
#   [R8] _run_phase's docstring keeps today's text and adds one sentence on
#        the event log. It still contains, verbatim, "`TDDCycleRunner.run()`
#        is the only real", "`call` is a zero-arg callable so each call site
#        keeps its own exact" and "set_current_phase() tags this thread for
#        the duration of `call()`", and it contains "event log". Every
#        comment and docstring elsewhere in the module is unchanged.
#   [R9] The event code lives in private module-level functions or
#        methods, not in _run_phase: the string constants "phase_start",
#        "phase_end", "test_code", "code_diff" and "red_rejected" each
#        appear only outside _run_phase, and _run_phase's body has at most
#        4 of the nodes ast.If, ast.For, ast.While, ast.IfExp, ast.BoolOp
#        and ast.comprehension (today it has 2, both in the broadcast). run() differs from
#        today's only in passing spec=spec to its five _run_phase calls.
#
# Pass 3 (#128 pass 2b), acezero/agents/tdd_cycle_runner.py. _run_phase
# already has the 4 branch nodes R9 allows, so each rule below goes in a
# helper that _run_phase or the named method calls; run() is unchanged.
#   [R10] File paths in event data (test_code and code_diff "path", the
#        keys of phase_end "files", and code_diff's fromfile/tofile) are
#        written relative to the event log's project_root, as
#        path.resolve().relative_to(root.resolve()).as_posix(), when the
#        log has an attribute project_root that is a Path and the file is
#        under it (so a diff header reads "a/src/adder.py"). Otherwise
#        they are str(path), as before.
#   [R11] phase_end data gains "calls": one dict per entry that
#        self._pod.token_usage() gained during call(), in order:
#        {"model": entry.actual_model or entry.requested_model,
#        "input_tokens": entry.input_tokens, "output_tokens":
#        entry.output_tokens, "cost_usd": entry.cost_usd}; [] when none.
#   [R12] Right after a GREEN phase_end whose result.retrieved_bullet_ids
#        is not None, it emits bullets_retrieved with data
#        {"attempt": n, "ids": list(result.retrieved_bullet_ids)}.
#   [R13] code_diff data gains "kept": True for the on-disk changes of
#        R4. After a GREEN or REFACTOR phase_end, when the pod has an
#        attribute last_phase_files that is a dict {path: code}, then for
#        each entry whose code differs from that file's text on disk after
#        call(), it also emits code_diff with data {"path", "diff": the
#        R4-style diff from the file's text before call() to that code,
#        "kept": False}: an attempt the pod produced but did not write.
#        A pod without the attribute (or with None) records only R4's.
#   [R14] _log(spec, result), which every exit of run() calls, first emits
#        bullet_learned with phase "LEARN" for each bullet in
#        result.learned_bullets, in order, with data {"section":
#        bullet.section, "content": bullet.content, "playbook_id":
#        self._playbook_id}, before its existing early return when there
#        is no experiment logger.
#   [R15] _emit(event_type, payload, ...), after audit_client.emit_simple
#        returns without raising, emits record_written with data
#        {"store": "audit", "event_type": the event type's .value, or
#        str(event_type) when it has none}, phase None, and the scenario
#        (spec.scenario_name or spec.feature_requirement) and cycle
#        (spec.cycle_number) of the spec the current run(spec) call is
#        running; both None on a runner whose run() has not started (a
#        runner is made per cycle, so nothing is restored after run). No
#        audit client, or an emit_simple that raises: no record_written.
#        (Pass 2b gave every record_written scenario and cycle None, so
#        ace watch showed a cycle's records under a separate "build"
#        heading; amended in pass 2c. Its first wording, "None when
#        _emit is called outside run()", led GREEN to move run()'s whole
#        body into a _run_cycle() wrapped in a save-and-restore, which
#        emptied R9's checks on run(); reworded, and the wrapper undone
#        by hand, 2026-11-19.)
#   [R17] Pass 2c, for #128 pass 5's success-by-area view: the
#        CYCLE_COMPLETED audit payload (_emit_cycle_completed) gains
#        "implementation": _event_path(spec.implementation_file,
#        self._event_log), "edit_files": [_event_path(p, self._event_log)
#        for p in spec.extra_target_files] and "test_file":
#        _event_path(spec.test_file, self._event_log): project-relative
#        POSIX paths when the event log has a project_root the file is
#        under, else str(path). Every other key and value of the payload
#        is unchanged, with or without an event log.
#   [R18] Pass 2d (#128): inside the phase. When _run_phase has an event
#        log and a spec:
#        (a) If the pod has a callable set_event_sink
#        (features/pod_phase_events.feature R7), right after phase_start
#        it calls pod.set_event_sink(sink), where sink(kind, data) emits
#        kind with data through the R6 catching helper, with this phase's
#        scenario, cycle and phase; after call() returns or raises it
#        calls pod.set_event_sink(None) (in a finally).
#        (b) For the same span it adds a listener with
#        acezero.ui.broadcaster.add_listener and removes it with
#        remove_listener in that finally. The listener turns each
#        acezero.ui.events.ExecutionStreamEvent whose status is "chunk"
#        and whose phase is this phase's name into an emit of "pulse"
#        with data {"stage": "line", "line": stdout_chunk cut to 500
#        characters}; anything else it ignores. The lines arrive on the
#        sandbox's output-reader threads (podman_runner._run_streaming),
#        not the phase's thread, so every emit made by the sink and the
#        listener holds one threading.Lock of the runner. Per sandbox run
#        (counted from each "pulse" event whose data "stage" is "start"
#        that the sink emits) at most 400 lines are emitted, and lines
#        after the run's pytest summary line (one matching
#        r"^=+ .+ in [0-9.]+s.* =+$") are dropped: bandit's JSON report
#        follows it.
#        (c) phase_end data gains "gates": list(pod.last_gates) when the
#        pod's last_gates is a list; otherwise phase_end has no "gates".
#        Without an event log or a spec: no sink, no listener, as before.
#
# acezero/agents/iterative_tdd_runner.py:
#   [R16] Pass 2c. Right after pre_build_check returns (before
#        progress.pre_build is called), when self.event_log is not None
#        and getattr(self._pod, "last_guard_selection", None) is a dict
#        (features/pod_phase_events.feature R4), run calls
#        self.event_log.emit("guard_selection", data=dict(that dict)) with
#        no scenario, cycle or phase, once. An exception from emit is
#        caught and logged as a warning; the build goes on. No event log,
#        no attribute, or a value that is not a dict: no event. Nothing
#        else in run changes. (First build, 2026-11-19: its planner double
#        had no record_test_written, and GREEN made run skip that call
#        when the test file's text had not changed, instead of the test
#        giving the double the method; reverted by hand, and the scenario
#        now pins the double's shape. Second build: the raising log double
#        recorded the event before raising and the test then asserted it
#        absent, so GREEN deleted entries from the double's events list;
#        reverted by hand, and the double now raises before recording.
#        run uses the event log only through emit.)
#   [R7] Pass 2. IterativeTDDRunner gets a public attribute event_log,
#        None after __init__ (set by the caller, as progress is), and
#        _cycle_runner passes event_log=self.event_log to TDDCycleRunner in
#        both of its branches (with and without a cycle router).
#        __init__'s parameters are unchanged.
#
# Structure (#136), pinned by R9: one private helper per rule, for example
# _emit_event(...) for R6, _phase_paths(spec), _read_texts(paths),
# _emit_phase_end(...) for R2, and _emit_changes(...) for R3-R5.
#
# Not in scope: build_start/build_end (by hand, above), prompt context
# (pass 2d), pulses beyond phase_end, and the broadcaster and dashboard,
# which stay as they are.
#
# Testing strategy: tests/test_cycle_events.py defines its own doubles
# (the sandbox cannot import the tests package), shaped like
# tests/test_tdd_cycle_runner.py's ControlledPod: a pod with
# run_red(spec), run_green(spec, escalate=False), run_refactor(spec)
# returning acezero.agents.language_pod.PhaseResult, and token_usage()
# returning []. Pods that change files write them under tmp_path inside
# run_red/run_green/run_refactor. The event log double records each emit
# call as a dict {"kind", "scenario", "cycle", "phase", "data"} in a list.
# PodSpec(feature_requirement="add two numbers",
# test_file=tmp_path / "test_add.py", implementation_file=tmp_path /
# "add.py", cycle_number=2, scenario_name="Adds") unless a scenario says
# otherwise. "seconds" is checked only to be a float >= 0. No LLM, no
# sandbox, no reflector or curator (both None).

Feature: ace tdd records each phase and the code it wrote in the build event log
  As a user watching a build
  I want every RED, GREEN and REFACTOR attempt and the code it changed in the event log
  So that I can follow the build live and replay it afterwards

  @rule-R8 @rule-R9
  Scenario: The phase wrapper keeps its docstring and hands events to helpers
    Given acezero/agents/tdd_cycle_runner.py parsed with ast, and the FunctionDef _run_phase in ClassDef TDDCycleRunner
    Then ast.get_docstring of _run_phase contains "`TDDCycleRunner.run()` is the only real", "`call` is a zero-arg callable so each call site keeps its own exact" and "set_current_phase() tags this thread for the duration of `call()`"
    And none of the strings "phase_start", "phase_end", "test_code", "code_diff" and "red_rejected" is an ast.Constant inside _run_phase
    And _run_phase contains at most 4 nodes of the types ast.If, ast.For, ast.While, ast.IfExp, ast.BoolOp and ast.comprehension
    And the FunctionDef run in ClassDef TDDCycleRunner has no assignment to a name "green_attempt_limit"
    And ast.get_docstring of _run_phase contains "dashboard (`ace dashboard`). `TDDCycleRunner.run()` is the only real" and does not contain "dashboard event log"

  @rule-R1
  Scenario: Without an event log a cycle runs as today
    Given a pod whose RED returns PhaseResult(passed=False, output="1 failed"), whose first GREEN returns PhaseResult(passed=False, output="AssertionError: expected 3 got 0") without writing, whose second GREEN writes "def add(a, b):\n    return a + b\n" to add.py and returns PhaseResult(passed=True, output="1 passed"), and whose REFACTOR returns PhaseResult(passed=True, output="1 passed") without writing
    When TDDCycleRunner(pod).run(spec) and TDDCycleRunner(other_pod, event_log=None).run(spec) run on fresh copies of the same files
    Then both CycleResults have success True and green_attempts 2, and both pods saw the same phase calls in the same order
    And inspect.signature(TDDCycleRunner.__init__)'s last parameter is event_log with default None, and TDDCycleRunner._run_phase has a parameter named spec whose default is None

  @rule-R2
  Scenario: Each phase attempt has a start and an end event
    Given that pod, and log, an event log double
    When TDDCycleRunner(pod, event_log=log).run(spec)
    Then the kinds and phases emitted are, in order: phase_start RED, phase_end RED, phase_start GREEN, phase_end GREEN, phase_start GREEN, phase_end GREEN, code_diff GREEN, phase_start REFACTOR, phase_end REFACTOR
    And every event has scenario "Adds" and cycle 2
    And the GREEN phase_start events have data {"attempt": 1} and {"attempt": 2}, and the first GREEN phase_end has passed False, error None and output "AssertionError: expected 3 got 0"
    And the second GREEN phase_end's files are {str(tmp_path / "test_add.py"): None, str(tmp_path / "add.py"): hashlib.sha256 of add.py's bytes, as hexdigest()}

  @rule-R3
  Scenario: RED's test is recorded when it changes the test file
    Given a pod whose RED writes "def test_add():\n    assert add(1, 2) == 3\n" to test_add.py and fails, and whose GREEN fails three times without writing
    When TDDCycleRunner(pod, event_log=log).run(spec)
    Then right after the RED phase_end comes test_code with data {"path": str(tmp_path / "test_add.py"), "code": "def test_add():\n    assert add(1, 2) == 3\n"}
    And there are three GREEN phase_end events with attempts 1, 2 and 3, and no code_diff
    And a RED that leaves test_add.py unchanged emits no test_code

  @rule-R4
  Scenario: GREEN and REFACTOR record a diff of each file they changed
    Given add.py holds "def add(a, b):\n    return 0\n" and helper.py holds "X = 1\n", spec.extra_target_files is [tmp_path / "helper.py"], GREEN rewrites add.py to return a + b and helper.py to "X = 2\n", and REFACTOR rewrites add.py to "def add(a, b):\n    return b + a\n"
    When TDDCycleRunner(pod, event_log=log).run(spec)
    Then after the GREEN phase_end come two code_diff events, add.py's then helper.py's, each with the difflib.unified_diff text of the header (fromfile "a/<path>", tofile "b/<path>")
    And add.py's GREEN diff contains "-    return 0\n" and "+    return a + b\n"
    And after the REFACTOR phase_end comes one code_diff for add.py containing "+    return b + a\n"
    And a GREEN that writes add.py with its existing text emits no code_diff
    And a GREEN that rewrites add.py to "def add(a, b):\n    return 1\n" and returns PhaseResult(passed=False, output="1 failed") is followed by a code_diff for add.py after its phase_end
    And TDDCycleRunner(pod, event_log=log)._run_phase("GREEN", call, 2) with no spec emits nothing

  @rule-R5
  Scenario: A RED rejected before it ran is recorded with its reason
    Given a pod whose run_red returns PhaseResult(passed=False, output="", error="RED_INVALID: the test fails at import") on both attempts
    When TDDCycleRunner(pod, event_log=log, max_red_attempts=2).run(spec)
    Then the events are phase_start RED, phase_end RED, red_rejected, phase_start RED, phase_end RED, red_rejected
    And the red_rejected events have data {"attempt": 1, "reason": "RED_INVALID: the test fails at import"} and {"attempt": 2, "reason": "RED_INVALID: the test fails at import"}
    And a RED with output "1 failed" and error None emits no red_rejected
    And on a fresh runner, runner._run_phase("RED", lambda: PhaseResult(passed=False, output="", error="RED_INVALID: x"), 2, spec=spec) on its own, without run(), emits exactly phase_start, phase_end and red_rejected, in that order, the red_rejected with data {"attempt": 1, "reason": "RED_INVALID: x"}

  @rule-R6
  Scenario: An event log that raises does not break the cycle
    Given an event log whose emit raises RuntimeError("disk gone") every time
    When TDDCycleRunner(pod, event_log=that_log).run(spec) with the R2 pod
    Then the CycleResult has success True and green_attempts 2, as without a log
    And caplog has exactly one WARNING record from "acezero.agents.tdd_cycle_runner" mentioning "disk gone"

  @rule-R7
  Scenario: The iterative runner hands its event log to each cycle
    Given IterativeTDDRunner(pod, planner) for a pod double and a planner double
    Then runner.event_log is None and inspect.signature(IterativeTDDRunner.__init__) has no parameter named event_log
    When runner.event_log = log and runner._cycle_runner(spec) is called
    Then the TDDCycleRunner it returns has _event_log is log
    And with cycle_router= a double whose clients attribute is {"m1": object()} and whose route(cycle_number, *, impl_exists, edit_files) returns SimpleNamespace(task_type="python", plan=["m1"]), the TDDCycleRunner it returns also has _event_log is log

  @rule-R18
  Scenario: A phase hands the pod a sink and logs the sandbox's lines
    Given a pod double like R2's that also has set_event_sink(sink), storing it, and whose run_green, while its sink is set: calls sink("pulse", {"stage": "start", "purpose": "GREEN"}); calls acezero.ui.broadcaster.broadcast_event(ExecutionStreamEvent(phase="GREEN", status="chunk", stdout_chunk=line), project_root=tmp_path) from a threading.Thread it starts and joins, for each line of "test_add.py::test_add PASSED", "=== 1 passed in 0.10s ===", "{" and "x" * 600 in that order; broadcasts one chunk with phase="RED" the same way; then calls sink("pulse", {"stage": "end", "purpose": "GREEN"})
    When TDDCycleRunner(pod, event_log=log).run(spec)
    Then the GREEN phase's events between its phase_start and phase_end are exactly, in order: pulse {"stage": "start", "purpose": "GREEN"}, pulse {"stage": "line", "line": "test_add.py::test_add PASSED"}, pulse {"stage": "line", "line": "=== 1 passed in 0.10s ==="}, pulse {"stage": "end", "purpose": "GREEN"}, each with scenario "Adds", cycle 2 and phase "GREEN"
    And with run_green instead broadcasting 450 "GREEN" chunks "line 0" to "line 449" after one sink start, exactly 400 line events are logged, "line 0" to "line 399"
    And a chunk of "x" * 600 broadcast before the summary line gives a line of 500 characters

  @rule-R18
  Scenario: A phase's gates end it, and nothing is left attached
    Given the R18 pod double whose last_gates is [{"gate": "model reply", "passed": True, "detail": ""}, {"gate": "tests", "passed": True, "detail": "1 passed", "exit_code": 0}] after run_green
    When TDDCycleRunner(pod, event_log=log).run(spec)
    Then the GREEN phase_end's data["gates"] equals that list, and the RED phase_end of a pod whose last_gates is not a list has no "gates" key
    And after run returns, the pod's stored sink is None, and a "GREEN" chunk broadcast then adds no event to the log
    And with run_green raising RuntimeError, run raises it as before and the pod's sink is None afterwards and the listener is removed
    And with event_log None, set_event_sink is never called

  @rule-R17
  Scenario: A cycle's audit record names the files it built
    Given the R15 audit client double and an event log double with attribute project_root = tmp_path
    And spec with test_file tmp_path / "tests/test_add.py", implementation_file tmp_path / "src/add.py" and extra_target_files [tmp_path / "src/util.py"]
    When TDDCycleRunner(the R2 pod, event_log=log, audit_client=audit).run(spec)
    Then the cycle_completed call's payload has "implementation" == "src/add.py", "edit_files" == ["src/util.py"] and "test_file" == "tests/test_add.py"
    When the same cycle runs with no event log (event_log=None)
    Then the payload has "implementation" == str(tmp_path / "src/add.py"), "edit_files" == [str(tmp_path / "src/util.py")] and "test_file" == str(tmp_path / "tests/test_add.py")
    And apart from those three keys and "elapsed_seconds", both payloads have the same keys and values as each other, and the payload without the three keys has the keys it has today: "cycle", "success", "already_satisfied", "bullets_learned", "elapsed_seconds", "task_type", "green_attempts", "retrieved_bullet_ids", "attributed", "test_id", "attempt_errors" and the cycle_cost keys

  @rule-R16
  Scenario: The iterative runner records the guard selection
    Given a pod double with pre_build_check(spec) returning PhaseResult(passed=True, output="guarding with 1 test file(s), 1 skipped: fail at baseline") and setting its last_guard_selection to {"target": "add.py", "candidates": ["test_a.py", "test_b.py"], "guards": ["test_a.py"], "skipped": [{"path": "test_b.py", "error": "AssertionError", "output": "1 failed"}]} when called, and run_red, run_green and run_refactor as in R2
    And a progress double whose pre_build(result) appends ("pre_build", result.passed) to a shared list that the event log double also appends ("emit", kind) to
    When IterativeTDDRunner(pod, planner).run is called for one Gherkin scenario with pinned test and implementation files, runner.event_log = log and runner.progress = progress set first, driven as tests/test_pre_build_check.py's test_gherkin_pre_build_pass_reports_before_planning_scenarios_a_and_b drives it (ScenarioSpec objects and its planner double, copied into the test file), the planner double also having record_test_written(*, test_file, test_name, test_code, cycle_number), as acezero.agents.incremental_planner.IncrementalPlanner has, which appends its keyword arguments to a list
    Then exactly one guard_selection event is emitted, with that dict as data and scenario, cycle and phase None, and ("emit", "guard_selection") comes before ("pre_build", True) in the shared list
    And with runner.event_log None, or a pod without last_guard_selection, the build runs as before and no guard_selection is emitted
    And with an event log double whose emit raises RuntimeError("guard log unavailable") for kind "guard_selection" before recording anything, and records every other kind, the build still runs its scenario and the log holds no guard_selection
    And in each of these runs the planner double's record_test_written is called exactly once, with the test file's text after the cycle (unchanged: it is called for every cycle whose RED failed and whose GREEN passed)

  @rule-R10
  Scenario: Paths in events are relative to the project
    Given the R4 pod and files under tmp_path / "src", with spec test_file tmp_path / "tests/test_add.py" and implementation_file tmp_path / "src/add.py", and an event log double with project_root = tmp_path
    When TDDCycleRunner(pod, event_log=log).run(spec)
    Then the GREEN code_diff for add.py has path "src/add.py" and its diff starts with "--- a/src/add.py\n+++ b/src/add.py\n"
    And every phase_end's files keys are "tests/test_add.py" and "src/add.py"
    And with an event log double without a project_root attribute, the same paths are str(tmp_path / "src/add.py"), as before

  @rule-R11
  Scenario: Each phase end lists the model calls it made
    Given a pod whose token_usage() list gains, during the first GREEN, TokenUsage(cycle_number=2, input_tokens=100, output_tokens=20, actual_model="m-actual", requested_model="m-req", cost_usd=0.01), and during the second GREEN TokenUsage(cycle_number=2, input_tokens=200, output_tokens=30, actual_model=None, requested_model="m-esc", cost_usd=None), using TokenUsage from acezero.agents.language_pod
    When TDDCycleRunner(pod, event_log=log).run(spec)
    Then the first GREEN phase_end has calls [{"model": "m-actual", "input_tokens": 100, "output_tokens": 20, "cost_usd": 0.01}]
    And the second has calls [{"model": "m-esc", "input_tokens": 200, "output_tokens": 30, "cost_usd": None}]
    And the RED and REFACTOR phase_end events have calls []

  @rule-R12
  Scenario: GREEN's retrieved bullets are recorded
    Given a pod whose GREEN results carry retrieved_bullet_ids ["ctx-1", "ctx-2"] and pass on the first attempt
    When TDDCycleRunner(pod, event_log=log).run(spec)
    Then the event right after the GREEN phase_end is bullets_retrieved with phase "GREEN" and data {"attempt": 1, "ids": ["ctx-1", "ctx-2"]}
    And a GREEN result with retrieved_bullet_ids None is followed by no bullets_retrieved

  @rule-R13
  Scenario: A failed attempt's code is recorded but not kept
    Given add.py holds "def add(a, b):\n    return 0\n", and a pod whose first GREEN sets pod.last_phase_files = {tmp_path / "add.py": "def add(a, b):\n    return a - b\n"}, writes nothing and fails, and whose second GREEN writes "def add(a, b):\n    return a + b\n" to add.py, sets last_phase_files to that same dict of the written code, and passes
    When TDDCycleRunner(pod, event_log=log).run(spec)
    Then after the first GREEN phase_end comes one code_diff with kept False whose diff contains "+    return a - b\n"
    And after the second GREEN phase_end comes one code_diff with kept True whose diff contains "+    return a + b\n", and no kept False one (the attempt's code is what is on disk)
    And with a pod that has no last_phase_files attribute, code_diff events are as in R4 with kept True

  @rule-R14
  Scenario: Learned bullets are recorded with their playbook
    Given runner = TDDCycleRunner(pod, event_log=log, playbook_id="pb") with no experiment logger
    When runner._log(spec, result) is called with a CycleResult whose learned_bullets are [DeltaBullet(section="s1", content="c1"), DeltaBullet(section="s2", content="c2")] (acezero.storage.schemas.DeltaBullet)
    Then the events are two bullet_learned with phase "LEARN", scenario "Adds", cycle 2, and data {"section": "s1", "content": "c1", "playbook_id": "pb"} then {"section": "s2", "content": "c2", "playbook_id": "pb"}
    And a CycleResult with no learned bullets emits nothing from _log

  @rule-R15
  Scenario: Each audit record written is recorded
    Given an audit client double whose emit_simple(event_type=..., actor_id=..., payload=..., playbook_id=...) records its calls
    When TDDCycleRunner(the R2 pod, event_log=log, audit_client=audit).run(spec)
    Then the record_written events, one per emit_simple call, have data {"store": "audit", "event_type": "test_generated"}, {"store": "audit", "event_type": "implementation_generated"} and {"store": "audit", "event_type": "cycle_completed"}, in that order, each with scenario "Adds", cycle 2 and phase None
    And a fresh TDDCycleRunner(the R2 pod, event_log=log2, audit_client=audit) whose _emit is called directly, before any run(), emits a record_written with scenario None and cycle None
    And the test_generated one comes after the RED phase_end and before the first GREEN phase_start, and the cycle_completed one is the last event
    And with an audit client whose emit_simple raises RuntimeError, no record_written is emitted and the cycle still succeeds
