# 2026-11-16: [R9] added after a build whose --edit file lived outside the
# source root stopped at this check with
# "ModuleNotFoundError: No module named 'scripts.edition_boundary'": its
# --edit file lives outside the source root, so neither _sibling_files nor
# the check sent it. Build it with:
#   ace tdd --feature features/pre_build_check.feature
#     --impl acezero/agents/python_language_pod.py
#     --test tests/test_pre_build_check.py
#     --scenario "The check sends the build's other target files"
#     --model openrouter/openai/gpt-6-luna-pro
#
# Built 13 of 14 (2026-11-13). Left, in #106: "ace tdd reports the check"
# (the code is in; its test is not). To build it, add --skip-passed: `ace tdd --feature features/pre_build_check.feature
#   --impl acezero/agents/python_language_pod.py
#   --edit acezero/agents/iterative_tdd_runner.py --edit acezero/cli/main.py
#   --model openrouter/openai/gpt-6-luna-pro`
#
# Built 8 of 9 by 2026-11-12 (uncommitted, held for review). Spec amended
# 2026-11-13 after "ace tdd reports the check" failed twice. Its 2026-11-13
# attempts broke test_cycle_progress_wiring (progress order), pulled the
# real sandbox into CLI tests (46 x FileNotFoundError: 'podman') and hit an
# ambiguous main.py anchor. The cause was this spec: [R8] printed the check
# "before the first scenario's line", but [R5] ran it inside run(), after
# that scenario was reported as started and planned, and gave the CLI no way
# to hear the result before run() returned. Amended: [R5] runs the check
# before the loop from the pinned paths, [R5a] reports it through the
# progress hook, [R6] starts no scenario on failure, [R8] prints from the
# hook. [R1] now says the test-file pulse sends no guard tests (the built
# code re-ran all 42 guards in it), and [R2] fixes the report's exact text
# (the built code joined it to the pulse output with a literal backslash-n).
# New or changed scenarios, to rebuild with --scenario: "The test-file
# pulse sends no guard tests", "Guard tests are resolved before any model
# call and reported" (its old test is deleted by hand first), "The check is
# reported before the first scenario starts", "A failed check starts no
# scenario", "A Gherkin build without pinned paths runs no check", "ace tdd
# prints a passed check with its guard report", "ace tdd reports the check".
#
# Stop a build before any model call when its own test file already fails
# in the sandbox, and show the guard tests it will run.
#
# Today (checked 2026-11-10):
# - Nothing runs the build's own test file before RED. RED appends one test
#   to it and pulses the whole file, so a test already in the file that
#   cannot pass in the sandbox fails RED, every GREEN attempt and every
#   scenario. file_attribution's third build (0/6) failed 17 of 18 GREEN
#   attempts this way: tests/test_tdd_cycle_runner.py held a test needing
#   scipy, which the sandbox lacks (fixed since in tests/conftest.py). Each scenario still paid for RED, three GREEN
#   attempts and reflection.
# - PythonLanguagePod._guard_tests resolves the other test files that guard
#   the target, dropping those that fail at baseline (#86), but only at the
#   first GREEN, after RED's model calls; in that build its log line came
#   six minutes into cycle 1. It reports what it dropped only in ace.log.
#
# acezero/agents/python_language_pod.py, PythonLanguagePod:
#   [R1] pre_build_check(spec) -> PhaseResult. When spec.test_file exists,
#        it pulses that file unchanged with the same files a RED pulse
#        sends (_sibling_files, and implementation_file when it exists),
#        and no guard test files: _guard_tests pulses those itself ([R2]).
#        In a flat layout _sibling_files also returns test files next to
#        the module, and RED's pulse sends them too; the check sends what
#        RED sends. Tests for [R1]-[R2] use package_layout=True with src/
#        and tests/ directories, as this repo builds.
#        It passes when that pulse passes, and when the test file does not
#        exist yet (nothing to check, no pulse).
#   [R2] It also resolves the guard tests for spec (_guard_tests), so the
#        baseline pulses happen before any model call and GREEN reuses the
#        cached result. A passing check's PhaseResult.output is exactly
#        "guarding with N test file(s), M skipped: fail at baseline" (N
#        guards kept, M dropped for failing at baseline), one line, with
#        nothing from the pulse's own output.
#   [R3] It makes no LLM call: the worker is not called and the pod's usage
#        records nothing.
#   [R4] When the test-file pulse fails, it returns passed=False with
#        error "PRE_BUILD_FAILED: <test file> fails before this build
#        changes anything" and the failure digest
#        (acezero/utils/pytest_digest.failure_digest). When the pulse
#        raises (the sandbox cannot run), error is "PRE_BUILD_FAILED:
#        could not run the sandbox: <exception>".
#   [R9] The test-file pulse also sends each of spec.extra_target_files
#        (the build's --edit files) that exists, with its text on disk,
#        keyed as every other pulsed file is (self._key: project-relative
#        in a package layout), wherever it lives in the project. A target
#        under the source root is already in _sibling_files and is sent
#        once. RED, GREEN and the guard baseline already send every target
#        (_run_multi_file_green, _guard_tests); this check must send what
#        they send. _sibling_files and _package_files do not change.
#
# acezero/agents/iterative_tdd_runner.py, IterativeTDDRunner:
#   [R5] In Gherkin-driven mode, when run() is given both test_file and
#        impl_file (run_from_feature always gives them), it calls the pod's
#        pre_build_check once, before the scenario loop: before any
#        progress event, any planner call and any RED. The PodSpec has
#        those two paths, extra_target_files=self._extras_for(impl_file),
#        cycle_number 0 and the requirement as feature_requirement. Pods
#        without the method (TypeScript, Go, simulation), and Gherkin runs
#        without both paths, build as today with no check.
#   [R5a] When it runs the check and self.progress has a pre_build method,
#        it calls progress.pre_build(result) with the check's PhaseResult,
#        passed or failed, before anything else is reported.
#   [R6] When the check fails, no cycle runs: run returns an
#        IterativeResult with complete=False, no cycles, every selected
#        scenario False in scenario_outcomes, and the check's error in a
#        new field pre_build_error (None otherwise). No scenario is
#        reported started or finished.
#   [R7] Planner-driven mode is unchanged (its test file is not known
#        before the first planning call).
#
# acezero/cli/main.py, `ace tdd`:
#   [R8] _TerminalProgress.pre_build(result) prints "Pre-build check:
#        passed (<result.output>)" when result.passed, otherwise "Pre-build
#        check: failed" and then result.error on the following lines.
#        _build_feature, when result.pre_build_error is a str (tests'
#        MagicMock results have none), skips the "Done"/"Incomplete"
#        summary and returns failure, so `ace tdd` exits 1.
#
# Not in scope: a flag to skip the check; checking TypeScript, Go or
# simulation builds; checking that tests asserting an event's exact payload
# still fit a spec (that belongs to spec writing, ADR 012).
#
# Testing strategy: PythonLanguagePod with a MagicMock worker and an
# orchestrator double whose pulse returns a chosen PhaseResult (or raises);
# assert the worker is never called (no generate_* method: test,
# implementation, patch, multi-file patch, refactor) and token_usage()
# records nothing. For [R5]-[R6], an IterativeTDDRunner
# with a pod double that has pre_build_check and counts run_red calls, and
# a progress double recording events in order as
# tests/test_cycle_progress_wiring.py does (pre_build recorded as
# ("pre_build", passed)). A passing check is the normal case: tests for a
# failing check must make the pulse fail, never RED. For [R8], call
# _TerminalProgress().pre_build directly with capsys, and drive
# _build_feature with acezero.cli.factory.build_agent patched to return a
# handle double, as tests/test_cli_main_snapshot.py does; no CLI test may
# build a real pod, orchestrator or sandbox.
#
# Review notes (2026-11-13 rebuild, 6 of 7; these three were rebuilt):
# - [R1]: in a flat layout _sibling_files also returns test files next to
#   the module, so pre_build_check itself drops the guard test files from
#   its pulse. _sibling_files and _package_files are shared with every RED
#   and GREEN pulse and must not change: the build made them skip every
#   file named test_*, which drops acezero/agents/test_review_agent.py, a
#   real module.
# - [R2]: use MagicMock() for the worker, as the other pod scenarios do.
#   The first build's hand-written Worker class answered every attribute
#   with a function, so UsageMeter's worker.llm_client.generate raised
#   AttributeError and no implementation could pass.
# - [R8]: call _build_feature with its existing signature (config,
#   feature_path, requirement=..., skip_learn=...) and assert on its
#   (success, iterations) tuple's success; never add parameters to
#   _build_feature for a test. The build added a project_root parameter
#   and a second code path only its test used.
# - [R8], second try (2026-11-13): the test's handle double returned a
#   MagicMock from file_paths_for, which _finish_build_files unpacks into
#   (test, impl), so no implementation could pass. Copy the `project`
#   fixture, `_stub_handle` and `_tdd` from tests/test_cli_main_snapshot.py
#   into tests/test_pre_build_check.py (that file imports acezero.cli.main
#   already). The handle's file_paths_for returns (project / "tests" /
#   "test_widget.py", project / "src" / "widget.py"). Its
#   build_from_feature side effect stands in for the runner: it calls
#   handle.runner.progress.pre_build(PhaseResult(passed=False, output="",
#   error=<the error>)) and returns IterativeResult(complete=False,
#   scenario_outcomes={"S": False}, pre_build_error=<the error>). Assert
#   _tdd(...) == 1 and, from capsys, that "Pre-build check: failed" and the
#   error are printed and "Done" and "Incomplete" are not. The production
#   code for [R8] is already in (cmd_tdd and _build_feature); change it only
#   if this test shows a real gap.
# - [R8], third try (2026-11-13): the test built argparse.Namespace by hand
#   with str values, so _resolve_features raised AttributeError on
#   'str'.is_absolute and GREEN tried to rewrite main.py around it. Run the
#   command only through the copied _tdd(project, handle), which parses real
#   argv with _build_parser() into Path values; never construct
#   argparse.Namespace or call cmd_tdd directly. This scenario needs no
#   production change: a correct test passes against the current code.

Feature: A build stops before any model call when its test file already fails
  As someone running ace tdd
  I want the build's own test file checked in the sandbox before RED
  So that a test that cannot pass there costs nothing instead of a whole build

  @rule-R1 @rule-R3
  Scenario: A test file that passes in the sandbox lets the build go on
    Given an existing test file whose tests pass in the sandbox
    When pre_build_check runs
    Then it passes after one pulse of that file with the files a RED pulse sends
    And no model is called and no usage is recorded

  @rule-R1
  Scenario: No test file yet means nothing to check
    Given a spec whose test file does not exist
    When pre_build_check runs
    Then it passes without pulsing the test file

  @rule-R1
  Scenario: The test-file pulse sends no guard tests
    Given an existing test file that passes and an implementation file imported by one other test file that passes at baseline
    When pre_build_check runs
    Then the pulse of the build's test file sends the build's test file and no other test file

  @rule-R4
  Scenario: A test file that fails at baseline stops the build with its digest
    Given an existing test file one of whose tests fails in the sandbox with "ModuleNotFoundError: No module named 'scipy'"
    When pre_build_check runs
    Then it fails with an error starting "PRE_BUILD_FAILED: test_add.py fails before this build changes anything"
    And the error contains the failing test's name and "No module named 'scipy'"

  @rule-R4
  Scenario: A sandbox that cannot run stops the build
    Given an orchestrator whose pulse raises "podman: image not found"
    When pre_build_check runs
    Then it fails with "PRE_BUILD_FAILED: could not run the sandbox: podman: image not found"

  @rule-R2
  Scenario: Guard tests are resolved before any model call and reported
    Given an existing implementation file imported by two other test files, one of which fails at baseline
    When pre_build_check runs
    Then it passes and its output is exactly "guarding with 1 test file(s), 1 skipped: fail at baseline"
    And the first GREEN pulses with that guard without another baseline pulse

  @rule-R5 @rule-R6
  Scenario: A failed check runs no cycle
    Given a Gherkin build of two scenarios whose pod's pre_build_check fails
    When the build runs
    Then no RED runs, the result is incomplete with no cycles, both scenarios are False, and pre_build_error holds the check's error

  @rule-R5 @rule-R5a
  Scenario: The check is reported before the first scenario starts
    Given a Gherkin build of scenarios "A" and "B" with test_file and impl_file, whose pod's pre_build_check passes, and a progress double
    When the build runs
    Then the progress events begin ("pre_build", True), ("started", 1, 2, "A")
    And the planner was not called before pre_build_check

  @rule-R5a @rule-R6
  Scenario: A failed check starts no scenario
    Given a Gherkin build of scenarios "A" and "B" with test_file and impl_file, whose pod's pre_build_check fails, and a progress double
    When the build runs
    Then the progress events are exactly [("pre_build", False)] and the planner is never called

  @rule-R5
  Scenario: A Gherkin build without pinned paths runs no check
    Given a Gherkin build of one scenario run without test_file and impl_file, whose pod has pre_build_check
    When the build runs
    Then pre_build_check is never called, the scenario's RED runs and pre_build_error is None

  @rule-R5
  Scenario: A pod without the check builds as today
    Given a Gherkin build whose pod has no pre_build_check
    When the build runs
    Then the first scenario's RED runs and pre_build_error is None

  @rule-R7
  Scenario: A planner-driven build runs no pre-build check
    Given a pod that has pre_build_check and a planner whose first increment is COMPLETE
    When the build runs without Gherkin scenarios
    Then pre_build_check is never called and pre_build_error is None

  @rule-R8
  Scenario: ace tdd prints a passed check with its guard report
    Given a passed check whose output is "guarding with 3 test file(s), 1 skipped: fail at baseline"
    When _TerminalProgress reports it
    Then it prints exactly "Pre-build check: passed (guarding with 3 test file(s), 1 skipped: fail at baseline)"

  @rule-R8
  Scenario: ace tdd reports the check
    Given a failed check whose error is "PRE_BUILD_FAILED: test_add.py fails before this build changes anything"
    And a build, with build_agent patched, whose result has that error as pre_build_error
    When _TerminalProgress reports the check and _build_feature finishes
    Then "Pre-build check: failed" and that error are printed, "Done" and "Incomplete" are not, and _build_feature returns failure

  @rule-R9
  Scenario: The check sends the build's other target files
    Given a package-layout project with src/__init__.py "", src/export.py "VALUE = 1\n", scripts/boundary.py "LIMIT = 2\n" and a passing tests/test_export.py
    And a spec for tests/test_export.py and src/export.py whose extra_target_files is [scripts/boundary.py]
    When pre_build_check runs
    Then the test-file pulse sends exactly {"src/__init__.py": "", "src/export.py": "VALUE = 1\n", "scripts/boundary.py": "LIMIT = 2\n", "tests/test_export.py": <its text>}
