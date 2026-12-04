# Built 2026-11-12 (6 of 6). Built with (after part 2 of
# features/patcher_ambiguous_locations.feature, whose outline() this marks):
#   ace tdd --feature features/call_trace.feature \
#     --impl acezero/utils/call_trace.py \
#     --model openrouter/openai/gpt-6-luna-pro
# then the glue below by hand, then features/worker_agent.feature ([R3]-[R4]
# there show the marks to GREEN).
#
# A multi-file GREEN sees which defs the failing test actually ran, so it
# picks the place to change from evidence instead of from matching text.
#
# Today (checked 2026-11-12): nothing tells GREEN which part of an --edit
# file a failing test reaches. acezero/utils/context_map.py's
# nodes_relevant_to finds names a test's source mentions, statically, and
# only on the single-file path. When the same lines sit in two defs, as in
# iterative_tdd_runner.py in both pre_build_check builds, GREEN's only clue
# is which def's name sounds right.
#
# Tracing is limited to the files whose outlines GREEN sees; everything
# else runs untraced. The standard library's `python -m trace --listfuncs`
# traces every call in the process and finds each method's class through
# gc.get_referrers, which grows with the heap: on
# tests/test_patcher_basename_alias.py (6 tests, ACE's conftest) pytest
# took 7 s alone and over 120 s under trace (stopped; measured
# 2026-11-12). A pytest plugin using sys.monitoring (Python 3.12, the
# sandbox's version) records a PY_START only for code in the target files
# and returns DISABLE, so each other function costs one callback, once:
# 6.6 s for the same run, against 5.9 s untraced. Narrowing further, to
# the defs around a guessed anchor, would save no more time, and the marks
# on the whole outline also help when the failure was not an ambiguous
# anchor. No package is added to the sandbox image.
#
# The plugin prints one line per function it saw run, after pytest's own
# output, using code.co_qualname:
#   ACE-RAN /workspace/runner.py Runner.run_a
#   ACE-RAN /workspace/runner.py Runner._helper.<locals>.inner
#   ACE-RAN /workspace/runner.py Runner
#   ACE-RAN /workspace/runner.py <module>
# A class's name alone means its body ran (at import, every time).
#
# 1. acezero/utils/call_trace.py: pure, standard library only.
#   [R1] failed_test_ids(output: str) -> list[str]: for each line that
#        starts "FAILED ", the text after it up to the first " - " (or the
#        line's end), stripped; in output order, each id once. Lines
#        starting "ERROR " and pytest -v's "<id> FAILED" lines are not read.
#   [R2] functions_run(trace_output: str, workspace: str = "/workspace")
#        -> dict[str, set[str]]: each line "ACE-RAN <path> <qualname>"
#        (split at its last space) whose <path> starts with workspace + "/"
#        adds <qualname>, with every ".<locals>" removed, to the set for
#        <path> without that prefix. A qualname whose last dotted part
#        starts with "<" ("<module>", "<lambda>", "<genexpr>", ...) is left
#        out. Other lines are ignored; a file with no names left has no key.
#   [R3] mark_ran(outline: str, ran: set[str]) -> str. outline is
#        acezero/utils/patcher.py's outline(): lines "<kind> <name>  (lines
#        <a>-<b>)", kind "class", "def" or "async def", indented 2 spaces
#        per nesting level. A line's qualname is its name after the names of
#        the lines enclosing it, joined with ".". A def or async def line
#        whose qualname is in ran gets "  [ran by the failing test]" at its
#        end. A class line gets it when a line inside it got it, never for
#        its own name being in ran. Every other line is unchanged.
#
# 2. Glue, by hand after the build:
#   - acezero/harness/ace_calltrace.py: the plugin. Hand-written (it uses
#     sys, which ACE's import filter blocks; as acezero/utils/state_tracer.py).
#     Target files come from the ACE_TRACE_FILES environment variable,
#     os.pathsep-separated, relative to ACE_TRACE_ROOT (default
#     /workspace); a function counts when its co_filename is exactly one of
#     them under that root. (Written 2026-11-12: "ends with", as first
#     specced, let a target runner.py match pytest's own _pytest/runner.py.)
#     It prints the ACE-RAN lines, sorted, to sys.__stdout__ at
#     pytest_unconfigure and releases its sys.monitoring tool id.
#   - acezero/agents/podman_runner.py, PodmanRunner.trace_functions(files,
#     test_ids, targets) -> str: writes files plus the plugin (as
#     _ace_calltrace.py) as send_pulse does, then runs
#     `python -B -P -m pytest -q -p no:cacheprovider -p _ace_calltrace
#     --timeout=<as send_pulse> /workspace/<id>...` in send_pulse's workdir
#     with PYTHONPATH=/workspace and ACE_TRACE_FILES set to targets; no
#     bandit; the exec limited to 120 seconds by `timeout` inside the
#     container (killing podman exec on the host would leave pytest
#     running). Returns stdout; "" when it times out or podman fails.
#   - acezero/agents/podman_orchestrator.py, trace_functions(files,
#     test_ids, targets) -> str: the runner's when it has one, else "".
#   - acezero/agents/python_language_pod.py: run_red keeps
#     failed_test_ids(<RED pulse output>) for its cycle when RED fails as
#     expected. Tracing is an escalation step, run only when GREEN is
#     struggling: a cycle's first multi-file GREEN attempt never traces.
#     The first later attempt in that cycle (the one before failed: its
#     patch did not apply, or the tests still failed), when that list is
#     non-empty, calls trace_functions with the files that attempt's GREEN
#     pulse would send, before its patch, and its existing_by_file keys as
#     targets, and passes functions_run(...) to
#     generate_multi_file_patch as ran_by_file (keys as in
#     existing_by_file). The cycle's remaining attempts reuse it. At most
#     one trace per cycle, so its time (about one more run of the failing
#     tests; see the timing above)
#     is paid only by cycles that already failed once. Any error leaves
#     ran_by_file None; tracing never fails GREEN. Its time goes in
#     ace.log. Until the worker accepts ran_by_file
#     (features/worker_agent.feature [R3]), no trace is run, so none is
#     paid for that nothing would read.
#   Glue written 2026-11-12: acezero/harness/ace_calltrace.py,
#   PodmanRunner.trace_functions, PodmanOrchestrator.trace_functions,
#   PythonLanguagePod._trace_for_retry; tests in
#   tests/test_python_pod_call_trace.py and tests/test_podman_runner.py.
#   - Tests: the pod with an orchestrator double (no trace on attempt 1,
#     one trace on attempt 2 and none after it, ids from RED's output,
#     files before the patch, None on error), and one real-podman test in
#     tests/test_podman_runner.py.
#
# Not in scope: single-file GREEN and REFACTOR; TypeScript and Go; a trace
# of passing tests; line-level coverage; tracing only the defs around a
# guessed anchor (no faster, see above).
#
# Testing strategy: plain strings in, whole-value comparisons out.
#
# Import as:
#   from acezero.utils.call_trace import failed_test_ids, functions_run, mark_ran

Feature: GREEN sees which defs the failing test ran
  As the model writing a multi-file GREEN patch
  I want the defs the failing test ran marked in each file's outline
  So that I change the code on the test's path instead of code that only looks like it

  @rule-R1
  Scenario: Failed tests are read from pytest's summary lines
    Given the output
      """
      tests/test_a.py::test_x FAILED                                           [ 50%]
      =========================== short test summary info ============================
      FAILED tests/test_a.py::test_x - AssertionError: assert 1 == 2
      FAILED tests/test_a.py::test_y
      ERROR tests/test_b.py
      FAILED tests/test_a.py::test_x - AssertionError: assert 1 == 2
      ========================= 2 failed, 1 error in 0.20s ===========================
      """
    When failed_test_ids is called on it
    Then the result is ["tests/test_a.py::test_x", "tests/test_a.py::test_y"]

  @rule-R1
  Scenario: Output with no failed test gives none
    When failed_test_ids is called on "test_a.py::test_x PASSED\n1 passed in 0.01s\n"
    Then the result is []

  @rule-R2
  Scenario: Functions run in the workspace are grouped by file
    Given the trace output
      """
      FAILED test_runner.py::test_a - assert 1 == 5
      ACE-RAN /usr/lib/python3.12/unittest/runner.py TextTestRunner
      ACE-RAN /workspace/runner.py <module>
      ACE-RAN /workspace/runner.py Runner
      ACE-RAN /workspace/runner.py Runner.run_a
      ACE-RAN /workspace/runner.py Runner._helper.<locals>.inner
      ACE-RAN /workspace/runner.py Runner.run_a.<locals>.<lambda>
      ACE-RAN /workspace/acezero/cli/main.py cmd_tdd
      ACE-RAN /workspace/notes.py <module>
      ACE-RAN /workspacex/other.py f
      """
    When functions_run is called on it
    Then the result is {"runner.py": {"Runner", "Runner.run_a", "Runner._helper.inner"}, "acezero/cli/main.py": {"cmd_tdd"}}

  @rule-R3
  Scenario: A def the failing test ran is marked, and so is its class
    Given the outline
      """
      class Runner  (lines 1-9)
        def run_a  (lines 2-3)
        def run_b  (lines 4-5)
        def _helper  (lines 6-9)
          def inner  (lines 7-8)
      def free  (lines 10-11)
      async def fetch  (lines 12-13)
      """
    When mark_ran is called with ran {"Runner", "Runner.run_a", "Runner._helper", "Runner._helper.inner", "fetch"}
    Then the result is
      """
      class Runner  (lines 1-9)  [ran by the failing test]
        def run_a  (lines 2-3)  [ran by the failing test]
        def run_b  (lines 4-5)
        def _helper  (lines 6-9)  [ran by the failing test]
          def inner  (lines 7-8)  [ran by the failing test]
      def free  (lines 10-11)
      async def fetch  (lines 12-13)  [ran by the failing test]
      """

  @rule-R3
  Scenario: A class whose body alone ran is not marked
    When mark_ran is called with outline "class Config  (lines 1-3)\n  def load  (lines 2-3)\n" and ran {"Config"}
    Then the result is "class Config  (lines 1-3)\n  def load  (lines 2-3)\n"

  @rule-R3
  Scenario: Nothing ran leaves the outline as it was
    When mark_ran is called with outline "def a  (lines 1-2)\n" and ran an empty set
    Then the result is "def a  (lines 1-2)\n"
    And mark_ran with outline "" and ran {"a"} gives ""
