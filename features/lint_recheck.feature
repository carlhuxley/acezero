# 2026-11-17: rule R9 added. A failed build's files got ruff's safe fixes
# with no recheck (R5 skips it on a failed build, since the build's tests do
# not all pass): building #118 step 4b ended Incomplete and F401 removed the
# imports its one passed scenario's test checks, so that test failed on disk.
# The failed-build half of "No recheck when the fixes change nothing or the
# build failed" asserted those fixes and was removed from it (and from
# test_tdd_skips_recheck_for_unchanged_lint_and_failed_build) by hand. Build:
#   ace tdd --feature features/lint_recheck.feature
#     --impl acezero/cli/main.py
#     --test tests/test_lint_recheck.py
#     --scenario "A failed build's lint findings are reported but not fixed"
#     --model openrouter/openai/gpt-6-luna-pro
#
# 2026-11-16: [R8] added, the gap pre_build_check.feature's [R9] fixes:
# recheck did not send --edit files outside the source root either. Build:
#   ace tdd --feature features/lint_recheck.feature
#     --impl acezero/agents/python_language_pod.py
#     --test tests/test_lint_recheck.py
#     --scenario "A recheck sends the build's other target files"
#     --model openrouter/openai/gpt-6-luna-pro
#
# Issue #121. Build in three passes, one per file, with the same test file:
#   Pass 1, the pod ([R1]-[R2]):
#   ace tdd --feature features/lint_recheck.feature
#     --impl acezero/agents/python_language_pod.py
#     --test tests/test_lint_recheck.py
#     --scenario "A recheck pulses the files on disk with their guard tests"
#     --scenario "A recheck that fails reports the digest"
#     --scenario "A sandbox that cannot run fails the recheck"
#     --scenario "A long failing output is cut to its digest"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 1 built 3 of 3 (2026-11-16, $0.09; 1 already satisfied). Review:
#   GREEN appended the whole pulse output to the error whenever the digest
#   did not contain it, which is exactly when the digest cut a long output;
#   rule R2 now says the error is the header and the digest only, and "A long
#   failing output is cut to its digest" was added and built with
#   --scenario.
#   Pass 2, the runner ([R3]):
#   ace tdd --feature features/lint_recheck.feature
#     --impl acezero/agents/iterative_tdd_runner.py
#     --test tests/test_lint_recheck.py
#     --scenario "The runner rechecks through its pod"
#     --scenario "A pod without recheck gives None"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 2 built 2 of 2 (2026-11-16, $0.04; 1 already satisfied). Review:
#   no hand changes.
#   Pass 3, ace tdd ([R4]-[R7]):
#   ace tdd --feature features/lint_recheck.feature
#     --impl acezero/cli/main.py
#     --test tests/test_lint_recheck.py
#     --scenario "Lint fixes the tests still pass with are kept"
#     --scenario "Lint fixes that fail the tests are reverted"
#     --scenario "No recheck when the fixes change nothing or the build failed"
#     --scenario "Reverted files keep their licence headers"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 3 built 4 of 4 (2026-11-16, $0.11; 2 already satisfied, the
#   licence one because the revert scenario's GREEN wrote the restamp).
#   Review: no hand changes. Pass 1's PhaseResult also copies
#   formatted_files, retrieved_bullet_ids and cognitive_trace through; left.
#
# What ace tdd reports as built must be what its tests ran against.
#
# Today (checked 2026-11-16 at an earlier commit): _build_feature in
# acezero/cli/main.py runs the build, stops the sandbox (handle.stop() in a
# finally), then calls _finish_build_files, which stamps licence headers,
# turns the test file's star import into explicit names and applies ruff's
# safe fixes (run_ruff(..., fix=True)) to the build's files. Nothing runs
# the tests on the result. On #118 step 2 (2026-11-15) ruff's F401 fix
# removed an unused re-export from acezero/cli/project_builder.py after the
# tests had passed; the build's own test and tests/test_project_builder.py
# then failed on disk, and ace tdd printed "Done".
#
# acezero/agents/python_language_pod.py, PythonLanguagePod:
#   [R1] recheck(spec) -> PhaseResult pulses spec.test_file and
#        spec.implementation_file as they are on disk, with the files a
#        GREEN pulse sends besides them: self._sibling_files(spec) and the
#        guard tests self._guard_tests(spec) (resolved and cached during the
#        build, so a recheck after a build adds no baseline pulse). Like
#        pre_build_check it makes no LLM call: the worker is not called and
#        token_usage() records nothing. It passes when that pulse passes.
#   [R2] When the pulse fails, it returns passed=False with error
#        "RECHECK_FAILED: <test file name> fails after the end-of-build
#        lint fixes" and, on the next line, failure_digest(result.output,
#        2000) (acezero.utils.pytest_digest), with the pulse's output as
#        output. The error is exactly those two parts: nothing else from the
#        pulse's output is appended, however long it is (the digest is what
#        keeps a long output short). When the pulse raises, error is "RECHECK_FAILED: could not
#        run the sandbox: <exception>".
#   [R8] The recheck pulse also sends each of spec.extra_target_files
#        (the build's --edit files) that exists, with its text on disk,
#        keyed by self._key, wherever it lives in the project; a target
#        under the source root is already in _sibling_files and is sent
#        once. _sibling_files and _package_files do not change.
#
# acezero/agents/iterative_tdd_runner.py, IterativeTDDRunner:
#   [R3] recheck(test_file, impl_file) -> PhaseResult | None calls the
#        pod's recheck once with PodSpec(feature_requirement="",
#        test_file=test_file, implementation_file=impl_file,
#        cycle_number=0, extra_target_files=self._extras_for(impl_file))
#        and returns its result. When the pod has no recheck method
#        (TypeScript, Go, simulation pods), it returns None. Found with
#        getattr(self._pod, "recheck", None), as run() finds
#        pre_build_check.
#
# acezero/cli/main.py, _build_feature:
#   [R4] _finish_build_files runs before the sandbox stops: move the
#        existing `lint = _finish_build_files(...)` call (and its comment)
#        into the try block, right after handle.build_from_feature, so the
#        finally's handle.stop() runs after it, however it ends. Just before
#        it, keep the text of each snapshot file:
#          built = {key: _read_or_none(path) for key, path in snapshot_files.items()}
#        and right after it, when result.success:
#          lint = _recheck_lint_fixes(config, handle, feature_path, snapshot_files, built, lint, before)
#   [R5] _recheck_lint_fixes(config, handle, feature_path, snapshot_files,
#        built, lint, before) -> list[dict] | None is a new function next to
#        _finish_build_files. The files it changed are the snapshot keys
#        whose _read_or_none text differs from built. When there are none,
#        it returns lint and runs nothing. Otherwise it calls
#        handle.runner.recheck(test_file, impl_file) once, positionally,
#        with the two paths of handle.file_paths_for(feature_path). When
#        the result is None or its passed is not exactly False, it returns
#        lint: the fixes stay.
#   [R6] When the recheck's passed is False, it writes each changed file's
#        built text back, so the code is what the tests passed with. The
#        licence headers stay: when config.license_header is not None, each
#        reverted file is then stamped again exactly as _finish_build_files
#        stamps it (from acezero.utils.license_header, should_stamp(key,
#        before.get(key), text, config.license_header) and, when True,
#        stamp(text, config.license_header)), so the only difference from
#        the tested text is the header comment. It prints
#          "  Lint fixes failed the build's tests; reverted <n> file(s): <keys>"
#        (<keys> the changed snapshot keys, sorted, joined by ", "), then
#        the recheck's error on the following lines, and returns the
#        findings run_ruff(config.project_root, key, text) (no fix) reports
#        for every snapshot file that exists, as
#        {"path", "line", "code", "message"} dicts in snapshot key order,
#        or None when run_ruff returns None (read after the stamping).
#   [R7] The build's result is unchanged by a revert: the build snapshot's
#        "after" texts and the run record's "lint" are written after it, so
#        they hold the reverted files and the returned findings, and ace tdd
#        prints "Done" and exits 0 when the build passed.
#   [R9] When the build failed (result.success is not True), the lint
#        step applies no fixes: _finish_build_files takes a keyword-only
#        fix: bool = True and passes it to run_ruff as fix=; _build_feature
#        calls it with fix=bool(result.success). The build's files then keep
#        the text the build wrote, apart from the licence stamp and the test
#        file's explicit-imports rewrite, which run as before. The findings
#        are still printed ("  Lint: <n> finding(s) left" and one line each)
#        and written to the run record's "lint". A passed build is unchanged:
#        fixes, then the R5 recheck.
#
# A licence header is set in a test project with
#   (project / ".ace").mkdir(); (project / ".ace" / "config.yaml").write_text('license_header:\n  - "# A"\n')
# and stamping only touches a file the build created (before is None), so
# the build's new tests/test_widget.py is stamped and src/widget.py is not.
#
# Not in scope: rechecking TypeScript, Go or simulation builds; keeping the
# fixes that pass and reverting only the ones that fail (it is all or
# none); the MCP build_feature tool.
#
# Testing strategy: for [R1]-[R2], PythonLanguagePod with a MagicMock()
# worker and a MagicMock() orchestrator whose pulse returns a chosen
# PhaseResult (or raises), package_layout=True with src/ and tests/
# directories as tests/test_pre_build_check.py's
# test_pre_build_test_file_pulse_excludes_passing_guard_test builds them,
# and assert the worker's mock_calls == [] and token_usage() == []. For
# rule R3, an IterativeTDDRunner(pod, planner=MagicMock()) with a MagicMock()
# pod, and for "no recheck" a pod double class that defines no recheck.
# For [R4]-[R7], copy the `project` fixture, `_stub_handle` and `_tdd` from
# tests/test_cli_main_snapshot.py into tests/test_lint_recheck.py, and
# set handle.runner.recheck.return_value to a PhaseResult. Give the copied
# _stub_handle a scenario_outcomes parameter (default None, as today) and
# pass {"S": True} where a scenario reads the run record: _build_feature
# writes the run record only when scenario_outcomes is a dict. tests/conftest.py
# turns ruff off for every test, so patch the lint step's ruff with
#   monkeypatch.setattr("acezero.utils.ruff_runner.run_ruff", fake)
# where fake(root, rel_path, code, *, fix=False) returns
# ([], code.replace("import os\n", "")) when fix, and otherwise
# ([{"line": 1, "code": "F401", "message": "`os` imported but unused", "fixable": True}], code)
# when "import os\n" is in code and ([], code) when it is not.
# _finish_build_files imports run_ruff inside the function, so the patch
# reaches it. Run the command only through the copied _tdd(project,
# handle); never construct argparse.Namespace or call cmd_tdd directly, and
# never build a real pod, orchestrator or sandbox in a CLI test.

Feature: ace tdd's end-of-build lint fixes are tested before they are kept
  As someone running ace tdd
  I want the build's tests rerun on the files the lint fixes changed
  So that what ace tdd reports as built is what its tests passed with

  @rule-R1
  Scenario: A recheck pulses the files on disk with their guard tests
    Given src/add.py holding "VALUE = 1\n", tests/test_add.py holding a passing test, and tests/test_guard.py importing VALUE from src.add, in a package-layout project
    And an orchestrator whose every pulse passes
    When recheck runs for tests/test_add.py and src/add.py
    Then it passes
    And its last pulse sends exactly src/__init__.py, tests/test_add.py, src/add.py and tests/test_guard.py with their texts on disk
    And no model is called and no usage is recorded

  @rule-R2
  Scenario: A recheck that fails reports the digest
    Given an existing tests/test_add.py and src/add.py, with no other test file
    And an orchestrator whose pulse fails with output holding "FAILED test_add.py::test_add - AttributeError: module 'src.add' has no attribute 'VALUE'"
    When recheck runs
    Then it fails with an error starting "RECHECK_FAILED: test_add.py fails after the end-of-build lint fixes\n"
    And the error contains "has no attribute 'VALUE'"

  @rule-R2
  Scenario: A long failing output is cut to its digest
    Given an existing tests/test_add.py and src/add.py, with no other test file
    And an orchestrator whose pulse fails with an output of 300 lines "E   filler line <i>" followed by "FAILED test_add.py::test_add - AssertionError"
    When recheck runs
    Then its error is exactly "RECHECK_FAILED: test_add.py fails after the end-of-build lint fixes\n" + failure_digest(that output, 2000)
    And the error is shorter than 2200 characters
    And its output is that whole output

  @rule-R2
  Scenario: A sandbox that cannot run fails the recheck
    Given an existing tests/test_add.py and src/add.py, and an orchestrator whose pulse raises RuntimeError("podman: image not found")
    When recheck runs
    Then it fails with error exactly "RECHECK_FAILED: could not run the sandbox: podman: image not found"

  @rule-R3
  Scenario: The runner rechecks through its pod
    Given an IterativeTDDRunner whose MagicMock pod's recheck returns PhaseResult(passed=True, output="ok")
    And an existing implementation file, with extra_target_files [an --edit file]
    When runner.recheck(test_file, impl_file) runs
    Then it returns that PhaseResult
    And the pod's recheck was called once with a PodSpec of feature_requirement "", that test_file and implementation_file, cycle_number 0 and extra_target_files [the --edit file]

  @rule-R3
  Scenario: A pod without recheck gives None
    Given an IterativeTDDRunner whose pod is an object with no recheck attribute
    When runner.recheck(test_file, impl_file) runs
    Then it returns None

  @rule-R4 @rule-R5 @rule-R7
  Scenario: Lint fixes the tests still pass with are kept
    Given a build that writes src/widget.py as "import os\nx = 2\n" and succeeds
    And the lint step's ruff removes "import os\n"
    And handle.runner.recheck returns PhaseResult(passed=True, output="1 passed")
    When ace tdd runs the build
    Then it exits 0 and src/widget.py is "x = 2\n"
    And handle.runner.recheck was called once with (project / "tests" / "test_widget.py", project / "src" / "widget.py")
    And handle.runner.recheck was called before handle.stop

  @rule-R5 @rule-R6 @rule-R7
  Scenario: Lint fixes that fail the tests are reverted
    Given a build that writes src/widget.py as "import os\nx = 2\n" and succeeds with scenario_outcomes {"S": True}
    And the lint step's ruff removes "import os\n"
    And handle.runner.recheck returns PhaseResult(passed=False, output="", error="RECHECK_FAILED: test_widget.py fails after the end-of-build lint fixes\nE   NameError: name 'os' is not defined")
    When ace tdd runs the build
    Then it exits 0 and src/widget.py is "import os\nx = 2\n"
    And it printed "  Lint fixes failed the build's tests; reverted 1 file(s): src/widget.py" and then "NameError: name 'os' is not defined"
    And the build snapshot's "after" for src/widget.py is "import os\nx = 2\n"
    And the run record's "lint" is [{"path": "src/widget.py", "line": 1, "code": "F401", "message": "`os` imported but unused"}]

  @rule-R5
  Scenario: No recheck when the fixes change nothing
    Given a build that writes src/widget.py as "x = 2\n" and succeeds, with the lint step's ruff patched
    When ace tdd runs the build
    Then handle.runner.recheck was not called

  @rule-R9
  Scenario: A failed build's lint findings are reported but not fixed
    Given a build that writes src/widget.py as "import os\nx = 2\n" and fails with scenario_outcomes {"S": False}
    And the lint step's ruff removes "import os\n" when fix is true
    When ace tdd runs the build
    Then it exits 1 and src/widget.py is "import os\nx = 2\n"
    And handle.runner.recheck was not called
    And it printed "  Lint: 1 finding(s) left"
    And the run record's "lint" is [{"path": "src/widget.py", "line": 1, "code": "F401", "message": "`os` imported but unused"}]

  @rule-R6
  Scenario: Reverted files keep their licence headers
    Given a project whose .ace/config.yaml sets license_header ["# A"]
    And a build that creates tests/test_widget.py as "def test_x(): pass\n", writes src/widget.py as "import os\nx = 2\n" and succeeds
    And the lint step's ruff removes "import os\n"
    And handle.runner.recheck returns PhaseResult(passed=False, output="", error="RECHECK_FAILED: test_widget.py fails after the end-of-build lint fixes")
    When ace tdd runs the build
    Then it printed "  Lint fixes failed the build's tests; reverted 2 file(s): src/widget.py, tests/test_widget.py"
    And src/widget.py is "import os\nx = 2\n"
    And tests/test_widget.py is "# A\n\ndef test_x(): pass\n"

  @rule-R8
  Scenario: A recheck sends the build's other target files
    Given a package-layout project with src/__init__.py "", src/export.py "VALUE = 1\n", scripts/boundary.py "LIMIT = 2\n" and a passing tests/test_export.py
    And an orchestrator whose every pulse passes
    When recheck runs for tests/test_export.py and src/export.py with extra_target_files [scripts/boundary.py]
    Then its last pulse sends exactly {"src/__init__.py": "", "src/export.py": "VALUE = 1\n", "scripts/boundary.py": "LIMIT = 2\n", "tests/test_export.py": <its text>}
