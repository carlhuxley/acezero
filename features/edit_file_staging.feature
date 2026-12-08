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
#   [R3] _sibling_files and _package_files do not change for this, and a
#        build with no --edit files pulses exactly the files it pulses today.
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

#
# ---------------------------------------------------------------------------
# Part 2 (spec 2026-12-08): a package the project builds on is staged too.
# Build only its scenarios with:
#   ace tdd --feature features/edit_file_staging.feature
#     --impl acezero/agents/python_language_pod.py
#     --test tests/test_source_package_staging.py
#     --scenario "Source packages are staged under their own names"
#     --scenario "A project file wins over a source package file with the same key"
#     --scenario "A flat layout ignores source packages"
#     --model openrouter/openai/gpt-6-luna-pro
#
# Today (checked 2026-12-08): in a package layout _package_files stages
# every .py under the source root (src_dir) plus tests/conftest.py and
# tests/__init__.py, and nothing else. A project whose code imports a
# package installed from elsewhere (a separate repository, installed
# editable) can't import it in the sandbox: the image has only the
# harness packages and whatever sandbox_packages pip-installs from PyPI,
# and a package that isn't on PyPI (or whose PyPI name is someone else's)
# can't come that way. Seen 2026-12-08: every cycle of a build failed
# RED and GREEN with "ModuleNotFoundError" for the package the project's
# modules import.
#
#   [R4] PythonLanguagePod takes a keyword source_packages: Iterable[Path]
#        = (), package directories (each holds an __init__.py). In a
#        package layout _package_files also stages every .py under each,
#        keyed f"{package_dir.name}/{path relative to package_dir, POSIX}",
#        skipping __pycache__ and attempts directories as the source tree
#        does, and leaving out keys in exclude. Where a source package key
#        is also a key of the project's own files, the project's file is
#        the one staged.
#   [R5] In a flat layout source_packages is ignored: _sibling_files
#        pulses what it pulses today.
#
# Glue, by hand after the build:
#   - acezero/cli/config.py: ProjectConfig.sandbox_source_packages:
#     list[str] (default []), read from .ace/config.yaml's
#     `sandbox_source_packages:` with _str_list; a non-empty list with
#     sandbox_layout other than "package" raises ValueError("
#     sandbox_source_packages needs sandbox_layout: package").
#   - acezero/cli/factory.py: each name resolves with
#     importlib.util.find_spec(name) to Path(spec.submodule_search_
#     locations[0]); a name that isn't an importable package raises
#     ValueError(f"sandbox_source_packages: {name!r} is not an installed
#     package"). The paths go to PythonLanguagePod(source_packages=...).
#   Hand-written tests in tests/test_cli_config.py and
#   tests/test_source_package_staging.py.
#
# Not here: non-.py files of a source package; staging source packages in
# a flat layout; add_missing_imports, which sees source package modules
# like any other staged file (as it did when such a package was part of
# the source tree).
#
# Testing strategy for part 2: tests/test_source_package_staging.py, as
# part 1: a package-layout project under tmp_path (src/__init__.py "",
# src/export.py "VALUE = 1\n", tests/test_export.py passing on disk), a
# MagicMock() worker whose generate_refactor returns the implementation
# unchanged, use_patch_mode=False, and a MagicMock() orchestrator whose
# pulse returns PhaseResult(passed=True, output="1 passed"). A source
# package tmp_path / "site" / "corepkg" holds __init__.py "", util.py
# "X = 1\n", sub/deep.py "Y = 2\n", __pycache__/junk.py "" and
# attempts/old.py "". The spec is for tests/test_export.py and
# src/export.py with no extra_target_files; run_refactor runs; assert on
# orchestrator.pulse.call_args_list[-1].args[0]. No real sandbox.

Feature: A build's sandbox runs include its --edit files
  As someone running ace tdd with --edit files outside the source root
  I want RED and REFACTOR to run with those files, and the packages the project builds on, present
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

  @rule-R4
  Scenario: Source packages are staged under their own names
    Given the package-layout project and the source package tmp_path / "site" / "corepkg"
    And a pod built with package_layout=True and source_packages=[tmp_path / "site" / "corepkg"]
    When run_refactor runs and the worker returns the implementation unchanged
    Then the pulse sends exactly src/__init__.py, src/export.py, tests/test_export.py, corepkg/__init__.py, corepkg/util.py and corepkg/sub/deep.py
    And "corepkg/util.py" is sent with "X = 1\n" and "corepkg/sub/deep.py" with "Y = 2\n"

  @rule-R4
  Scenario: A project file wins over a source package file with the same key
    Given the package-layout project and a source package tmp_path / "site" / "src" holding __init__.py "" and export.py "VALUE = 99\n"
    And a pod built with package_layout=True and source_packages=[tmp_path / "site" / "src"]
    When run_refactor runs and the worker returns the implementation unchanged
    Then the pulse sends "src/export.py" with "VALUE = 1\n"

  @rule-R5
  Scenario: A flat layout ignores source packages
    Given the package-layout project and the source package tmp_path / "site" / "corepkg"
    And a pod built with package_layout=False and source_packages=[tmp_path / "site" / "corepkg"]
    When run_refactor runs and the worker returns the implementation unchanged
    Then no pulsed key starts with "corepkg/" and no pulsed key is "util.py" or "deep.py"
