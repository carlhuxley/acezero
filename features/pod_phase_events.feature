# PythonLanguagePod exposes what ace watch needs from
# a phase, so the cycle runner can log it (features/cycle_events.feature).
#   ace tdd --feature features/pod_phase_events.feature
#     --impl acezero/agents/python_language_pod.py
#     --test tests/test_pod_phase_events.py
#     --model openrouter/openai/gpt-6-luna-pro
# Built 2026-11-19: 7 of 7 after one rerun.
#
# Pass 2d: R4 gains found_by, R6's limits are re-measured, and R7-R10
# add the event sink, sandbox runs with their purpose, and the attempt's
# gates. Build after features/sandbox_describe.feature and
# features/worker_agent.feature R5. Delete the two R4 tests
# (test_guard_selection_records_individual_baseline_failures_and_reuses_cache,
# test_guard_selection_is_empty_when_only_the_spec_test_exists) and the R6
# test (test_phase_helpers_meet_documentation_branch_and_span_limits) from tests/test_pod_phase_events.py
# by hand first (they pin R4's old keys and R6's old limits), then:
#   ace tdd --feature features/pod_phase_events.feature
#     --impl acezero/agents/python_language_pod.py
#     --test tests/test_pod_phase_events.py
#     (these nine scenarios, by name:)
#     --scenario "The guard selection records the skipped files and why"
#     --scenario "A guard selection with nothing to guard"
#     --scenario "The pod's phase functions stay small and keep their docstrings"
#     --scenario "The pod hands its event sink to the worker"
#     --scenario "Each sandbox run says why it ran and where"
#     --scenario "A sandbox run that raises still ends"
#     --scenario "A GREEN attempt lists its gates in order"
#     --scenario "A RED attempt lists its gates"
#     --scenario "A REFACTOR attempt lists its gates"
#     --model openrouter/openai/gpt-6-luna-pro
# 2026-11-21: the GREEN and RED gate scenarios failed R6 (a gate per exit
# grew _run_green_impl past 155 lines) and on patches matching the repeated
# exit blocks, so R11 comes first:
#     --scenario "Failed attempts leave through one exit"
# then "A GREEN attempt lists its gates in order" and "A RED attempt lists
# its gates".
#
# Today (checked 2026-11-19 at an earlier commit), acezero/agents/python_language_pod.py:
# _run_green_impl (single file) and _run_multi_file_green build `files`
# and call self._orchestrator.pulse(files); only a passing pulse is written
# to disk with commit_to_disk. run_refactor does the same with
# refactored_code. TDDCycleRunner already reads
# getattr(pod, "last_phase_files", None) after each GREEN or REFACTOR and
# logs each entry that differs from the file on disk as a code_diff with
# "kept": False (cycle_events.feature R13), keyed by the target's path as
# given in the PodSpec; no pod sets it yet, so failed attempts' code never
# reaches the log. _guard_tests(spec) resolves the guard tests once per
# target set: _guard_candidates finds them, _baseline_passing pulses them
# all together and, when that fails, each on its own; only the counts
# survive (self._guard_summary), so which files were skipped and why is
# lost.
#
#   [R1] PythonLanguagePod has a public attribute last_phase_files, None
#        after __init__. run_green and run_refactor set it to None as the
#        first thing they do, so an attempt that stops before its pulse
#        (a generation error, a patch that does not apply, a rejected
#        trace or import, a skipped or empty refactor) leaves it None.
#   [R2] Just before GREEN's orchestrator.pulse(files), last_phase_files
#        is set to the code sent for each target, keyed by str(path) of
#        the target as given in the spec: single file,
#        {str(spec.implementation_file): impl_code}; multi-file,
#        {str(target): patch_result.patched[self._key(target)]} for each
#        target in [spec.implementation_file, *spec.extra_target_files],
#        in that order. It is set whether the pulse passes, fails or
#        raises.
#   [R3] Just before REFACTOR's pulse, last_phase_files is set to
#        {str(spec.implementation_file): refactored_code}, whether the
#        pulse passes, fails or raises.
#   [R4] PythonLanguagePod has a public attribute last_guard_selection,
#        None after __init__. Each time _guard_tests resolves a target set
#        (not when it returns a cached one, which leaves the attribute as
#        it is), it sets it to a dict with exactly these keys:
#        "target": self._key(spec.implementation_file);
#        "candidates": sorted keys of the candidate test files;
#        "guards": sorted keys of those kept as guards;
#        "found_by" (pass 2d): {key: [{"module": m, "role": "target" or
#        "caller"}, ...]} for each candidate, listing in sorted module order
#        every module of the candidate search (the targets' module names,
#        role "target", and their callers', role "caller") that the file
#        imports, as _imports_any(source, {m}) decides;
#        "skipped": one dict per candidate not kept, in sorted key order,
#        {"path": key, "error": ..., "output": ...} from that candidate's
#        own baseline pulse: the PhaseResult's error (None when it has
#        none) and the last 2000 characters of its output; when that pulse
#        raised, error is f"{type(exc).__name__}: {exc}" and output "".
#        No candidates (or no implementation file yet) gives
#        {"target": ..., "candidates": [], "guards": [], "found_by": {},
#        "skipped": []}.
#   [R5] Unchanged: the pulses sent (their number, order and files), what
#        is written to disk, the PhaseResults returned, the guards chosen
#        and pre_build_check's report text are as today.
#   [R6] Size and docs: the new code goes in private helpers;
#        _guard_tests and _baseline_passing keep the first sentence of
#        their docstrings ("Other test files that import the target module
#        or an --edit file" and "The candidates that pass against the
#        current on-disk code"); counting ast.If, ast.For, ast.While,
#        ast.IfExp, ast.BoolOp, ast.ExceptHandler and ast.comprehension
#        with ast.walk over each function minus the nodes of functions and
#        lambdas nested in it, no function grows by more than 2 branch
#        nodes or 16 lines over these (measured 2026-11-19 at an earlier commit):
#        run_red 13 / 58, _run_green_impl 20 / 139, _run_multi_file_green
#        22 / 128, run_refactor 16 / 67, pre_build_check 7 / 43, recheck
#        4 / 31, _guard_tests 5 / 40, _guard_candidates 5 / 16,
#        _baseline_passing 2 / 12, _baseline_guard_results 5 / 36, so at
#        most 15 / 74, 22 / 155, 24 / 144, 18 / 83, 9 / 59, 6 / 47,
#        7 / 56, 7 / 32, 4 / 28 and 7 / 52 (branches / lines).
#   [R7] Pass 2d. The pod has a public attribute event_sink, None after
#        __init__, and a method set_event_sink(sink) -> None, sink a
#        callable (kind: str, data: dict) -> None or None, which sets
#        self.event_sink = sink and self._worker.event_sink = sink (the
#        worker reports prompt_context through it, worker_agent.feature
#        R5). The cycle runner sets it around each phase
#        (cycle_events.feature R18). A sink that raises is caught and
#        logged once per pod with logger.warning; the run goes on.
#   [R8] Every sandbox run (each self._orchestrator.pulse call, and
#        self._orchestrator.trace_functions) goes through one private
#        method that, when event_sink is not None, calls
#        event_sink("pulse", start) right before it and
#        event_sink("pulse", end) right after it, where
#        start = {"stage": "start", "purpose": P, "files": len(files),
#        "tests": sorted keys of files whose last path part starts with
#        "test_", "sandbox": self._orchestrator.describe() when that is
#        callable and returns a dict, else None} and
#        end = {"stage": "end", "purpose": P, "passed": result.passed is
#        True, "seconds": elapsed rounded to 3 places, "error":
#        result.error, "output": the last 2000 characters of
#        result.output, "gates": list(self._orchestrator.last_gates) when
#        that attribute is a list, else []}. When the run raises, end has
#        "passed": False, "error": f"{type(exc).__name__}: {exc}",
#        "output": "" and the gates as above, and the exception propagates
#        unchanged. For trace_functions, end has "passed": True, "error":
#        None, "output": the last 2000 characters of the trace text and
#        "gates": []. P, by call site: pre_build_check's own run
#        "pre-build check"; recheck "recheck"; run_red "RED test";
#        single- and multi-file GREEN "GREEN"; run_refactor "REFACTOR";
#        the combined guard baseline "guard baseline"; each candidate's
#        own baseline run f"guard baseline: {key}"; trace_functions "call
#        trace". The calls made to the orchestrator, their arguments and
#        results are as without a sink.
#   [R9] Gates. The pod has a public attribute last_gates, [] after
#        __init__; run_red, run_green and run_refactor set it to a new []
#        first. During the attempt each check appends {"gate": name,
#        "passed": bool, "detail": str} in the order the checks run
#        ("detail" is "" when it passes, else the reason as returned in the
#        PhaseResult error, or the exception text), and right after each of
#        the attempt's sandbox runs the run's sandbox gates are appended
#        (list(self._orchestrator.last_gates) when that is a list; when it
#        is not, no sandbox gates are appended and none is made up from the
#        PhaseResult). A check that is not reached appends nothing.
#        RED, in order: "model reply" (generate_test returned and the
#        reply parsed: _unparseable_reply is None), "import filter",
#        "red guard" (check_red found no errors), the sandbox gates, then
#        "fails for the right reason" (_reject_broken_red returned None;
#        only when that check runs).
#        GREEN (single and multi-file), in order: "model reply" (the
#        generate call returned), "trace" (only when the worker's
#        cognitive_trace is True), "patch applied" (patch mode only),
#        "protected signatures" (whole-file mode with a protected shape
#        only), "import filter", then the sandbox gates.
#        REFACTOR, in order: "model reply", then "patch applied" (patch
#        mode) or "valid Python" (whole-file mode), "import filter",
#        "refactor scope" (only when the cycle's start code is known), then
#        the sandbox gates. A refactor with no changes proposed records
#        only "model reply".
#        Escalation (GREEN_PATCH_ESCALATED) records no gates.
#   [R10] Unchanged: every PhaseResult, every pulse sent and every file
#        written is as before pass 2d, with or without a sink.
#   [R11] Pass 2d, built before R9's GREEN and RED scenarios. Today each
#        failing exit of run_red, _run_green_impl and _run_multi_file_green
#        repeats self._record_usage(spec.cycle_number) and a
#        PhaseResult(passed=False, output="", error=...) (some with
#        retrieved_bullet_ids=...). Those exits instead go through one
#        private method that records usage for spec.cycle_number once,
#        appends {"gate": G, "passed": False, "detail": error} to
#        self.last_gates and returns the same PhaseResult as today (same
#        error text, output "", the same retrieved_bullet_ids). G, by exit:
#        run_red: the unparseable reply and any non-ForbiddenImportError
#        exception from the generate/merge step "model reply",
#        ForbiddenImportError "import filter", check_red's errors "red
#        guard", SecurityBreachError from the sandbox run "sandbox".
#        _run_green_impl and _run_multi_file_green: generate_patch,
#        generate_implementation or generate_multi_file_patch raising "model
#        reply", a patch that does not apply "patch applied" (the failure
#        counters and last-error records are updated first, as today),
#        PROTECTED_SIGNATURE_CHANGED "protected signatures", any exception
#        from the import filter check "import filter", SecurityBreachError
#        from the sandbox run "sandbox". These exits stay as they are: the
#        trace rejection, GREEN_PATCH_ESCALATED, _reject_broken_red's
#        rejection, the multi-file checks before generation, and every exit
#        of run_refactor. The functions' comments stay: run_red still
#        contains "features/red_append.feature" and
#        "features/red_guard.feature", and _run_green_impl "losing previously-passing
#        behaviour" and
#        "features/green_no_whole_file.feature". With this, no function in
#        R6's list exceeds R6's limits, _run_green_impl is at most 135 lines
#        and _run_multi_file_green at most 128 (counted as R6 counts), which
#        leaves R9 room under R6; the new method has at most 3 branch nodes
#        and 20 lines.
#
# Not in scope: TypeScript and Go pods; logging anything (the cycle and
# iterative runners do that, cycle_events.feature R16-R18).
#
# Testing strategy: tests/test_pod_phase_events.py builds
# PythonLanguagePod(worker, tmp_path, orchestrator) as
# tests/test_pre_build_check.py does: worker a MagicMock whose
# generate_implementation, generate_patch, generate_multi_file_patch and
# generate_refactor / generate_refactor_patch return chosen strings, and an
# orchestrator double whose pulse records each files dict it gets and
# returns chosen PhaseResults in order (or raises). Files are written under
# tmp_path (src/ and tests/); the implementation is plain Python such as
# "def add(a, b):\n    return a + b\n". No LLM, no sandbox.

Feature: The Python pod exposes each attempt's code and its guard selection
  As a user watching a build
  I want failed attempts' code and the skipped guard tests available to the log
  So that a build's discarded work and lost protection are visible

  @rule-R1 @rule-R2
  Scenario: A failed GREEN attempt's code is exposed but not written
    Given a pod whose implementation file src/add.py holds "def add(a, b):\n    return 0\n" and whose worker's generate_implementation returns "def add(a, b):\n    return a - b\n"
    And an orchestrator whose pulse returns PhaseResult(passed=False, output="1 failed")
    Then pod.last_phase_files is None before any call
    When pod.run_green(spec) is called with patch mode off
    Then pod.last_phase_files == {str(spec.implementation_file): "def add(a, b):\n    return a - b\n"}
    And src/add.py still holds "def add(a, b):\n    return 0\n"
    When the worker's generate_implementation raises RuntimeError("no reply") and pod.run_green(spec) is called again
    Then pod.last_phase_files is None

  @rule-R2
  Scenario: A multi-file GREEN attempt exposes each target's code
    Given a pod with use_patch_mode=True, src/add.py holding "def add(a, b):\n    return 0\n" and src/sub.py holding "def sub(a, b):\n    return 0\n", and a spec with extra_target_files=[src/sub.py]
    And the worker's generate_multi_file_patch returns a reply whose "### FILE: add.py" block replaces "return 0" with "return a + b" and whose "### FILE: sub.py" block replaces "return 0" with "return a - b"
    And an orchestrator whose pulse returns PhaseResult(passed=False, output="1 failed")
    When pod.run_green(spec) is called
    Then pod.last_phase_files == {str(src/add.py): "def add(a, b):\n    return a + b\n", str(src/sub.py): "def sub(a, b):\n    return a - b\n"}, with add.py's key first
    And both files on disk are unchanged

  @rule-R1 @rule-R3
  Scenario: A REFACTOR attempt's code is exposed whether or not it is kept
    Given a pod whose src/add.py holds "def add(a, b):\n    return a + b\n" and whose worker's generate_refactor returns "def add(a, b):\n    total = a + b\n    return total\n"
    When pod.run_refactor(spec) is called with an orchestrator whose pulse returns PhaseResult(passed=False, output="1 failed")
    Then pod.last_phase_files == {str(spec.implementation_file): "def add(a, b):\n    total = a + b\n    return total\n"} and src/add.py is unchanged
    When the worker's generate_refactor returns "def add(a, b):\n    return (a +\n" (not valid Python) and pod.run_refactor(spec) is called again
    Then pod.last_phase_files is None

  @rule-R4
  Scenario: The guard selection records the skipped files and why
    Given src/add.py exists and tests/ holds test_add.py (the spec's test), test_a.py, test_b.py and test_c.py, each importing add, and test_other.py importing nothing from the project
    And an orchestrator whose pulse, for a files dict holding all three candidates, returns PhaseResult(passed=False, output="mixed"); for test_a.py alone, PhaseResult(passed=True, output="ok"); for test_b.py alone, PhaseResult(passed=False, output="x" * 2500 + "END", error="AssertionError"); and for test_c.py alone raises RuntimeError("sandbox down")
    Then pod.last_guard_selection is None before any call
    When pod.pre_build_check(spec) is called
    Then pod.last_guard_selection == {"target": "add.py", "candidates": ["test_a.py", "test_b.py", "test_c.py"], "guards": ["test_a.py"], "found_by": {"test_a.py": [{"module": "add", "role": "target"}], "test_b.py": [{"module": "add", "role": "target"}], "test_c.py": [{"module": "add", "role": "target"}]}, "skipped": [{"path": "test_b.py", "error": "AssertionError", "output": the last 2000 characters of "x" * 2500 + "END"}, {"path": "test_c.py", "error": "RuntimeError: sandbox down", "output": ""}]}
    And its result's output starts with "guarding with 1 test file(s), 2 skipped: fail at baseline"
    When pod.last_guard_selection is set to None and pod.pre_build_check(spec) is called again
    Then pod.last_guard_selection is None (the cached selection is reused)

  @rule-R4
  Scenario: A guard selection with nothing to guard
    Given src/add.py exists and tests/ holds only test_add.py
    When pod.pre_build_check(spec) is called
    Then pod.last_guard_selection == {"target": "add.py", "candidates": [], "guards": [], "found_by": {}, "skipped": []}
    And with src/calc.py holding "from add import add\n\ndef total(xs):\n    return sum(xs)\n" and tests/test_calc.py importing calc, after pod.last_guard_selection is reset by a new pod, pre_build_check gives "found_by": {"test_calc.py": [{"module": "calc", "role": "caller"}]}

  @rule-R5
  Scenario: The pulses and results are unchanged
    Given src/add.py exists, tests/ holds test_add.py and test_a.py importing add, and an orchestrator whose pulse returns PhaseResult(passed=True, output="ok") and records each files dict
    When pod.pre_build_check(spec) and then pod.run_green(spec) with generate_implementation returning "def add(a, b):\n    return a + b\n" are called
    Then there are exactly three pulses, in this order: the guard baseline (its keys are exactly {"add.py", "test_a.py"}), the pre-build check's (exactly {"add.py", "test_add.py"}), and GREEN's (exactly {"add.py", "test_a.py", "test_add.py"}, with "add.py" mapped to the new code)
    And src/add.py now holds "def add(a, b):\n    return a + b\n" and run_green's result has passed True

  @rule-R6
  Scenario: The pod's phase functions stay small and keep their docstrings
    Given acezero/agents/python_language_pod.py parsed with ast
    Then ast.get_docstring of _guard_tests starts with "Other test files that import the target module or an --edit file" and that of _baseline_passing starts with "The candidates that pass against the current on-disk code"
    And each function R6 lists has at most the branch count and span R6 gives it (e.g. run_red at most 15 branches and 74 lines, _run_green_impl at most 22 and 155)
    And the same check, run on a sample function with 7 if statements against a limit of 6, reports that function's name

  @rule-R7
  Scenario: The pod hands its event sink to the worker
    Given a pod built as in the testing strategy
    Then pod.event_sink is None
    When pod.set_event_sink(sink) is called with a function that appends (kind, data) to a list
    Then pod.event_sink is sink and the worker's event_sink is sink
    When pod.set_event_sink(None) is called
    Then pod.event_sink is None and the worker's event_sink is None

  @rule-R8
  Scenario: Each sandbox run says why it ran and where
    Given src/add.py holding "def add(a, b):\n    return 0\n", tests/test_add.py, and tests/test_a.py importing add
    And an orchestrator double whose pulse returns PhaseResult(passed=True, output="1 passed"), whose describe() returns {"runner": "Double"}, and whose last_gates is [{"gate": "tests", "passed": True, "detail": "1 passed", "exit_code": 0}]
    And pod.set_event_sink(sink) with sink appending (kind, data)
    When pod.pre_build_check(spec) and then pod.run_green(spec), with generate_implementation returning "def add(a, b):\n    return a + b\n", are called
    Then the sink got only "pulse" events (the MagicMock worker reports nothing), in start/end pairs, whose purposes in order are "guard baseline", "pre-build check" and "GREEN"
    And the "GREEN" start is {"stage": "start", "purpose": "GREEN", "files": 3, "tests": ["test_a.py", "test_add.py"], "sandbox": {"runner": "Double"}}
    And the "GREEN" end has "passed" True, "error" None, "output" "1 passed", "gates" [{"gate": "tests", "passed": True, "detail": "1 passed", "exit_code": 0}] and "seconds" a float >= 0
    And with the combined guard baseline failing and test_a.py's own run passing, the purposes start "guard baseline", "guard baseline: test_a.py"
    And the orchestrator's pulse calls are the same, in number and arguments, as the same run with no sink

  @rule-R8
  Scenario: A sandbox run that raises still ends
    Given the R8 setup with pulse raising RuntimeError("container gone") during run_green
    When pod.run_green(spec) is called
    Then it raises RuntimeError("container gone") as before pass 2d, and the sink's last two events are the "GREEN" start and an end with "passed" False, "error" "RuntimeError: container gone" and "output" ""
    And with a sink that raises ValueError on every call, pod.run_green(spec) returns the same PhaseResult as without a sink

  @rule-R11 @rule-R10
  Scenario: Failed attempts leave through one exit
    Given the R8 setup, patch mode off, no cognitive trace, and pod._record_usage replaced by a MagicMock
    When generate_implementation raises RuntimeError("no reply") and pod.run_green(spec) is called
    Then its PhaseResult == PhaseResult(passed=False, output="", error="no reply"), pod._record_usage was called exactly once, with spec.cycle_number, and pod.last_gates == [{"gate": "model reply", "passed": False, "detail": "no reply"}]
    When generate_implementation returns "import subprocess\n\ndef add(a, b):\n    return a + b\n" and pod.run_green(spec) is called
    Then its error starts with "ForbiddenImport: ", its retrieved_bullet_ids == [], no pulse was sent for it, and pod.last_gates[-1] == {"gate": "import filter", "passed": False, "detail": its error}
    When the pod uses use_patch_mode=True and generate_patch returns a SEARCH block that matches nothing in src/add.py
    Then its error starts with "PATCH_APPLY_FAILED: " and pod.last_gates[-1] == {"gate": "patch applied", "passed": False, "detail": its error}
    When tests/test_add.py holds "def test_old():\n    assert True\n", generate_test returns "def test_old():\n    assert False\n" (it edits test_old and adds no test) and pod.run_red(spec) is called
    Then its error == "RED_INVALID: changed existing tests: test_old; no new test -- keep every existing test unchanged and append exactly one new test", pod._record_usage was called once more, and pod.last_gates[-1] == {"gate": "red guard", "passed": False, "detail": that error}
    And acezero/agents/python_language_pod.py parsed with ast has _run_green_impl at most 135 lines and _run_multi_file_green at most 128
    And the source of run_red contains "features/red_append.feature" and "features/red_guard.feature", and that of _run_green_impl contains "losing previously-passing behaviour" and "features/green_no_whole_file.feature"

  @rule-R9 @rule-R10
  Scenario: A GREEN attempt lists its gates in order
    Given the R8 setup, patch mode off and no cognitive trace: the orchestrator's pulse returns PhaseResult(passed=True, output="1 passed") and orchestrator.last_gates is set to the list [{"gate": "tests", "passed": True, "detail": "1 passed", "exit_code": 0}] (on a bare MagicMock it is not a list, so no sandbox gates would be appended)
    When pod.run_green(spec) is called and the pulse passes
    Then pod.last_gates == [{"gate": "model reply", "passed": True, "detail": ""}, {"gate": "import filter", "passed": True, "detail": ""}, {"gate": "tests", "passed": True, "detail": "1 passed", "exit_code": 0}]
    When generate_implementation returns "import subprocess\n\ndef add(a, b):\n    return a + b\n" and pod.run_green(spec) is called
    Then pod.last_gates == [{"gate": "model reply", "passed": True, "detail": ""}, {"gate": "import filter", "passed": False, "detail": the run's PhaseResult error}] and no pulse was sent for it
    When the pod uses use_patch_mode=True and generate_patch returns a SEARCH block that matches nothing in src/add.py
    Then pod.last_gates == [{"gate": "model reply", "passed": True, "detail": ""}, {"gate": "patch applied", "passed": False, "detail": the run's PhaseResult error}]
    And each run's PhaseResult is as before pass 2d (R10): compare passed, output and error, and retrieved_bullet_ids as the pod sets them today -- [] on the run that reached the pulse and on the import-filter rejection, None on the patch failure (that exit has never set it)

  @rule-R9
  Scenario: A RED attempt lists its gates
    Given the R8 setup with no tests/test_add.py yet and generate_test returning "from add import add\n\ndef test_add():\n    assert add(1, 2) == 3\n"
    And the orchestrator's pulse returning PhaseResult(passed=False, output="FAILED test_add.py::test_add - assert 0 == 3\n1 failed") with last_gates [{"gate": "tests", "passed": False, "detail": "1 failed", "exit_code": 1}]
    When pod.run_red(spec) is called
    Then [g["gate"] for g in pod.last_gates] starts with ["model reply", "import filter", "red guard", "tests"] and every one of those three host gates passed
    When generate_test returns "def broken(:\n"
    Then pod.last_gates == [{"gate": "model reply", "passed": False, "detail": the run's PhaseResult error}]

  @rule-R9
  Scenario: A REFACTOR attempt lists its gates
    Given src/add.py holding "def add(a, b):\n    return a + b\n", patch mode off, and the orchestrator's pulse passing with last_gates [{"gate": "tests", "passed": True, "detail": "1 passed", "exit_code": 0}]
    When generate_refactor returns "def add(a, b):\n    total = a + b\n    return total\n" and pod.run_refactor(spec) is called
    Then [g["gate"] for g in pod.last_gates] == ["model reply", "valid Python", "import filter", "tests"]
    When generate_refactor returns "def add(a, b):\n    return (a +\n"
    Then pod.last_gates == [{"gate": "model reply", "passed": True, "detail": ""}, {"gate": "valid Python", "passed": False, "detail": a str that is not empty}]
