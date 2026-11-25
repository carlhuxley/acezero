# Build:
#   ace tdd --feature features/edit_file_staging.feature
#     --impl acezero/agents/python_language_pod.py
#     --test tests/test_edit_file_staging.py
#     --model openrouter/openai/gpt-6-luna-pro
#
# Every sandbox run of a build sends the build's --edit files, wherever
# they live in the project.
#
# Today (checked 2026-11-16): a build's --edit files are
# PodSpec.extra_target_files. Multi-file GREEN (_run_multi_file_green) and
# the guard baseline (_guard_tests) send them, and since 2026-11-16 so do
# pre_build_check (features/pre_build_check.feature rule R9) and recheck
# (features/lint_recheck.feature rule R8). run_red and run_refactor do not:
# their pulse sends _sibling_files (in a package layout, the source root
# only), the test file and the implementation file. A --edit file outside
# the source root is missing from the sandbox. Seen 2026-11-16 in a build
# whose --impl and --edit files both lived outside the source root: RED accepted a
# test whose only failure was "ModuleNotFoundError: No module named
# 'scripts.edition_boundary'", and REFACTOR failed the cycle with the same
# error after GREEN had passed.
#
# acezero/agents/python_language_pod.py, PythonLanguagePod:
#   [R1] run_red's pulse also sends each of spec.extra_target_files that
#        exists, with its text on disk, keyed by self._key (project-relative
#        in a package layout). A target under the source root is already in
#        _sibling_files and is sent once.
#   [R2] run_refactor's pulse sends them the same way, besides the test
#        file and the refactored implementation.
#   [R3] _sibling_files and _package_files do not change, and a build with
#        no --edit files pulses exactly the files it pulses today.
#
# Testing strategy: tests/test_edit_file_staging.py builds a package-layout
# project under tmp_path (src/__init__.py "", src/export.py,
# scripts/boundary.py, tests/test_export.py) and a
# PythonLanguagePod(worker, tmp_path, orchestrator, package_layout=True)
# with a MagicMock() worker and a MagicMock() orchestrator whose pulse
# returns a PhaseResult. For RED, the test file does not exist yet and
# worker.generate_test returns one new test; the pulse returns
# PhaseResult(passed=False, output="1 failed"). For REFACTOR, the test and
# implementation files exist, the pod is built with use_patch_mode=False,
# and worker.generate_refactor returns the implementation unchanged; the
# pulse returns PhaseResult(passed=True, output="1 passed"). Assert on
# orchestrator.pulse.call_args_list[-1].args[0]. No real sandbox.

Feature: A build's sandbox runs include its --edit files
  As someone running ace tdd with --edit files outside the source root
  I want RED and REFACTOR to run with those files present
  So that a test fails for the behaviour it checks, not for a missing module

  @rule-R1
  Scenario: RED sends the build's other target files
    Given a package-layout project with src/__init__.py "", src/export.py "VALUE = 1\n" and scripts/boundary.py "LIMIT = 2\n", and no test file yet
    And a spec for tests/test_export.py and src/export.py whose extra_target_files is [scripts/boundary.py]
    When run_red runs and the worker returns one new test
    Then the pulse sends "scripts/boundary.py" with "LIMIT = 2\n", "src/export.py" with "VALUE = 1\n" and the test file

  @rule-R2
  Scenario: REFACTOR sends the build's other target files
    Given the same project with a passing tests/test_export.py on disk
    And a spec for tests/test_export.py and src/export.py whose extra_target_files is [scripts/boundary.py]
    When run_refactor runs and the worker returns the implementation unchanged
    Then the pulse sends exactly src/__init__.py, src/export.py, scripts/boundary.py and tests/test_export.py with their texts on disk

  @rule-R3
  Scenario: A build without --edit files pulses what it does today
    Given the same project and a spec for tests/test_export.py and src/export.py with no extra_target_files
    When run_refactor runs and the worker returns the implementation unchanged
    Then the pulse sends exactly src/__init__.py, src/export.py and tests/test_export.py
