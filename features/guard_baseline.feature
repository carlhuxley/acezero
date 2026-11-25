# Issue #109: the guard baseline costs one sandbox run per candidate test
# file whenever the combined run fails, and it is paid again on every build.
#
# Measured: the #139 build (.ace/runs/worker_agent.20261120T163111Z.events.jsonl)
# spent 593 s of 1063 s (56%) on the guard baseline: the combined run (17 s)
# failed, then 54 single-file runs took about 11 s each. Its reruns each paid
# it again with nothing changed.
#
# First build of this spec (2026-11-21, one part, 8 scenarios, $0.45):
# discarded. The rules said in prose that the new code goes in new helpers;
# GREEN put the named-failure loop inside _baseline_guard_results (25
# branches, 103 lines against a limit of 7 / 52), so pod_phase_events R6's
# size test failed every attempt. Its cache keyed only the targets and
# candidates, and its file name was this feature's run record
# (.ace/runs/<feature stem>.json). Now two parts, each starting from a pure
# function the tests call directly.
#
# Part 1 (R1-R5): drop failing files by name. Build:
#   ace tdd --feature features/guard_baseline.feature
#     --impl acezero/agents/python_language_pod.py
#     --test tests/test_guard_baseline.py
#     --scenario "pytest's summary lines name the candidates that failed"
#     --scenario "Each candidate on its own, as today"
#     --scenario "Files the combined run names are dropped and the rest rechecked once"
#     --scenario "A collection error is dropped, then a failure found on the recheck"
#     --scenario "A recheck that names nothing falls back to the files still in it"
#     --scenario "A security-gate failure is not read for names"
#     --scenario "The baseline functions stay small"
#     --model openrouter/openai/gpt-6-luna-pro
# Part 2 (R6-R9): the cache, built after part 1 is committed, with the
# remaining scenarios by name.
#
# Today (checked 2026-11-21 at an earlier commit), acezero/agents/python_language_pod.py:
# _guard_tests(spec) (5 branches, 43 lines) resolves the guards once per
# target set per pod (self._guard_cache, in memory). _baseline_passing builds
# baseline_files (self._sibling_files plus each existing target) and returns
# self._baseline_guard_results(baseline_files, candidates) (5 branches, 39
# lines): one pulse with every candidate, purpose "guard baseline"; if it
# raises or fails, one pulse per candidate in sorted key order, purpose
# f"guard baseline: {key}", keeping those that pass; a candidate whose own
# run raises is skipped with {"path": key, "error": f"{type(exc).__name__}:
# {exc}", "output": ""}, one that fails with {"path": key, "error":
# result.error, "output": result.output[-2000:]}. last_guard_selection's
# "skipped" holds these, sorted by path (pod_phase_events.feature R4).
# A failed pytest run's output ends with its short summary: one line per
# failed test, "FAILED <path>::<test> - <message>", and one per file that
# could not be collected, "ERROR <path>" or "ERROR <path>::<test>". A
# collection error stops the whole run ("Interrupted: 1 error during
# collection"), so the other files' results are unknown. <path> is the
# file's path under the workspace, which is the candidate's key (a basename
# in the flat layout, a project-relative path in the package layout).
#
# acezero/agents/python_language_pod.py, part 1:
#   [R1] A module-level function _named_failures(output: str, keys:
#        Iterable[str]) -> dict[str, list[str]]. For each line of output
#        that starts with "FAILED " or "ERROR ", its path is the text after
#        that word up to the first "::" or " - " (or the end of the line),
#        stripped, with a leading "/workspace/" removed. When the path is
#        one of keys, the line plus "\n" is appended to that key's list.
#        The result has a key only for each key named at least once, in
#        order of first appearance; lines keep their output order.
#   [R2] A method _baseline_each(self, baseline_files: dict[str, str],
#        candidates: dict[str, str]) -> tuple[dict[str, str], list[dict[str,
#        str | None]]] holds today's one-run-per-candidate loop, moved
#        unchanged: the same purposes, order, files, kept guards and skipped
#        records as today, for exactly the candidates it is given.
#   [R3] In _baseline_guard_results, when the combined run returns (does not
#        raise), fails, its error does not start with "Security gate:", and
#        _named_failures(its output, the candidates) is not empty, the named
#        candidates are dropped and the rest are run together again, purpose
#        f"guard baseline: recheck {n}" (n = 1, 2, 3), with baseline_files
#        and the remaining candidates only. This repeats while a recheck
#        fails in the same way and names at least one candidate still in it,
#        for at most 3 rechecks. The candidates of the first run that passes
#        are the guards; when none are left, there are no guards and no
#        further run. Otherwise -- the combined run raises, or a run fails
#        naming none of its candidates, or its error starts with "Security
#        gate:", or the third recheck fails -- _baseline_each runs for the
#        candidates still in that run. Candidates already dropped by name
#        are never run again.
#   [R4] Each candidate dropped by name is skipped with {"path": key,
#        "error": that run's PhaseResult error (None when it has none),
#        "output": its _named_failures lines joined, last 2000 characters}.
#        _baseline_guard_results returns the same tuple shape as today.
#   [R5] Unchanged: a combined run that passes returns every candidate with
#        nothing skipped; the candidates found, "found_by", pre_build_check's
#        report text and the in-memory cache are as today. Sizes, counted as
#        pod_phase_events.feature R6 counts: _baseline_guard_results at most
#        12 branch nodes and 60 lines, _baseline_each at most 7 and 40,
#        _named_failures at most 6 and 25; _guard_tests within R6's 7 / 56.
#        The recheck purpose joins pod_phase_events.feature R8's list.
#
# acezero/agents/python_language_pod.py, part 2:
#   [R6] A module-level function _guard_digest(targets: list[str], files:
#        dict[str, str], sandbox: dict | None) -> str: the SHA-256 hex
#        digest of json.dumps({"targets": sorted(targets), "files": {key:
#        SHA-256 hex digest of content.encode("utf-8") for each file},
#        "sandbox": sandbox}, sort_keys=True).encode("utf-8").
#   [R7] Cache between builds, in <project_root>/.ace/runs/cache/
#        guard_baseline.json (a subdirectory, so no feature's run record
#        .ace/runs/<stem>.json can collide with it). After a target set with
#        at least one candidate is resolved by running baseline pulses, the
#        pod saves {"selection": last_guard_selection, "saved": time.time()}
#        under _guard_digest(the target keys, every file of the combined run
#        -- baseline_files and the candidates --, the orchestrator's
#        describe() when it is callable and returns a dict, else None). File
#        shape: {"version": 1, "entries": {digest: entry}}, keeping the 20
#        newest entries by "saved". Before any baseline pulse, a pod whose
#        in-memory cache misses computes that digest; when the file has an
#        entry for it whose "selection" is a dict with the five keys of
#        pod_phase_events R4, whose "candidates" equal today's candidate
#        keys and whose "guards" are among them, it uses it and runs no
#        baseline pulse: the guards are those candidates, and
#        last_guard_selection, _guard_cache and _guard_summary are set as if
#        resolved. The info log line then ends " (baseline cached)".
#   [R8] The cache never blocks a build: a missing, unreadable or malformed
#        file, or an entry of the wrong shape, is a miss; a failure to create
#        the directory or write is logged with logger.warning
#        and the build goes on; the file is written to guard_baseline.json.tmp
#        beside it, then Path.replace, so a crash mid-write leaves the old
#        file. Entries never expire (deleting the file forces a fresh
#        baseline).
#   [R9] Unchanged: everything in R5; commit_to_disk (which still ends
#        tmp = dst.with_suffix(".tmp"), tmp.write_text(code),
#        os.replace(tmp, dst)) and the module's imports other than hashlib
#        and json. The cache code goes in
#        functions whose names contain "guard_cache" or "guard_digest", each
#        at most 8 branch nodes and 40 lines; _guard_tests stays within 7 / 56.
#
# Not in scope: skipping bandit in baseline runs (the orchestrator's pulse
# has no option for it); running only the candidates' tests (the combined
# run already holds only the source tree and the candidates); logging a cache
# hit as its own event (the absence of "guard baseline" pulse events shows
# it).
#
# Testing strategy: tests/test_guard_baseline.py imports _named_failures and
# _guard_digest from acezero.agents.python_language_pod and calls them
# directly. Pod tests build PythonLanguagePod(worker, tmp_path, orchestrator)
# as tests/test_pod_phase_events.py does: worker a MagicMock, src/add.py
# holding "def add(a, b):\n    return a + b\n", and tests/ holding
# test_add.py (the spec's test) and candidates test_a.py, test_b.py and
# test_c.py, each "from add import add\n\ndef test_x():\n    assert add(1, 1)
# == 2\n" with its own name in the test. The orchestrator is a small class
# (not a MagicMock) whose pulse(files) appends sorted(files) to self.calls
# and returns the next PhaseResult from a list given per test (raising it
# when the item is an exception), and whose describe() returns {"runner":
# "Double"}. "The baseline purposes" are the "purpose" of each "pulse" event
# with "stage" "start" that pod.set_event_sink(sink) records (sink appends
# (kind, data)), in order, for purposes starting "guard baseline". Keys are
# the flat layout's basenames. No LLM, no sandbox.

Feature: The guard baseline costs a few sandbox runs, and none on a rebuild
  As a user rebuilding a feature on a module many tests import
  I want the guard baseline to drop failing files by name and to be reused when nothing changed
  So that a build does not spend most of its time re-checking test files

  # --- Part 1: drop failing files by name ------------------------------

  @rule-R1
  Scenario: pytest's summary lines name the candidates that failed
    When _named_failures("test_a.py::test_a PASSED\nFAILED test_b.py::test_b - assert 0 == 2\nERROR /workspace/test_c.py\nERROR test_d.py::test_d\nFAILED other.py::t - x\nsee FAILED test_a.py\nFAILED test_b.py::test_two - boom", ["test_a.py", "test_b.py", "test_c.py"]) is called
    Then the result == {"test_b.py": ["FAILED test_b.py::test_b - assert 0 == 2\n", "FAILED test_b.py::test_two - boom\n"], "test_c.py": ["ERROR /workspace/test_c.py\n"]}
    And list(the result) == ["test_b.py", "test_c.py"]
    And _named_failures("1 failed", ["test_a.py"]) == {}

  @rule-R2
  Scenario: Each candidate on its own, as today
    Given candidates {"test_a.py": A, "test_b.py": B, "test_c.py": C} (the three test files' texts), baseline_files {"add.py": the implementation}, and an orchestrator whose pulses return, in order, PhaseResult(passed=True, output="1 passed"), PhaseResult(passed=False, output="x" * 2500 + "END", error="AssertionError") and RuntimeError("sandbox down")
    When pod._baseline_each(baseline_files, candidates) is called
    Then it returns ({"test_a.py": A}, [{"path": "test_b.py", "error": "AssertionError", "output": ("x" * 2500 + "END")[-2000:]}, {"path": "test_c.py", "error": "RuntimeError: sandbox down", "output": ""}])
    And the baseline purposes are exactly ["guard baseline: test_a.py", "guard baseline: test_b.py", "guard baseline: test_c.py"]
    And orchestrator.calls == [["add.py", "test_a.py"], ["add.py", "test_b.py"], ["add.py", "test_c.py"]]

  @rule-R3 @rule-R4
  Scenario: Files the combined run names are dropped and the rest rechecked once
    Given an orchestrator whose pulses return, in order, PhaseResult(passed=False, output="test_a.py::test_a PASSED\nFAILED test_b.py::test_b - assert 0 == 2\n1 failed, 2 passed", error="exit 1"), then PhaseResult(passed=True, output="2 passed"), then PhaseResult(passed=True, output="1 passed") for the pre-build check's own run
    When pod.pre_build_check(spec) is called
    Then the baseline purposes are exactly ["guard baseline", "guard baseline: recheck 1"]
    And the recheck's files (orchestrator.calls[1]) hold test_a.py and test_c.py and not test_b.py
    And pod.last_guard_selection["guards"] == ["test_a.py", "test_c.py"]
    And pod.last_guard_selection["skipped"] == [{"path": "test_b.py", "error": "exit 1", "output": "FAILED test_b.py::test_b - assert 0 == 2\n"}]
    And the check's result output starts with "guarding with 2 test file(s), 1 skipped: fail at baseline"

  @rule-R3 @rule-R4
  Scenario: A collection error is dropped, then a failure found on the recheck
    Given an orchestrator whose pulses return, in order, PhaseResult(passed=False, output="ERROR test_a.py\nInterrupted: 1 error during collection"), PhaseResult(passed=False, output="FAILED test_c.py::test_c - boom\n1 failed, 1 passed"), PhaseResult(passed=True, output="1 passed"), then PhaseResult(passed=True, output="1 passed") for the pre-build check's own run
    When pod.pre_build_check(spec) is called
    Then the baseline purposes are exactly ["guard baseline", "guard baseline: recheck 1", "guard baseline: recheck 2"]
    And pod.last_guard_selection["guards"] == ["test_b.py"]
    And pod.last_guard_selection["skipped"] == [{"path": "test_a.py", "error": None, "output": "ERROR test_a.py\n"}, {"path": "test_c.py", "error": None, "output": "FAILED test_c.py::test_c - boom\n"}]

  @rule-R3
  Scenario: A recheck that names nothing falls back to the files still in it
    Given an orchestrator whose pulses return, in order, PhaseResult(passed=False, output="FAILED test_b.py::test_b - x\n1 failed, 2 passed"), PhaseResult(passed=False, output="1 failed"), then PhaseResult(passed=True, output="1 passed") for every later run
    When pod.pre_build_check(spec) is called
    Then the baseline purposes are exactly ["guard baseline", "guard baseline: recheck 1", "guard baseline: test_a.py", "guard baseline: test_c.py"]
    And pod.last_guard_selection["guards"] == ["test_a.py", "test_c.py"]
    And in a new pod and project whose combined run returns PhaseResult(passed=False, output="mixed") and every later run passes, the purposes are exactly ["guard baseline", "guard baseline: test_a.py", "guard baseline: test_b.py", "guard baseline: test_c.py"], as today

  @rule-R3
  Scenario: A security-gate failure is not read for names
    Given an orchestrator whose first pulse returns PhaseResult(passed=False, output="FAILED test_b.py::test_b - x", error="Security gate: HIGH=1 MEDIUM=0 LOW=0") and every later pulse PhaseResult(passed=True, output="1 passed")
    When pod.pre_build_check(spec) is called
    Then the baseline purposes are exactly ["guard baseline", "guard baseline: test_a.py", "guard baseline: test_b.py", "guard baseline: test_c.py"]

  @rule-R5
  Scenario: The baseline functions stay small
    Given acezero/agents/python_language_pod.py parsed with ast, branch nodes counted as pod_phase_events.feature R6 counts them
    Then _baseline_guard_results has at most 12 branch nodes and 60 lines, _baseline_each at most 7 and 40, _named_failures at most 6 and 25, and _guard_tests at most 7 and 56
    And _named_failures is a module-level function and _baseline_each a method of PythonLanguagePod

  # --- Part 2: the cache between builds ---------------------------------

  @rule-R6
  Scenario: The digest covers the targets, every file's content and the sandbox
    When d = _guard_digest(["b.py", "a.py"], {"a.py": "x", "test_a.py": "y"}, {"runner": "Double"}) is called
    Then d == hashlib.sha256(json.dumps({"targets": ["a.py", "b.py"], "files": {"a.py": hashlib.sha256(b"x").hexdigest(), "test_a.py": hashlib.sha256(b"y").hexdigest()}, "sandbox": {"runner": "Double"}}, sort_keys=True).encode("utf-8")).hexdigest()
    And changing "y" to "z", the sandbox to None, or the targets to ["a.py"] each gives a different digest

  @rule-R7
  Scenario: A second pod with the same files reuses the baseline
    Given a first pod resolved the guards as in "Files the combined run names are dropped and the rest rechecked once"
    When a new PythonLanguagePod for the same tmp_path, with a new orchestrator double whose every pulse returns PhaseResult(passed=True, output="1 passed") and whose describe() returns {"runner": "Double"}, calls pre_build_check(spec)
    Then the new pod's baseline purposes are [] and its orchestrator.calls has exactly one entry, the pre-build check's own run
    And its last_guard_selection equals the first pod's
    And tmp_path / ".ace" / "runs" / "cache" / "guard_baseline.json" parses as {"version": 1, "entries": {...}} with exactly one entry, whose "selection" equals that last_guard_selection and whose "saved" is a float

  @rule-R7
  Scenario: A changed file or sandbox runs the baseline again
    Given a first pod resolved the guards as in "Files the combined run names are dropped and the rest rechecked once"
    When src/add.py gains a line "# changed\n" and a new pod (orchestrator as in that scenario) calls pre_build_check(spec)
    Then its baseline purposes start with "guard baseline"
    And with no file changed since, a new pod whose orchestrator's describe() returns {"runner": "Other"} (pulses as in that scenario) also runs the baseline
    And the cache file then has three entries

  @rule-R8
  Scenario: A broken cache file is a miss, not a failure
    Given tmp_path / ".ace" / "runs" / "cache" / "guard_baseline.json" holds "not json" and an orchestrator whose every pulse returns PhaseResult(passed=True, output="1 passed")
    When pod.pre_build_check(spec) is called
    Then the baseline purposes are exactly ["guard baseline"] and the check's result passes
    And the file now parses as JSON with "version" 1 and exactly one entry
    And with that entry's "selection" replaced by "oops" in the file, a new pod runs the baseline again
    And in a new project whose tmp_path / ".ace" / "runs" / "cache" is a regular file, not a directory, pre_build_check passes and logs exactly one warning containing "guard-baseline cache"

  @rule-R9
  Scenario: The cache code stays small and leaves the rest alone
    Given acezero/agents/python_language_pod.py parsed with ast, branch nodes counted as pod_phase_events.feature R6 counts them
    Then every function whose name contains "guard_cache" or "guard_digest" has at most 8 branch nodes and 40 lines, and _guard_tests at most 7 and 56
    And _guard_digest is a module-level function
    And the module still has "import os" at top level, and commit_to_disk's source still contains "os.replace(tmp, dst)" and "tmp = dst.with_suffix(\".tmp\")"
    And with a valid cache file holding one entry and tmp_path / ".ace" / "runs" / "cache" / "guard_baseline.json.tmp" made a directory, a pod whose baseline runs (a changed src/add.py) logs exactly one warning containing "guard-baseline cache" and leaves guard_baseline.json byte-for-byte as it was (R8's write goes through the .tmp file)
