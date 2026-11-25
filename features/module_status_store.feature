# Issue #118, step 2 of splitting acezero/cli/project_builder.py (see
# the project builder's behaviour spec, rule "Resume and
# persisted module status"). Build in two passes:
#   Pass 1, the new module ([R1]-[R4]):
#   ace tdd --feature features/module_status_store.feature
#     --impl acezero/cli/module_status_store.py
#     --test tests/test_module_status_store.py
#     --scenario "Statuses saved are loaded back"
#     --scenario "A missing or unreadable status file loads as empty"
#     --scenario "The file is sorted, indented JSON in a new .ace directory"
#     --scenario "A failed save logs a warning and does not raise"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 1 built 4 of 4 (2026-11-15, $0.045). Review, by hand: type hints,
#   the docstring, a module-level logger.
#   Pass 2, project_builder.py uses it ([R5]):
#   ace tdd --feature features/module_status_store.feature
#     --impl acezero/cli/project_builder.py
#     --test tests/test_module_status_store_wiring.py
#     --scenario "project_builder uses the status store"
#     --model openrouter/openai/gpt-6-luna-pro
#   Pass 2 failed 3 runs of 3 (2026-11-15, $0.08): the patcher could not
#   apply a deletion (#120, fixed an earlier commit). The fourth run (unchanged spec)
#   built 1 of 1 ($0.02), but ace tdd's closing `ruff --fix` then removed
#   the unused MODULE_STATUS_RELPATH from the import after the tests had
#   passed, which broke the wiring test and tests/test_project_builder.py
#   (#121). By hand: [R5] now drops the re-export, the wiring test and
#   test_project_builder.py follow it, the import is one line again, and
#   the blank lines GREEN left at the end of the file are gone.
#
# The record of which modules last built or failed, kept in the target
# project so `ace project --resume` can tell a module that passed from one
# that only left files behind (issue #52), moves to its own module.
#
# Today (checked 2026-11-15 at an earlier commit): acezero/cli/project_builder.py
# defines MODULE_STATUS_RELPATH = Path(".ace") / "module_status.json" and
# two private functions at its end:
#   def _load_module_status(project_root: Path) -> dict[str, str]:
#       path = project_root / MODULE_STATUS_RELPATH
#       try:
#           return json.loads(path.read_text())
#       except (OSError, json.JSONDecodeError):
#           return {}
#   def _save_module_status(project_root: Path, status: dict[str, str]) -> None:
#       path = project_root / MODULE_STATUS_RELPATH
#       try:
#           path.parent.mkdir(parents=True, exist_ok=True)
#           path.write_text(json.dumps(status, indent=2, sort_keys=True))
#       except OSError:
#           logger.warning("ProjectBuilder: failed to persist module status", exc_info=True)
# ProjectBuilder.build calls _load_module_status once and
# _save_module_status after each built or failed module.
# tests/test_project_builder.py imports MODULE_STATUS_RELPATH from
# project_builder. One gap: a file holding valid JSON that is not an
# object (for example [1, 2]) is returned as is, and build() then fails on
# .get; [R2] makes it load as empty.
#
# acezero/cli/module_status_store.py (new), stdlib only (json, logging,
# pathlib), with exactly these public names:
#   MODULE_STATUS_RELPATH: Path
#   load_module_status(project_root: Path) -> dict[str, str]
#   save_module_status(project_root: Path, status: dict[str, str]) -> None
# Tests use pytest's tmp_path as project_root and caplog for the warning.
# To make a save fail, create a plain file named ".ace" in tmp_path, so the
# directory cannot be made.
#
# Pass 2: acezero/cli/project_builder.py deletes its own
# MODULE_STATUS_RELPATH, _load_module_status and _save_module_status,
# imports with this exact line, and calls the two functions where it
# called the private ones:
#   from acezero.cli.module_status_store import load_module_status, save_module_status
# project_builder no longer has MODULE_STATUS_RELPATH: it does not use it,
# and ace tdd's closing `ruff --fix` removes an unused re-export (#121).
# tests/test_project_builder.py imports it from module_status_store.
# Pass 2's first two runs (2026-11-15) failed: one patch replaced the
# imports and calls but left both private functions at the end of the
# file, and four patches left a syntax error at the comment above the
# constant. The edit is exactly these six changes, each a small patch of
# its own, and nothing else in the file changes:
#   1. After the line
#        from acezero.audit.schemas import AuditEventType
#      add the import line above (one line; it sorts before
#      `from acezero.cli.project_results import ...`).
#      (The first three runs imported MODULE_STATUS_RELPATH too; see below.)
#   2. Delete these four lines near the top, after
#      `logger = logging.getLogger(__name__)`, and one of the two blank
#      lines that follow them:
#        # Per-module pass/fail record, persisted in the target project so `--resume`
#        # can tell a module that actually passed from one that merely left files on
#        # disk after failing (issue #52). Relative to project_root.
#        MODULE_STATUS_RELPATH = Path(".ace") / "module_status.json"
#   3. In ProjectBuilder.build, the line
#        module_status = _load_module_status(project_root)
#      becomes
#        module_status = load_module_status(project_root)
#   4. In ProjectBuilder.build, the line
#        _save_module_status(project_root, module_status)
#      becomes
#        save_module_status(project_root, module_status)
#   5. At the end of the file, after `def _safe_read`, delete the two
#      functions `def _load_module_status(project_root: Path) -> dict[str, str]:`
#      and `def _save_module_status(project_root: Path, status: dict[str, str]) -> None:`
#      with their bodies, so the file ends with _safe_read.
#   6. Delete the line `import json` near the top: nothing else in the file
#      uses json once those two functions are gone.
#
# Rules:
#   [R1] MODULE_STATUS_RELPATH == Path(".ace") / "module_status.json".
#        save_module_status writes the mapping to
#        project_root / MODULE_STATUS_RELPATH, and load_module_status reads
#        it back as an equal dict.
#   [R2] load_module_status returns {} when the file is missing, cannot be
#        read, is not valid JSON, or holds JSON that is not an object. It
#        never raises.
#   [R3] save_module_status creates project_root / ".ace" (and its parents)
#        when missing, and writes exactly
#        json.dumps(status, indent=2, sort_keys=True), replacing any
#        earlier content.
#   [R4] When the directory cannot be made or the file cannot be written
#        (an OSError), save_module_status does not raise; it logs one
#        WARNING record on the logger "acezero.cli.module_status_store"
#        whose message contains "failed to persist module status", with the
#        exception attached (exc_info).
#   [R5] acezero/cli/project_builder.py imports load_module_status and
#        save_module_status from acezero.cli.module_status_store and has no
#        _load_module_status, _save_module_status or MODULE_STATUS_RELPATH.

Feature: The resume status of ace project in its own module
  As ProjectBuilder resuming a build
  I want the per-module build status stored and read by a small module of its own
  So that ProjectBuilder can be split and a damaged status file never breaks a build

  @rule-R1
  Scenario: Statuses saved are loaded back
    Given a project root with no .ace directory
    When save_module_status(project_root, {"db": "built", "api": "failed"}) runs
    Then project_root / ".ace" / "module_status.json" exists
    And MODULE_STATUS_RELPATH == Path(".ace") / "module_status.json"
    And load_module_status(project_root) == {"api": "failed", "db": "built"}

  @rule-R2
  Scenario: A missing or unreadable status file loads as empty
    Given a project root with no status file
    Then load_module_status(project_root) == {}
    And with the status file holding "{not json", load_module_status(project_root) == {}
    And with the status file holding "[1, 2]", load_module_status(project_root) == {}
    And with the status file holding "\"built\"", load_module_status(project_root) == {}
    And with project_root / ".ace" / "module_status.json" being a directory, load_module_status(project_root) == {}

  @rule-R3
  Scenario: The file is sorted, indented JSON in a new .ace directory
    Given a project root with no .ace directory
    When save_module_status(project_root, {"web": "built", "core": "failed"}) runs
    Then the file's text is exactly "{\n  \"core\": \"failed\",\n  \"web\": \"built\"\n}"
    And after save_module_status(project_root, {"core": "built"}) the file's text is exactly "{\n  \"core\": \"built\"\n}"

  @rule-R4
  Scenario: A failed save logs a warning and does not raise
    Given a project root holding a plain file named ".ace"
    When save_module_status(project_root, {"db": "built"}) runs
    Then it returns None without raising
    And caplog has exactly one WARNING record from logger "acezero.cli.module_status_store"
    And that record's message contains "failed to persist module status"
    And that record's exc_info is set

  @rule-R5
  Scenario: project_builder uses the status store
    Given acezero.cli.project_builder and acezero.cli.module_status_store are imported
    Then project_builder has no attribute MODULE_STATUS_RELPATH, _load_module_status or _save_module_status
    And the source of acezero/cli/project_builder.py contains "from acezero.cli.module_status_store import load_module_status, save_module_status"
    And the source of acezero/cli/project_builder.py contains "load_module_status(project_root)" and "save_module_status(project_root, module_status)"
    And the source of acezero/cli/project_builder.py contains no line starting with "MODULE_STATUS_RELPATH ="
