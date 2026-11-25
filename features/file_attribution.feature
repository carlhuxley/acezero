# STATUS (2026-11-10): written by hand after three discarded builds, none
# of which failed on its own code (notes below and for the third build).
# Tests: tests/test_file_attribution.py.
#
# First build (2026-11-09, 2/6 scenarios, $0.26) discarded: this spec's
# testing strategy then said a RED "that passes" needs run_red to return
# passed=True. A RED that passes means the scenario is already satisfied
# and GREEN never runs, so the build's tests made RED pass and the code was
# bent to fit: the already-satisfied guard skipped when extra target files
# were set, and "files"/"test_id" were added only when cycle_number > 1.
# The testing strategy below is corrected.
#
# Second build (2026-11-10, 0/6) discarded: its code added "files" and
# "test_id" as specified, but every GREEN attempt failed two guard tests in
# tests/test_cognitive_trace_wiring.py that asserted the exact old payload
# ({"file", "cycle"[, "cognitive_trace"]}). Those tests now check only the
# keys they own, which is what [R4] promises.
#
# Third build (2026-11-10, 0/6) discarded: 17 of 18 GREEN attempts failed
# on an existing test in tests/test_tdd_cycle_runner.py, the file the
# build wrote its tests into, that needs a package the build sandbox does
# not install. tests/conftest.py now skips such tests there.
#
# Record which files each scenario's GREEN changed, so a build's files can
# be traced to the scenarios that wrote them (and to a failed one).
#
# Today (checked 2026-11-07): IMPLEMENTATION_GENERATED's payload is
# {"file", "cycle"} (plus "cognitive_trace" when on), and "file" is always
# the cycle's implementation file (PodSpec.implementation_file), whichever
# files GREEN changed. features/build_cost_wiring.feature's build edited
# acezero/agents/python_language_pod.py and acezero/cli/main.py through
# --edit, yet all 9 of its IMPLEMENTATION_GENERATED events name
# acezero/analytics/token_efficiency.py. Nothing records which scenario
# wrote which file, so a build marked failed (one of 11 scenarios) cannot
# show that two of its files were right as written.
#
# acezero/agents/tdd_cycle_runner.py, TDDCycleRunner.run:
#   [R1] Before a cycle's first GREEN attempt, the runner records the text
#        of each of its target files: spec.implementation_file and every
#        path in spec.extra_target_files, None for one that does not exist.
#        The test file is not a target.
#   [R2] IMPLEMENTATION_GENERATED's payload gains "files": the str of each
#        target file whose text after GREEN differs from its recorded text
#        (a created file counts; an unchanged one does not), in the order
#        implementation_file, then extra_target_files as given. It is []
#        when GREEN changed none of them.
#   [R3] It also gains "test_id", the same value as that cycle's
#        CYCLE_COMPLETED "test_id" (f"{spec.test_file.name}::{spec.scenario_name
#        or spec.feature_requirement}"), computed by one helper both use.
#   [R4] "file" and "cycle" (and "cognitive_trace") are unchanged, so
#        readers of today's payload keep working.
# REFACTOR's changes are not attributed: IMPLEMENTATION_GENERATED is
# emitted after GREEN, before REFACTOR, as today.
#
# Testing strategy: tests/test_tdd_cycle_runner.py's doubles. Subclass its
# ControlledPod (RED fails, so GREEN runs) and override run_green to write
# files under tmp_path, then return PhaseResult(passed=True, ...). Record
# events with its _SpyAuditClient (emit_simple's event_type and payload)
# and pick IMPLEMENTATION_GENERATED and CYCLE_COMPLETED from .events. RED
# must never pass in these tests: a passing RED is "already satisfied", the
# runner skips GREEN, and no IMPLEMENTATION_GENERATED is emitted. Every
# payload rule holds for every cycle number.

Feature: Each scenario's GREEN records the files it changed
  As someone reviewing what ACE built
  I want each IMPLEMENTATION_GENERATED event to name the files GREEN changed and its scenario
  So that a build's files can be traced to the scenarios that wrote them

  @rule-R1 @rule-R2
  Scenario: The files GREEN changed are recorded, in target order
    Given a spec with implementation file "add.py" (existing) and extra target files "util.py" (existing) and "new.py" (absent)
    And a pod whose GREEN rewrites add.py and creates new.py, leaving util.py unchanged
    When a cycle runs
    Then IMPLEMENTATION_GENERATED's "files" is [str of add.py, str of new.py]

  @rule-R2
  Scenario: GREEN that changes only an extra target names only that file
    Given a spec with implementation file "add.py" and extra target file "util.py", both existing
    And a pod whose GREEN rewrites only util.py
    When a cycle runs
    Then IMPLEMENTATION_GENERATED's "files" is [str of util.py] and its "file" is still str of add.py

  @rule-R2
  Scenario: GREEN that changes nothing records no files
    Given a pod whose GREEN passes without writing any file
    When a cycle runs
    Then IMPLEMENTATION_GENERATED's "files" is []

  @rule-R1
  Scenario: The test file is never a recorded file
    Given a pod whose GREEN rewrites the test file and the implementation file
    When a cycle runs
    Then IMPLEMENTATION_GENERATED's "files" is [str of the implementation file]

  @rule-R3
  Scenario: The event names its scenario as CYCLE_COMPLETED does
    Given a spec with scenario_name "Adds two numbers" and test file "test_add.py"
    When a cycle runs
    Then IMPLEMENTATION_GENERATED's "test_id" is "test_add.py::Adds two numbers"
    And it equals that cycle's CYCLE_COMPLETED "test_id"

  @rule-R4
  Scenario: Today's payload keys are kept
    Given a spec whose implementation file is "add.py", cycle number 3
    When a cycle runs
    Then IMPLEMENTATION_GENERATED's payload has "file" str of add.py and "cycle" 3, alongside "files" and "test_id"
