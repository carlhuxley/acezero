# Built via:
#   ace tdd --feature features/build_paths.feature \
#           --impl acezero/utils/build_paths.py \
#           --edit acezero/cli/main.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# Which test file a build writes. Today (checked 2026-10-31) it is always
# <test dir>/test_<feature stem>.py (acezero/cli/factory.py, build_from_feature
# and file_paths_for), even when --impl names the module. So
# `ace tdd --feature features/api_idempotency.feature --impl
# src/idempotency.py` wrote tests/test_api_idempotency.py, and a hand fix in
# sample-backend renamed it to tests/test_idempotency.py, the
# name its spec gives. The implementation file already follows --impl; the
# test file should follow the module too, without moving the tests of any
# feature already built.
#
# 1. Pure function (acezero/utils/build_paths.py, stdlib only)
#    test_file_for(test_dir, feature_path, impl_file=None, *,
#                  test_file=None, exists=None, built_before=False) -> Path
#      test_dir, feature_path, impl_file and test_file are Paths; exists is
#      a callable Path -> bool, defaulting to Path.exists. The first rule
#      that applies wins:
#        1. test_file is given (`ace tdd --test`): test_file.
#        2. test_dir / f"test_{feature stem}.py" exists: that file. A
#           feature built before keeps its tests (reruns, --scenario,
#           --skip-passed).
#        3. impl_file is given and either built_before is true or
#           test_dir / f"test_{impl stem}.py" does not exist: that file. A
#           new module's tests are named after it, and a feature built
#           before whose tests are under the module's name keeps them
#           (part 4).
#        4. Otherwise test_dir / f"test_{feature stem}.py". This covers no
#           --impl, and an --impl into a module whose own test file exists:
#           a second feature of an existing module (worker_daemon_main into
#           src/worker_daemon.py) keeps its own test file rather than
#           rewriting the module's.
#      exists is called only with the two candidate paths above, at most
#      once each, and never when test_file is given; with built_before
#      true it is never called with the module's test file.
#
# 2. CLI (acezero/cli/main.py): `ace tdd --test FILE`, beside --impl: "Write
#    the tests to this file instead of the default (see
#    features/build_paths.feature). Relative paths resolve against
#    --project." cmd_tdd resolves it like --impl (absolute kept, else
#    project_root / FILE) into config.test_file. Without --test,
#    config.test_file stays None.
#
# Prerequisite, by hand before the build: ProjectConfig (acezero/cli/config.py)
# gains test_file: Path | None = None, beside impl_file.
#
# Hand-written after the build (glue; acezero.cli.factory cannot be imported in
# ACE's sandbox):
#   - factory.py: build_from_feature and file_paths_for both take the test
#     file from test_file_for(self.test_dir, feature_path, self.impl_file,
#     test_file=self.test_file), so the build, the snapshot
#     (features/commit_delta.feature) and the printed plan agree.
#   - cmd_tdd (part 3), after resolving --impl: when config.impl_file
#     does not exist and --new-module is not given, it prints
#     impl_refusal(config.impl_file, sorted(config.src_dir.rglob("*.py")),
#     project_root) to stderr and returns 1 before build_agent is called,
#     when that is not None. An --impl that exists is never checked.
#   - `ace tdd --new-module` (store_true): "Create --impl even though a
#     module with the same file name exists elsewhere under the source
#     directory".
#   - Tests for this glue, and for `ace tdd --test` (part 2):
#     tests/test_build_paths_wiring.py, by hand. Part 2's CLI scenarios
#     were moved out of the Gherkin below with them (2026-11-01):
#       --test tests/test_y.py gives config.test_file
#       <project>/tests/test_y.py; --test /abs/tests/test_y.py gives
#       /abs/tests/test_y.py; without --test it is None.
#     Then a new --impl with a namesake returns 1, build_agent never
#     called, stderr exactly impl_refusal's line plus a newline; with
#     --new-module, an existing --impl, or no namesake, it builds.
#
# 3. A new --impl that already exists elsewhere (added 2026-11-01)
#    Real failure: curation_directive build 3 ran with
#    --impl src/learn/curation_directive.py, a wrong path for
#    acezero/utils/curation_directive.py. --impl takes a new file as a new
#    module, so ACE wrote a 171-line duplicate in src/learn/, and the pod's
#    _ensure_test_import put `from src.learn.curation_directive import *`
#    at the top of the test file. Both were removed by hand.
#    - Pure functions (acezero/utils/build_paths.py):
#      namesakes(impl_file, module_files) -> list[Path]
#        The paths in module_files (any iterable of Paths) whose .name
#        equals impl_file.name, other than impl_file itself, sorted.
#      impl_refusal(impl_file, module_files, project_root) -> str | None
#        None when namesakes(impl_file, module_files) is []. Otherwise
#        exactly this one line (no trailing newline):
#          "error: --impl src/learn/curation_directive.py does not exist,
#           but a module of that name does: acezero/utils/curation_directive.py;
#           pass that path, or add --new-module to create it anyway"
#        Each path is shown relative to project_root as POSIX, or as its
#        own as_posix() when it is not under project_root; several
#        namesakes, in namesakes' order, are joined with ", ".
#    - Hand-written after the build (glue, below): cmd_tdd and
#      --new-module.
#    Revised 2026-11-01 after the first part 3 build: its CLI scenarios
#    needed a stubbed acezero.cli.factory.build_agent, and acezero.cli.factory
#    cannot be imported in ACE's sandbox (scipy), so every GREEN failed on
#    the existing --test CLI tests in tests/test_build_paths.py too (11/11
#    cycles TEST_FAILED or PATCH_APPLY_FAILED). Those tests moved to
#    tests/test_build_paths_wiring.py.
#
# 4. A feature built before keeps tests named after its module (added
#    2026-11-02)
#    Real failure (latent): state_tracer's tests are in
#    tests/test_state_checkpoints.py, named after its --impl module
#    (moved there by hand in an earlier commit). On its next build rule 3 skipped
#    that file, since it exists, and rule 4 chose a new
#    tests/test_state_tracer.py, so a rebuild would start a second test
#    file and never run the first. The run snapshot cannot say which file
#    is the test: it still names tests/test_state_tracer.py, ACE's name
#    before the move. Rule 3 skips an existing module test file only so a
#    new feature never takes over another feature's tests; for a feature
#    built before (rule 2 found no test_<feature stem>.py), the module's
#    test file holds its own tests.
#    - built_before (keyword, default False): the feature has a run
#      record. With it, rule 3 applies whenever impl_file is given.
#    - Hand-written glue: TDDRunHandle passes built_before =
#      (project_root / ".ace" / "runs" / f"{feature stem}.json").exists(),
#      the path cmd_tdd's _run_record_path gives; False when project_root
#      is None. Both build_from_feature and file_paths_for pass it.
#      Tests: tests/test_build_paths_wiring.py.
#
# Not here:
# - Reading the test file's name from the spec's prose ("Testing strategy:
#   tests/test_x.py ..."): specs name many test files for many reasons.
# - IterativeTDDRunner.run_from_feature, which ignores --impl as well; ace
#   tdd does not call it.
# - project_builder and other languages' pods.
#
# Testing strategy:
# - tests/test_build_paths.py holds the pure-function scenarios and
#   imports only acezero.utils.build_paths, with one plain from-import. It
#   must never import or patch acezero.cli.main or acezero.cli.factory: ACE's
#   sandbox runs the whole file every GREEN, and acezero.cli.factory cannot be
#   imported there. The CLI scenarios (part 2's --test) are tested by hand
#   in tests/test_build_paths_wiring.py.
# - Pass exists as a set-backed fake (lambda p: p in present) recording its
#   calls; no real files except in the CLI scenarios, which use tmp_path.
# - Every row of an outline is its own test or parametrize case. Assert
#   exact Paths.
#
# Import as:
#   from acezero.utils.build_paths import impl_refusal, namesakes, test_file_for

Feature: The test file follows the module it tests
  As a person running ace tdd --impl
  I want a new module's tests written to test_<module>.py
  So that I do not rename ACE's test file by hand, and tests of features already built stay where they are

  Scenario Outline: The first rule that applies chooses the test file
    Given test_dir "tests", feature "features/api_idempotency.feature" and impl <impl>
    And the files present are <present>
    When test_file_for is called <with>
    Then the result is "<result>"

    Examples:
      | impl                  | present                                                   | with                              | result                          |
      | "src/idempotency.py"  | none                                                      | with test_file "tests/test_x.py"  | tests/test_x.py                 |
      | "src/idempotency.py"  | none                                                      | without test_file                 | tests/test_idempotency.py       |
      | "src/idempotency.py"  | "tests/test_api_idempotency.py"                           | without test_file                 | tests/test_api_idempotency.py   |
      | "src/idempotency.py"  | "tests/test_idempotency.py"                               | without test_file                 | tests/test_api_idempotency.py   |
      | "src/idempotency.py"  | "tests/test_idempotency.py" and "tests/test_api_idempotency.py" | without test_file           | tests/test_api_idempotency.py   |
      | None                  | none                                                      | without test_file                 | tests/test_api_idempotency.py   |
      | "src/api_idempotency.py" | none                                                   | without test_file                 | tests/test_api_idempotency.py   |

  Scenario: An explicit test file never looks at the disk
    When test_file_for(Path("tests"), Path("features/w.feature"), Path("src/m.py"), test_file=Path("tests/test_y.py"), exists=<recording fake>) is called
    Then the result is Path("tests/test_y.py") and the fake was never called

  Scenario: Each candidate is checked at most once
    Given no files are present
    When test_file_for(Path("tests"), Path("features/api_idempotency.feature"), Path("src/idempotency.py"), exists=<recording fake>) is called
    Then the fake was called with Path("tests/test_api_idempotency.py") and then Path("tests/test_idempotency.py"), once each

  Scenario: exists defaults to the real file system
    Given a tmp_path test directory holding test_w.py
    When test_file_for(tmp_path, Path("features/w.feature"), Path("src/m.py")) is called
    Then the result is tmp_path / "test_w.py"

  Scenario Outline: A feature built before keeps the tests named after its module
    When test_file_for is called with test_dir "tests", feature "features/state_tracer.feature", impl <impl>, built_before <built_before> and existing files <present>
    Then the result is <result>
    And exists was called with exactly <checked>

    Examples:
      | impl                             | built_before | present                                                         | result                               | checked |
      | "acezero/utils/state_checkpoints.py" | True         | ["tests/test_state_checkpoints.py"]                             | "tests/test_state_checkpoints.py"    | ["tests/test_state_tracer.py"] |
      | "acezero/utils/state_checkpoints.py" | False        | ["tests/test_state_checkpoints.py"]                             | "tests/test_state_tracer.py"         | ["tests/test_state_tracer.py", "tests/test_state_checkpoints.py"] |
      | "acezero/utils/state_checkpoints.py" | True         | ["tests/test_state_tracer.py", "tests/test_state_checkpoints.py"] | "tests/test_state_tracer.py"       | ["tests/test_state_tracer.py"] |
      | "acezero/utils/state_checkpoints.py" | True         | []                                                              | "tests/test_state_checkpoints.py"    | ["tests/test_state_tracer.py"] |
      | None                             | True         | ["tests/test_state_checkpoints.py"]                             | "tests/test_state_tracer.py"         | ["tests/test_state_tracer.py"] |

  Scenario: built_before defaults to False
    When test_file_for is called with test_dir "tests", feature "features/state_tracer.feature", impl "acezero/utils/state_checkpoints.py" and existing files ["tests/test_state_checkpoints.py"], without built_before
    Then the result is "tests/test_state_tracer.py"

  Scenario Outline: A new module's namesakes elsewhere are found
    When namesakes is called with <impl> and <module_files>
    Then the result is <result>

    Examples:
      | impl                              | module_files                                                                  | result |
      | "src/learn/curation_directive.py" | ["acezero/utils/curation_directive.py", "src/learn/other.py"]                     | ["acezero/utils/curation_directive.py"] |
      | "src/learn/curation_directive.py" | ["src/learn/curation_directive.py", "src/learn/other.py"]                     | [] |
      | "src/learn/curation_directive.py" | []                                                                            | [] |
      | "src/x.py"                        | ["src/b/x.py", "src/a/x.py", "src/a/y.py"]                                    | ["src/a/x.py", "src/b/x.py"] |

  Scenario Outline: The refusal names every namesake, relative to the project
    When impl_refusal is called with <impl>, <module_files> and project_root "/p"
    Then the result is <result>

    Examples:
      | impl                                | module_files                                                       | result |
      | "/p/src/learn/curation_directive.py" | ["/p/src/utils/curation_directive.py", "/p/src/learn/other.py"]   | "error: --impl src/learn/curation_directive.py does not exist, but a module of that name does: acezero/utils/curation_directive.py; pass that path, or add --new-module to create it anyway" |
      | "/p/src/x.py"                       | ["/p/src/b/x.py", "/p/src/a/x.py"]                                 | "error: --impl src/x.py does not exist, but a module of that name does: src/a/x.py, src/b/x.py; pass that path, or add --new-module to create it anyway" |
      | "/elsewhere/x.py"                   | ["/p/src/x.py"]                                                    | "error: --impl /elsewhere/x.py does not exist, but a module of that name does: src/x.py; pass that path, or add --new-module to create it anyway" |
      | "/p/src/learn/curation_directive.py" | ["/p/src/utils/other.py"]                                         | None |
      | "/p/src/learn/curation_directive.py" | []                                                                | None |
