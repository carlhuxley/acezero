# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import argparse
import json
from pathlib import Path

import pytest

from acezero.utils.learning_record import record_dir
from tests.conftest import learn_from_commit as _learn


def test_record_dir_project_mode_uses_project_ingest_path():
    assert record_dir(
        Path("/p"), "ingest", mode="project", playbook_id="pb", home=Path("/h")
    ) == Path("/p/.ace/ingest")


def test_record_dir_project_mode_uses_project_directives_path():
    assert record_dir(
        Path("/p"), "directives", mode="project", playbook_id="pb", home=Path("/h")
    ) == Path("/p/.ace/directives")


def test_record_dir_project_mode_does_not_call_ace_home(monkeypatch):
    def fail_ace_home():
        raise AssertionError("ace_home() must not be called in project mode")

    monkeypatch.setattr("acezero.utils.learning_record.ace_home", fail_ace_home)
    assert record_dir(Path("/p"), "ingest") == Path("/p/.ace/ingest")


def test_record_dir_home_mode_uses_playbook_ingest_path():
    assert record_dir(
        Path("/p"), "ingest", mode="home", playbook_id="pb", home=Path("/h")
    ) == Path("/h/learning/pb/ingest")


def test_record_dir_home_mode_uses_playbook_directives_path():
    assert record_dir(
        Path("/p"), "directives", mode="home", playbook_id="pb", home=Path("/h")
    ) == Path("/h/learning/pb/directives")


def test_record_dir_home_mode_defaults_to_ace_home_environment(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("ACE_HOME", str(home))

    assert record_dir(
        tmp_path / "proj", "directives", mode="home", playbook_id="pb"
    ) == home / "learning" / "pb" / "directives"


def test_record_dir_rejects_unknown_kind_with_exact_message():
    with pytest.raises(ValueError) as exc_info:
        record_dir(Path("/p"), "x", mode="project", playbook_id="pb", home=Path("/h"))

    assert str(exc_info.value) == (
        "learning record kind must be one of ('ingest', 'directives'), got 'x'"
    )


def test_record_dir_home_mode_rejects_unknown_kind_with_exact_message():
    with pytest.raises(ValueError) as exc_info:
        record_dir(Path("/p"), "x", mode="home", playbook_id="pb", home=Path("/h"))

    assert str(exc_info.value) == (
        "learning record kind must be one of ('ingest', 'directives'), got 'x'"
    )


def test_record_dir_rejects_unknown_mode_with_exact_message():
    with pytest.raises(ValueError) as exc_info:
        record_dir(Path("/p"), "ingest", mode="away", playbook_id="pb", home=Path("/h"))

    assert str(exc_info.value) == (
        "learning_record must be one of ('project', 'home'), got 'away'"
    )


def test_record_dir_home_mode_rejects_empty_playbook_id_with_exact_message():
    with pytest.raises(ValueError) as exc_info:
        record_dir(
            Path("/p"), "directives", mode="home", playbook_id="", home=Path("/h")
        )

    assert str(exc_info.value) == "learning_record: home needs a playbook_id"


def test_record_dir_calls_leave_tmp_path_empty(tmp_path):
    record_dir(
        tmp_path / "proj", "ingest", mode="home",
        playbook_id="pb", home=tmp_path / "home",
    )
    record_dir(tmp_path / "proj", "ingest")

    assert list(tmp_path.iterdir()) == []


def test_resolve_directive_home_mode_places_bare_name_in_playbook_directives():
    from acezero.utils import learning_record

    assert learning_record.resolve_directive(
        Path("d1.directive.json"),
        Path("/p"),
        mode="home",
        playbook_id="pb",
        home=Path("/h"),
    ) == Path("/h/learning/pb/directives/d1.directive.json")


def test_resolve_directive_project_mode_resolves_bare_name_against_project():
    from acezero.utils.learning_record import resolve_directive

    assert resolve_directive(
        Path("d1.directive.json"),
        Path("/p"),
        mode="project",
        playbook_id="pb",
        home=Path("/h"),
    ) == Path("/p/d1.directive.json")


def test_resolve_directive_home_mode_keeps_folder_paths_project_relative():
    from acezero.utils.learning_record import resolve_directive

    assert resolve_directive(
        Path(".ace/directives/d1.directive.json"),
        Path("/p"),
        mode="home",
        playbook_id="pb",
        home=Path("/h"),
    ) == Path("/p/.ace/directives/d1.directive.json")


def test_resolve_directive_project_mode_keeps_ace_directive_path_project_relative():
    from acezero.utils.learning_record import resolve_directive

    assert resolve_directive(
        Path(".ace/directives/d1.directive.json"),
        Path("/p"),
        mode="project",
        playbook_id="pb",
        home=Path("/h"),
    ) == Path("/p/.ace/directives/d1.directive.json")


def test_resolve_directive_home_mode_leaves_absolute_path_unchanged():
    from acezero.utils.learning_record import resolve_directive

    assert resolve_directive(
        Path("/abs/d1.directive.json"),
        Path("/p"),
        mode="home",
        playbook_id="pb",
        home=Path("/h"),
    ) == Path("/abs/d1.directive.json")


def test_resolve_directive_project_mode_leaves_absolute_path_unchanged():
    from acezero.utils.learning_record import resolve_directive

    assert resolve_directive(
        Path("/abs/d1.directive.json"),
        Path("/p"),
        mode="project",
        playbook_id="pb",
        home=Path("/h"),
    ) == Path("/abs/d1.directive.json")


def test_learn_from_commit_home_mode_keeps_ingest_out_of_project(
    tmp_path, monkeypatch, ingest_project
):
    (ingest_project / ".ace" / "config.yaml").write_text(
        "learning_record: home\nplaybook_id: pb\n"
    )
    monkeypatch.setenv("ACE_HOME", str(tmp_path / "home"))

    assert _learn(ingest_project) == 0
    assert (
        tmp_path / "home" / "learning" / "pb" / "ingest" / "0123456789ab_widget.json"
    ).exists()
    assert not (ingest_project / ".ace" / "ingest").exists()


def test_learn_from_commit_uses_record_dir_without_project_config(
    tmp_path, monkeypatch, ingest_project
):
    from acezero.utils import learning_record

    assert not (ingest_project / ".ace" / "config.yaml").exists()
    chosen = tmp_path / "chosen"
    calls = []

    def fake_record_dir(project_root, kind, *, mode, playbook_id):
        calls.append((project_root, kind, mode, playbook_id))
        return chosen

    monkeypatch.setattr(learning_record, "record_dir", fake_record_dir)

    assert _learn(ingest_project) == 0
    assert (chosen / "0123456789ab_widget.json").exists()
    assert len(calls) == 1
    assert calls[0] == (ingest_project.resolve(), "ingest", "project", "proj")


def test_apply_directive_home_mode_reads_and_receipts_adjacent_to_directive(
    tmp_path, monkeypatch
):
    import acezero.cli.main as main_mod
    from acezero.cli.main import _build_parser, cmd_apply_directive

    project = tmp_path / "project"
    (project / ".ace").mkdir(parents=True)
    (project / ".ace" / "config.yaml").write_text(
        "learning_record: home\nplaybook_id: pb\n"
    )
    monkeypatch.setenv("ACE_HOME", str(tmp_path / "home"))

    directive_path = (
        tmp_path / "home" / "learning" / "pb" / "directives" / "d1.directive.json"
    )
    directive_path.parent.mkdir(parents=True)
    directive_path.write_text(json.dumps({
        "schema": "ace.curation_directive/1",
        "source": {
            "commit": "abc123",
            "feature": "features/x.feature",
            "playbook_id": "pb",
        },
        "status": "proposed",
        "reason": None,
        "actions": [{
            "op": "add",
            "playbook_id": "pb",
            "section": "strategies_and_hard_rules",
            "content": "Edit the named file.",
            "reason": "hand fix",
        }],
    }))

    class FakeWriter:
        def __init__(self):
            self.add_calls = []

        def has_playbook(self, playbook_id):
            return playbook_id == "pb"

        def bullet_content(self, playbook_id, bullet_id):
            return "Use hooks." if (playbook_id, bullet_id) == ("pb", "ctx-1") else None

        def deprecate(self, playbook_id, bullet_id, reason):
            return True

        def add(self, playbook_id, section, content, reason, *, curated=False):
            self.add_calls.append((playbook_id, section, content, reason))
            return "ctx-new-1"

    writer = FakeWriter()
    monkeypatch.setattr(
        main_mod, "_directive_writer", lambda project_root: writer, raising=False
    )
    args = _build_parser().parse_args([
        "apply-directive", "d1.directive.json", "--project", str(project), "--yes"
    ])

    assert cmd_apply_directive(args) == 0
    assert len(writer.add_calls) == 1
    assert writer.add_calls[0] == (
        "pb", "strategies_and_hard_rules", "Edit the named file.", "hand fix"
    )
    receipt_path = directive_path.with_name("d1.directive.applied.json")
    assert receipt_path.exists()
    assert json.loads(receipt_path.read_text())["directive"] == directive_path.as_posix()
    assert not (project / ".ace" / "directives").exists()


def test_apply_directive_missing_home_bare_name_reports_resolved_path(
    tmp_path, monkeypatch, capsys
):
    import acezero.cli.main as main_mod
    from acezero.cli.main import _build_parser, cmd_apply_directive

    project = tmp_path / "project"
    (project / ".ace").mkdir(parents=True)
    (project / ".ace" / "config.yaml").write_text(
        "learning_record: home\nplaybook_id: pb\n"
    )
    monkeypatch.setenv("ACE_HOME", str(tmp_path / "home"))

    class FakeWriter:
        def has_playbook(self, playbook_id):
            return playbook_id == "pb"

        def bullet_content(self, playbook_id, bullet_id):
            return "Use hooks."

        def deprecate(self, playbook_id, bullet_id, reason):
            return True

        def add(self, playbook_id, section, content, reason, *, curated=False):
            return "ctx-new-1"

    monkeypatch.setattr(
        main_mod, "_directive_writer", lambda project_root: FakeWriter(), raising=False
    )
    args = _build_parser().parse_args([
        "apply-directive", "d9.directive.json", "--project", str(project), "--yes"
    ])

    assert cmd_apply_directive(args) == 1
    assert capsys.readouterr().err == (
        "error: directive not found: "
        + str(tmp_path / "home" / "learning" / "pb" / "directives" / "d9.directive.json")
        + "\n"
    )


def test_apply_directive_home_mode_keeps_project_folder_path_out_of_ace_home(
    tmp_path, monkeypatch
):
    import acezero.cli.main as main_mod
    from acezero.cli.main import _build_parser, cmd_apply_directive

    project = tmp_path / "project"
    (project / ".ace").mkdir(parents=True)
    (project / ".ace" / "config.yaml").write_text(
        "learning_record: home\nplaybook_id: pb\n"
    )
    monkeypatch.setenv("ACE_HOME", str(tmp_path / "home"))

    directive_path = project / "directives" / "d1.directive.json"
    directive_path.parent.mkdir()
    directive_path.write_text(json.dumps({
        "schema": "ace.curation_directive/1",
        "source": {
            "commit": "abc123",
            "feature": "features/x.feature",
            "playbook_id": "pb",
        },
        "status": "proposed",
        "reason": None,
        "actions": [{
            "op": "add",
            "playbook_id": "pb",
            "section": "strategies_and_hard_rules",
            "content": "Edit the named file.",
            "reason": "hand fix",
        }],
    }))

    class FakeWriter:
        def has_playbook(self, playbook_id):
            return playbook_id == "pb"

        def bullet_content(self, playbook_id, bullet_id):
            return "Use hooks."

        def deprecate(self, playbook_id, bullet_id, reason):
            return True

        def add(self, playbook_id, section, content, reason, *, curated=False):
            return "ctx-new-1"

    monkeypatch.setattr(
        main_mod, "_directive_writer", lambda project_root: FakeWriter(), raising=False
    )
    args = _build_parser().parse_args([
        "apply-directive", "directives/d1.directive.json",
        "--project", str(project), "--yes",
    ])

    assert cmd_apply_directive(args) == 0
    receipt_path = project / "directives" / "d1.directive.applied.json"
    assert receipt_path.exists()
    assert json.loads(receipt_path.read_text())["directive"] == "directives/d1.directive.json"
    assert not (tmp_path / "home").exists()


def test_apply_directive_uses_monkeypatched_resolver_and_receipts_beside_its_path(
    tmp_path, monkeypatch
):
    import acezero.cli.main as main_mod
    from acezero.cli.main import _build_parser, cmd_apply_directive
    from acezero.utils import learning_record

    project = tmp_path / "project"
    (project / ".ace").mkdir(parents=True)
    (project / ".ace" / "config.yaml").write_text("playbook_id: pb\n")

    resolved_path = tmp_path / "elsewhere" / "d1.directive.json"
    resolved_path.parent.mkdir()
    resolved_path.write_text(json.dumps({
        "schema": "ace.curation_directive/1",
        "source": {
            "commit": "abc123",
            "feature": "features/x.feature",
            "playbook_id": "pb",
        },
        "status": "proposed",
        "reason": None,
        "actions": [{
            "op": "add",
            "playbook_id": "pb",
            "section": "strategies_and_hard_rules",
            "content": "Edit the named file.",
            "reason": "hand fix",
        }],
    }))

    resolver_calls = []

    def fake_resolve(path, project_root, *, mode, playbook_id):
        resolver_calls.append((path, project_root, mode, playbook_id))
        return resolved_path

    monkeypatch.setattr(learning_record, "resolve_directive", fake_resolve)

    class FakeWriter:
        def has_playbook(self, playbook_id):
            return playbook_id == "pb"

        def bullet_content(self, playbook_id, bullet_id):
            return "Use hooks."

        def deprecate(self, playbook_id, bullet_id, reason):
            return True

        def add(self, playbook_id, section, content, reason, *, curated=False):
            return "ctx-new-1"

    monkeypatch.setattr(
        main_mod, "_directive_writer", lambda project_root: FakeWriter(), raising=False
    )
    args = _build_parser().parse_args([
        "apply-directive", "d1.directive.json", "--project", str(project), "--yes"
    ])

    assert cmd_apply_directive(args) == 0
    assert len(resolver_calls) == 1
    assert resolver_calls[0] == (
        Path("d1.directive.json"), project.resolve(), "project", "pb"
    )
    receipt_path = resolved_path.with_name("d1.directive.applied.json")
    assert receipt_path.exists()
    assert json.loads(receipt_path.read_text())["directive"] == resolved_path.as_posix()


def test_learn_from_commit_rejects_away_learning_record_without_creating_ingest(
    ingest_project, capsys
):
    (ingest_project / ".ace" / "config.yaml").write_text("learning_record: away\n")

    assert _learn(ingest_project) == 1
    assert capsys.readouterr().err == (
        "error: learning_record must be one of ('project', 'home'), got 'away'\n"
    )
    assert not (ingest_project / ".ace" / "ingest").exists()


def test_apply_directive_rejects_away_learning_record_before_creating_receipt(
    tmp_path, monkeypatch, capsys
):
    import acezero.cli.main as main_mod
    from acezero.cli.main import _build_parser, cmd_apply_directive

    project = tmp_path / "proj"
    ace_dir = project / ".ace"
    ace_dir.mkdir(parents=True)
    (ace_dir / "config.yaml").write_text("learning_record: away\nplaybook_id: pb\n")

    directive_path = project / "directives" / "d1.directive.json"
    directive_path.parent.mkdir(parents=True)
    directive_path.write_text(json.dumps({
        "schema": "ace.curation_directive/1",
        "source": {
            "commit": "abc123",
            "feature": "features/x.feature",
            "playbook_id": "pb",
        },
        "status": "proposed",
        "reason": None,
        "actions": [{
            "op": "add",
            "playbook_id": "pb",
            "section": "strategies_and_hard_rules",
            "content": "Edit the named file.",
            "reason": "hand fix",
        }],
    }))

    writer_calls = []

    def fail_writer(project_root):
        writer_calls.append(project_root)
        raise AssertionError("_directive_writer must not be called")

    monkeypatch.setattr(main_mod, "_directive_writer", fail_writer, raising=False)
    args = _build_parser().parse_args([
        "apply-directive", "directives/d1.directive.json",
        "--project", str(project), "--yes",
    ])

    assert cmd_apply_directive(args) == 1
    assert capsys.readouterr().err == (
        "error: learning_record must be one of ('project', 'home'), got 'away'\n"
    )
    assert writer_calls == []
    assert not (project / "directives" / "d1.directive.applied.json").exists()


def test_learning_record_cli_help_describes_record_locations():
    from acezero.cli.main import _build_parser

    parser = _build_parser()
    subparsers = next(
        action
        for action in parser._actions
        if isinstance(action, argparse._SubParsersAction)
    )
    learn_parser = subparsers.choices["learn-from-commit"]
    out_action = next(action for action in learn_parser._actions if "--out" in action.option_strings)
    apply_parser = subparsers.choices["apply-directive"]
    directive_action = next(action for action in apply_parser._actions if action.dest == "directive")

    assert out_action.help == (
        "Directory for the package (default: the project's learning record, "
        "<project>/.ace/ingest/, or ACE_HOME/learning/<playbook_id>/ingest/ "
        "with learning_record: home)"
    )
    assert directive_action.help == (
        "Path to a <name>.directive.json file (relative paths resolve against --project; "
        "with learning_record: home a bare file name is read from "
        "ACE_HOME/learning/<playbook_id>/directives/)"
    )


def test_learn_from_commit_without_config_keeps_record_in_project_and_leaves_ace_home_absent(
    tmp_path, monkeypatch, ingest_project
):
    assert not (ingest_project / ".ace" / "config.yaml").exists()
    monkeypatch.setenv("ACE_HOME", str(tmp_path / "home"))

    assert _learn(ingest_project) == 0
    assert (ingest_project / ".ace" / "ingest" / "0123456789ab_widget.json").exists()
    assert not (tmp_path / "home").exists()


def test_apply_directive_default_mode_reads_project_bare_name(tmp_path, monkeypatch):
    import acezero.cli.main as main_mod
    from acezero.cli.main import _build_parser, cmd_apply_directive

    project = tmp_path / "proj"
    ace_dir = project / ".ace"
    ace_dir.mkdir(parents=True)
    (ace_dir / "config.yaml").write_text("playbook_id: pb\n")
    monkeypatch.setenv("ACE_HOME", str(tmp_path / "home"))

    directive_path = project / "d1.directive.json"
    directive_path.write_text(json.dumps({
        "schema": "ace.curation_directive/1",
        "source": {
            "commit": "abc123",
            "feature": "features/x.feature",
            "playbook_id": "pb",
        },
        "status": "proposed",
        "reason": None,
        "actions": [{
            "op": "add",
            "playbook_id": "pb",
            "section": "strategies_and_hard_rules",
            "content": "Edit the named file.",
            "reason": "hand fix",
        }],
    }))

    class FakeWriter:
        def has_playbook(self, playbook_id):
            return playbook_id == "pb"

        def bullet_content(self, playbook_id, bullet_id):
            return "Use hooks." if (playbook_id, bullet_id) == ("pb", "ctx-1") else None

        def deprecate(self, playbook_id, bullet_id, reason):
            return True

        def add(self, playbook_id, section, content, reason, *, curated=False):
            return "ctx-new-1"

    fake = FakeWriter()
    monkeypatch.setattr(
        main_mod, "_directive_writer", lambda project_root: fake, raising=False
    )
    args = _build_parser().parse_args([
        "apply-directive", "d1.directive.json", "--project", str(project), "--yes"
    ])

    assert cmd_apply_directive(args) == 0
    receipt_path = project / "d1.directive.applied.json"
    assert receipt_path.exists()
    assert json.loads(receipt_path.read_text())["directive"] == "d1.directive.json"


def test_learn_from_commit_out_overrides_home_learning_record(
    tmp_path, monkeypatch, ingest_project
):
    (ingest_project / ".ace" / "config.yaml").write_text(
        "learning_record: home\nplaybook_id: pb\n"
    )
    monkeypatch.setenv("ACE_HOME", str(tmp_path / "home"))
    out = tmp_path / "out"

    assert _learn(ingest_project, "--out", str(out)) == 0
    assert (out / "0123456789ab_widget.json").exists()
    assert not (tmp_path / "home").exists()


def test_learning_record_uses_core_ace_home_and_only_the_allowed_imports():
    import ast

    import acezero.config.paths as paths
    import acezero.utils.learning_record as learning_record

    assert learning_record.ace_home is paths.ace_home

    source = Path(learning_record.__file__).read_text()
    tree = ast.parse(source)
    imports = [
        ast.unparse(node)
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
    ]
    assert len(imports) == 2
    assert set(imports) == {
        "from pathlib import Path",
        "from acezero.config.paths import ace_home",
    }
    assert not any(
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "ace_home"
        for node in ast.walk(tree)
    )


def test_record_dir_home_mode_without_ace_home_uses_core_fallback_not_user_home(
    tmp_path, monkeypatch
):
    import acezero.config.paths as paths

    monkeypatch.delenv("ACE_HOME", raising=False)

    result = record_dir(tmp_path / "proj", "ingest", mode="home", playbook_id="pb")

    assert result == paths.ace_home() / "learning" / "pb" / "ingest"
    assert result != Path.home() / "learning" / "pb" / "ingest"


def test_ace_parser_preserves_help_version_order_and_output(capsys):
    import acezero
    from acezero.cli.main import _build_parser

    parser = _build_parser()
    assert parser.add_help is True
    assert parser._actions[0].option_strings == ["-h", "--help"]

    version_index = next(
        index
        for index, action in enumerate(parser._actions)
        if "--version" in action.option_strings
    )
    subparsers_index = next(
        index
        for index, action in enumerate(parser._actions)
        if isinstance(action, argparse._SubParsersAction)
    )
    assert version_index < subparsers_index

    with pytest.raises(SystemExit) as exc_info:
        parser.parse_args(["--version"])

    assert exc_info.value.code == 0
    assert capsys.readouterr().out == f"ace {acezero.__version__}\n"
