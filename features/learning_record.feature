# Built via:
#   ace tdd --feature features/learning_record.feature \
#           --impl acezero/utils/learning_record.py \
#           --edit acezero/cli/main.py
#
# Where a project's learning record lives. `ace learn-from-commit` writes
# packages to <project>/.ace/ingest/, and a project's directives and their
# receipts live in <project>/.ace/directives/ (features/commit_delta.feature,
# features/curation_directive.feature part 3). A project whose record must
# stay out of its own history can keep it only in a gitignored folder of one
# checkout, where a fresh clone or `git clean` loses it, apart from the
# playbooks in ACE_HOME. The new .ace/config.yaml key `learning_record: home`
# moves the record to ACE_HOME/learning/<playbook_id>/. The default,
# `project`, keeps today's behaviour exactly.
#
# Prerequisite, by hand before the build (tests/test_cli_config.py):
# ProjectConfig (acezero/cli/config.py) has learning_record: str = "project",
# read from .ace/config.yaml; any value other than "project" or "home" makes
# ProjectConfig.load raise
#   ValueError("learning_record must be one of ('project', 'home'), got 'away'")
# (the repr of the value given in place of 'away').
#
# 1. Pure module (acezero/utils/learning_record.py). Imports only pathlib
#    and `from acezero.config.paths import ace_home`.
#    MODES = ("project", "home"); KINDS = ("ingest", "directives").
#
#    record_dir(project_root, kind, *, mode="project", playbook_id="",
#               home=None) -> Path
#      The folder of one kind of record. Creates nothing.
#
#    resolve_directive(path, project_root, *, mode="project",
#                      playbook_id="", home=None) -> Path
#      Where `ace apply-directive PATH` reads the directive.
#
# 2. CLI wiring (acezero/cli/main.py). Each command imports the helpers
#    inside its function, so tests can replace them on the module:
#      from acezero.utils.learning_record import record_dir
#      from acezero.utils.learning_record import resolve_directive
#    and loads the project's settings with
#      from acezero.cli.config import ProjectConfig
#      config = ProjectConfig.load(project_root)
#    A ValueError from ProjectConfig.load prints "error: <message>" to
#    stderr and returns 1, writing nothing.
#
# Test doubles. learn-from-commit tests use the ingest_project fixture of
# tests/conftest.py (a project under tmp_path/"proj" holding
# .ace/runs/widget.snapshot.json, git_reader patched to report commit SHA
# "0123456789abcdef", AUDIT_DATABASE_URL pointing at a missing sqlite file)
# and run the command with
#   from tests.conftest import learn_from_commit
#   learn_from_commit(project, *flags)  # returns the exit code
# Never import from another test module: a build's sandbox does not stage
# it (amended 2026-12-06, after one build's test could not be collected).
# A test that needs a config writes <project>/.ace/config.yaml itself. apply-directive tests
# copy tests/test_curation_directive.py's FakeWriter (has_playbook,
# bullet_content, deprecate, add; playbook "pb" holding bullet "ctx-1" with
# content "Use hooks.") and install it with
#   monkeypatch.setattr(acezero.cli.main, "_directive_writer",
#                       lambda project_root: fake, raising=False)
# and pass --yes. The directive used is
#   {"schema": "ace.curation_directive/1",
#    "source": {"commit": "abc123", "feature": "features/x.feature",
#               "playbook_id": "pb"},
#    "status": "proposed", "reason": None,
#    "actions": [{"op": "add", "playbook_id": "pb",
#                 "section": "strategies_and_hard_rules",
#                 "content": "Edit the named file.", "reason": "hand fix"}]}
# ACE_HOME is set with monkeypatch.setenv("ACE_HOME", str(tmp_path / "home"))
# wherever a test leaves home=None in home mode. Tests find the subcommands
# with next(a for a in parser._actions
#          if isinstance(a, argparse._SubParsersAction));
# _actions also holds -h and --version, whose choices is None.
#
# Rules:
#   [R1] record_dir in project mode returns project_root / ".ace" / kind.
#        It ignores playbook_id and home and never calls ace_home().
#   [R2] record_dir in home mode returns
#        home / "learning" / playbook_id / kind, with home defaulting to
#        ace_home() (ACE_HOME when set).
#   [R3] record_dir raises ValueError, with exactly these messages, for:
#        a kind not in KINDS: "learning record kind must be one of
#        ('ingest', 'directives'), got 'x'"; a mode not in MODES:
#        "learning_record must be one of ('project', 'home'), got 'away'";
#        home mode with an empty playbook_id: "learning_record: home needs a
#        playbook_id". (The repr of the value given replaces 'x' and 'away'.)
#   [R4] record_dir creates no file or folder.
#   [R5] resolve_directive returns an absolute path unchanged. In home mode
#        a bare file name (a path of one part) resolves to
#        record_dir(project_root, "directives", mode="home",
#        playbook_id=..., home=...) / path. Any other relative path, and a
#        bare name in project mode, resolves to project_root / path.
#   [R6] learn-from-commit without --out writes its package to
#        record_dir(project_root, "ingest", mode=config.learning_record,
#        playbook_id=config.playbook_id), created if missing. --out still
#        wins whatever learning_record says.
#   [R7] apply-directive reads the directive from
#        resolve_directive(PATH, project_root, mode=config.learning_record,
#        playbook_id=config.playbook_id). The receipt is still written next
#        to the directive, and its "directive" field is still the path
#        relative to the project, or the absolute posix path when the
#        directive is outside the project.
#   [R8] A learning_record value ProjectConfig rejects makes
#        learn-from-commit and apply-directive print
#        "error: learning_record must be one of ('project', 'home'), got 'away'"
#        on stderr and return 1; no package or receipt is written and
#        _directive_writer is never called.
#   [R9] Help text. learn-from-commit's --out help is exactly
#        "Directory for the package (default: the project's learning record,
#        <project>/.ace/ingest/, or ACE_HOME/learning/<playbook_id>/ingest/
#        with learning_record: home)". apply-directive's PATH help is exactly
#        "Path to a <name>.directive.json file (relative paths resolve
#        against --project; with learning_record: home a bare file name is
#        read from ACE_HOME/learning/<playbook_id>/directives/)".
#   [R10] Nothing else changes: with no learning_record set, learn-from-commit
#        writes <project>/.ace/ingest/<sha12>_<stem>.json and apply-directive
#        resolves every relative path against --project, as today.
#   [R11] The module uses core's ACE home, never its own:
#        acezero.utils.learning_record.ace_home is
#        acezero.config.paths.ace_home (the same object), and the module's
#        source imports only pathlib and acezero.config.paths and defines no
#        function named ace_home. (Added 2026-12-06: a build defined its own
#        ace_home falling back to the user's home directory, so a run
#        without ACE_HOME would have written to ~/learning/.)
#   [R12] The ace parser is unchanged: _build_parser() keeps argparse's own
#        help (add_help true), the --version option is registered before
#        the subcommands, and `ace --version` still prints "ace <version>".
#        (Added 2026-12-06: a build turned off add_help and moved the
#        subcommands first to suit a test that broke on -h.)

Feature: A project's learning record can live under ACE_HOME
  As a person whose project's learning record must stay out of its own history
  I want learn-from-commit and apply-directive to use ACE_HOME/learning/<playbook_id>/
  So that the record survives a fresh clone and sits beside the playbooks

  @rule-R1
  Scenario Outline: Project mode keeps the record in the project's .ace folder
    When record_dir(Path("/p"), "<kind>", mode="project", playbook_id="pb", home=Path("/h")) is called
    Then the result is Path("/p/.ace/<kind>")

    Examples:
      | kind       |
      | ingest     |
      | directives |

  @rule-R1
  Scenario: Project mode never looks up ACE_HOME
    Given acezero.utils.learning_record.ace_home is replaced by a fake that raises AssertionError
    When record_dir(Path("/p"), "ingest") is called
    Then the result is Path("/p/.ace/ingest")

  @rule-R2
  Scenario Outline: Home mode keeps the record under ACE_HOME/learning/<playbook_id>
    When record_dir(Path("/p"), "<kind>", mode="home", playbook_id="pb", home=Path("/h")) is called
    Then the result is Path("/h/learning/pb/<kind>")

    Examples:
      | kind       |
      | ingest     |
      | directives |

  @rule-R2
  Scenario: Home mode defaults home to ACE_HOME
    Given ACE_HOME is set to tmp_path / "home"
    When record_dir(tmp_path / "proj", "directives", mode="home", playbook_id="pb") is called
    Then the result is tmp_path / "home" / "learning" / "pb" / "directives"

  @rule-R3
  Scenario Outline: Bad arguments are refused with a clear message
    When record_dir(Path("/p"), <kind>, mode=<mode>, playbook_id=<playbook_id>, home=Path("/h")) is called
    Then it raises ValueError with message <message>

    Examples:
      | kind         | mode      | playbook_id | message                                                                     |
      | "x"          | "project" | "pb"        | "learning record kind must be one of ('ingest', 'directives'), got 'x'"     |
      | "x"          | "home"    | "pb"        | "learning record kind must be one of ('ingest', 'directives'), got 'x'"     |
      | "ingest"     | "away"    | "pb"        | "learning_record must be one of ('project', 'home'), got 'away'"            |
      | "directives" | "home"    | ""          | "learning_record: home needs a playbook_id"                                 |

  @rule-R4
  Scenario: Resolving a folder creates nothing
    When record_dir(tmp_path / "proj", "ingest", mode="home", playbook_id="pb", home=tmp_path / "home") and record_dir(tmp_path / "proj", "ingest") are called
    Then tmp_path holds no files or folders

  @rule-R5
  Scenario Outline: Where apply-directive looks for a directive
    When resolve_directive(Path("<path>"), Path("/p"), mode="<mode>", playbook_id="pb", home=Path("/h")) is called
    Then the result is Path("<result>")

    Examples:
      | path                            | mode    | result                                  |
      | d1.directive.json               | home    | /h/learning/pb/directives/d1.directive.json |
      | d1.directive.json               | project | /p/d1.directive.json                    |
      | .ace/directives/d1.directive.json | home  | /p/.ace/directives/d1.directive.json    |
      | .ace/directives/d1.directive.json | project | /p/.ace/directives/d1.directive.json  |
      | /abs/d1.directive.json          | home    | /abs/d1.directive.json                  |
      | /abs/d1.directive.json          | project | /abs/d1.directive.json                  |

  @rule-R6
  Scenario: learn-from-commit writes to ACE_HOME in home mode
    Given the ingest_project project with .ace/config.yaml "learning_record: home\nplaybook_id: pb\n"
    And ACE_HOME is set to tmp_path / "home"
    When learn_from_commit(<project>) runs
    Then it returns 0
    And tmp_path / "home" / "learning" / "pb" / "ingest" / "0123456789ab_widget.json" exists
    And <project>/.ace/ingest does not exist

  @rule-R6
  Scenario: --out still wins in home mode
    Given the ingest_project project with .ace/config.yaml "learning_record: home\nplaybook_id: pb\n"
    And ACE_HOME is set to tmp_path / "home"
    When learn_from_commit(<project>, "--out", str(tmp_path / "out")) runs
    Then it returns 0, tmp_path / "out" / "0123456789ab_widget.json" exists, and tmp_path / "home" does not exist

  @rule-R6
  Scenario: learn-from-commit takes its folder from record_dir
    Given the ingest_project project with no .ace/config.yaml
    And acezero.utils.learning_record.record_dir is replaced by a fake that records its arguments and returns tmp_path / "chosen"
    When learn-from-commit runs without --out
    Then it returns 0 and tmp_path / "chosen" / "0123456789ab_widget.json" exists
    And the fake was called once, with (<project resolved>, "ingest", mode="project", playbook_id="proj")

  @rule-R7
  Scenario: apply-directive reads a bare name from ACE_HOME in home mode
    Given a tmp_path / "proj" project with .ace/config.yaml "learning_record: home\nplaybook_id: pb\n"
    And ACE_HOME is set to tmp_path / "home"
    And the directive is written to tmp_path / "home" / "learning" / "pb" / "directives" / "d1.directive.json"
    And the FakeWriter is installed
    When `ace apply-directive d1.directive.json --project <project> --yes` runs
    Then it returns 0 and the writer's add was called once
    And tmp_path / "home" / "learning" / "pb" / "directives" / "d1.directive.applied.json" exists
    And its "directive" field equals (tmp_path / "home" / "learning" / "pb" / "directives" / "d1.directive.json").as_posix()
    And <project>/.ace/directives does not exist

  @rule-R7
  Scenario: A missing bare name names the folder it looked in
    Given a tmp_path / "proj" project with .ace/config.yaml "learning_record: home\nplaybook_id: pb\n"
    And ACE_HOME is set to tmp_path / "home"
    And the FakeWriter is installed
    When `ace apply-directive d9.directive.json --project <project> --yes` runs
    Then it returns 1
    And stderr is exactly "error: directive not found: " + str(tmp_path / "home" / "learning" / "pb" / "directives" / "d9.directive.json") + "\n"

  @rule-R7
  Scenario: A path with folders still resolves against the project in home mode
    Given a tmp_path / "proj" project with .ace/config.yaml "learning_record: home\nplaybook_id: pb\n"
    And ACE_HOME is set to tmp_path / "home"
    And the directive is written to <project>/directives/d1.directive.json
    And the FakeWriter is installed
    When `ace apply-directive directives/d1.directive.json --project <project> --yes` runs
    Then it returns 0
    And <project>/directives/d1.directive.applied.json exists and its "directive" field is "directives/d1.directive.json"
    And tmp_path / "home" does not exist

  @rule-R7
  Scenario: apply-directive takes its path from resolve_directive
    Given a tmp_path / "proj" project with .ace/config.yaml "playbook_id: pb\n"
    And the directive is written to tmp_path / "elsewhere" / "d1.directive.json"
    And acezero.utils.learning_record.resolve_directive is replaced by a fake that records its arguments and returns tmp_path / "elsewhere" / "d1.directive.json"
    And the FakeWriter is installed
    When `ace apply-directive d1.directive.json --project <project> --yes` runs
    Then it returns 0 and tmp_path / "elsewhere" / "d1.directive.applied.json" exists
    And the fake was called once, with (Path("d1.directive.json"), <project resolved>, mode="project", playbook_id="pb")

  @rule-R8
  Scenario: learn-from-commit refuses an unknown learning_record
    Given the ingest_project project with .ace/config.yaml "learning_record: away\n"
    When learn-from-commit runs without --out
    Then it returns 1
    And stderr is exactly "error: learning_record must be one of ('project', 'home'), got 'away'\n"
    And <project>/.ace/ingest does not exist

  @rule-R8
  Scenario: apply-directive refuses an unknown learning_record
    Given a tmp_path / "proj" project with .ace/config.yaml "learning_record: away\nplaybook_id: pb\n"
    And the directive is written to <project>/directives/d1.directive.json
    And _directive_writer is replaced by a fake that raises AssertionError when called
    When `ace apply-directive directives/d1.directive.json --project <project> --yes` runs
    Then it returns 1
    And stderr is exactly "error: learning_record must be one of ('project', 'home'), got 'away'\n"
    And <project>/directives/d1.directive.applied.json does not exist

  @rule-R9
  Scenario: The help text says where the record is
    When the parser from acezero.cli.main._build_parser() is built
    Then learn-from-commit's --out help is exactly "Directory for the package (default: the project's learning record, <project>/.ace/ingest/, or ACE_HOME/learning/<playbook_id>/ingest/ with learning_record: home)"
    And apply-directive's directive help is exactly "Path to a <name>.directive.json file (relative paths resolve against --project; with learning_record: home a bare file name is read from ACE_HOME/learning/<playbook_id>/directives/)"

  @rule-R10
  Scenario: Without learning_record, learn-from-commit writes to the project as today
    Given the ingest_project project with no .ace/config.yaml
    And ACE_HOME is set to tmp_path / "home"
    When learn-from-commit runs without --out
    Then it returns 0, <project>/.ace/ingest/0123456789ab_widget.json exists, and tmp_path / "home" does not exist

  @rule-R10
  Scenario: Without learning_record, a bare name resolves against the project as today
    Given a tmp_path / "proj" project with .ace/config.yaml "playbook_id: pb\n"
    And ACE_HOME is set to tmp_path / "home"
    And the directive is written to <project>/d1.directive.json
    And the FakeWriter is installed
    When `ace apply-directive d1.directive.json --project <project> --yes` runs
    Then it returns 0, <project>/d1.directive.applied.json exists, and its "directive" field is "d1.directive.json"

  @rule-R11
  Scenario: The module uses core's ACE home
    When acezero.utils.learning_record is imported
    Then its ace_home is acezero.config.paths.ace_home
    And ast.parse of its source file has only the imports "from pathlib import Path" and "from acezero.config.paths import ace_home"
    And no function in it is named ace_home

  @rule-R11
  Scenario: Without ACE_HOME, home mode follows core's fallback
    Given ACE_HOME is unset with monkeypatch.delenv("ACE_HOME", raising=False)
    When record_dir(tmp_path / "proj", "ingest", mode="home", playbook_id="pb") is called
    Then the result is acezero.config.paths.ace_home() / "learning" / "pb" / "ingest"
    And the result is not Path.home() / "learning" / "pb" / "ingest"

  @rule-R12
  Scenario: The ace parser keeps its help and version options in place
    When the parser from acezero.cli.main._build_parser() is built
    Then parser.add_help is True and parser._actions[0].option_strings is ["-h", "--help"]
    And the index in parser._actions of the action with option string "--version" is lower than the index of the argparse._SubParsersAction
    And parsing ["--version"] raises SystemExit with code 0 and prints "ace " followed by acezero.__version__ to stdout
