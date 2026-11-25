# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for acezero/utils/commit_delta.py's pure functions and for
`ace learn-from-commit` (acezero/cli/main.py::cmd_learn_from_commit).

The build-snapshot tests for `ace tdd` live in tests/test_cli_main_snapshot.py:
they patch acezero.cli.factory, which ACE's sandbox cannot import. Nothing here
may depend on acezero.cli.factory. git_reader is patched; no real git runs.
"""
import json

import pytest

from acezero.cli.main import _build_parser, cmd_learn_from_commit
from acezero.utils import git_reader
from acezero.utils.commit_delta import build_payload


def test_generated_patch_orders_by_path_skips_unchanged_and_deletes_to_dev_null():
    # Regression coverage for the "generated_patch skips unchanged files and
    # orders by path" scenario. The current implementation is expected to
    # already satisfy this, so it may pass rather than fail as a RED test.
    from acezero.utils.commit_delta import generated_patch

    result = generated_patch(
        {
            "b.py": {"before": "1\n", "after": "2\n"},
            "a.py": {"before": "s\n", "after": "s\n"},
            "0.py": {"before": "x\n", "after": None},
        }
    )

    assert isinstance(result, str)

    # 0.py is deleted: diff from a/0.py to /dev/null
    assert "--- a/0.py" in result
    assert "+++ /dev/null" in result

    # b.py changed 1 -> 2
    assert "--- a/b.py" in result
    assert "+++ b/b.py" in result
    assert "-1" in result
    assert "+2" in result

    # sorted path order: 0.py before b.py
    assert result.index("--- a/0.py") < result.index("--- a/b.py")

    # a.py is unchanged, so nothing about it appears
    assert "a.py" not in result
    assert "a/a.py" not in result
    assert "b/a.py" not in result
    assert "-s" not in result
    assert "+s" not in result


def test_hand_fixes_section_extracts_paragraph_ending_before_blank_line_and_co_authored_by():
    import acezero.utils.commit_delta as commit_delta_mod

    assert hasattr(commit_delta_mod, "hand_fixes_section"), (
        "acezero.utils.commit_delta has no hand_fixes_section"
    )

    message = (
        "feat: x\n\nBody.\n\nHand fixes: reverted a refactor;\nrun record sorted.\n\n"
        "Co-Authored-By: Someone <s@example.com>\n"
    )
    result = commit_delta_mod.hand_fixes_section(message)

    assert result == "Hand fixes: reverted a refactor;\nrun record sorted."


def test_hand_fixes_section_stops_at_co_authored_by_trailer_with_no_blank_line_before_it():
    # Regression coverage for the "paragraph stops at a Co-Authored-By line
    # with no blank line before it" scenario. The current implementation
    # already stops on a "co-authored-by:" prefix, so this may pass rather
    # than fail as a RED test.
    import acezero.utils.commit_delta as commit_delta_mod

    assert hasattr(commit_delta_mod, "hand_fixes_section"), (
        "commit_delta must export hand_fixes_section"
    )

    result = commit_delta_mod.hand_fixes_section(
        "feat: x\n\nHand fixes: one.\nCo-Authored-By: S <s@example.com>\n"
    )

    assert isinstance(result, str)
    assert result == "Hand fixes: one."
    assert "Co-Authored-By" not in result


def test_hand_fixes_section_returns_none_identity_for_message_without_hand_fixes_header():
    # Regression coverage for the "A message without hand fixes has none"
    # scenario. The current implementation already returns None when no line
    # starts with "Hand fixes:", so this may pass rather than fail as a RED
    # test; it is not evidence of a behaviour change.
    import acezero.utils.commit_delta as commit_delta_mod

    assert hasattr(commit_delta_mod, "hand_fixes_section"), (
        "commit_delta must export hand_fixes_section"
    )

    result = commit_delta_mod.hand_fixes_section("feat: x\n\nBody only.\n")

    # Identity check: an empty string or any other falsy value must fail.
    assert result is None


def test_build_payload_pairs_generated_output_with_committed_version_and_human_delta():
    import acezero.utils.commit_delta as commit_delta_mod

    assert hasattr(commit_delta_mod, "build_payload"), (
        "commit_delta must export build_payload"
    )

    snapshot = {
        "feature": "features/w.feature",
        "base_commit": "p1",
        "started_at": "2026-10-29 07:00:00.000000",
        "finished_at": "2026-10-29 07:05:00.000000",
        "success": True,
        "playbook_id": "acezero",
        "model": None,
        "files": {"src/w.py": {"before": "x = 1\n", "after": "x = 2\n"}},
    }

    payload = commit_delta_mod.build_payload(
        snapshot,
        commit="c1",
        commit_parent="p1",
        commit_message="feat\n\nHand fixes: kept x.\n",
        committed={"src/w.py": "x = 3\n"},
        changed_in_commit={"src/w.py"},
        feature_text="Feature: W\n",
        events=[],
    )

    assert isinstance(payload, dict)
    assert payload["schema"] == "ace.commit_delta/1"
    assert payload["base_matches_parent"] is True
    assert payload["hand_fixes"] == "Hand fixes: kept x."

    files = payload["files"]
    assert len(files) == 1
    entry = files[0]
    assert entry["path"] == "src/w.py"
    assert entry["generated"] == "x = 2\n"
    assert entry["committed"] == "x = 3\n"

    human_delta = entry["human_delta"]
    assert "--- ace/src/w.py" in human_delta
    assert "+++ commit/src/w.py" in human_delta
    assert "-x = 2" in human_delta
    assert "+x = 3" in human_delta


def test_build_payload_unchanged_commit_has_empty_human_delta_and_exact_entry_keys_with_ace_patch():
    import acezero.utils.commit_delta as commit_delta_mod

    assert hasattr(commit_delta_mod, "build_payload"), (
        "commit_delta must export build_payload"
    )
    assert hasattr(commit_delta_mod, "generated_patch"), (
        "commit_delta must export generated_patch"
    )

    snapshot = {
        "feature": "features/w.feature",
        "base_commit": "p1",
        "started_at": "2026-10-29 07:00:00.000000",
        "finished_at": "2026-10-29 07:05:00.000000",
        "success": True,
        "playbook_id": "acezero",
        "model": None,
        "files": {"src/w.py": {"before": "x = 1\n", "after": "x = 2\n"}},
    }

    payload = commit_delta_mod.build_payload(
        snapshot,
        commit="c1",
        commit_parent="p1",
        commit_message="feat\n",
        committed={"src/w.py": "x = 2\n"},
        changed_in_commit={"src/w.py"},
        feature_text="Feature: W\n",
        events=[],
    )

    files = payload["files"]
    assert isinstance(files, list)
    assert len(files) == 1
    entry = files[0]

    assert entry["path"] == "src/w.py"
    assert entry["generated"] == "x = 2\n"
    assert entry["committed"] == "x = 2\n"

    assert isinstance(entry["human_delta"], str)
    assert entry["human_delta"] == ""

    assert set(entry.keys()) == {
        "path",
        "before",
        "generated",
        "committed",
        "committed_path",
        "ace_patch",
        "human_delta",
    }

    expected_ace_patch = commit_delta_mod.generated_patch(
        {"src/w.py": {"before": "x = 1\n", "after": "x = 2\n"}}
    )
    assert entry["ace_patch"] == expected_ace_patch
    assert "--- a/src/w.py" in entry["ace_patch"]


def test_build_payload_deleted_snapshot_file_is_committed_none_and_not_an_other_file():
    import acezero.utils.commit_delta as commit_delta_mod

    assert hasattr(commit_delta_mod, "build_payload"), (
        "commit_delta must export build_payload"
    )

    snapshot = {
        "feature": "features/w.feature",
        "base_commit": "p1",
        "started_at": "2026-10-29 07:00:00.000000",
        "finished_at": "2026-10-29 07:05:00.000000",
        "success": True,
        "playbook_id": "acezero",
        "model": None,
        "files": {"src/tmp.py": {"before": "t = 1\n", "after": "t = 2\n"}},
    }

    payload = commit_delta_mod.build_payload(
        snapshot,
        commit="c1",
        commit_parent="p1",
        commit_message="feat\n",
        committed={"src/tmp.py": None},
        changed_in_commit={"src/tmp.py"},
        feature_text="Feature: W\n",
        events=[],
    )

    files = payload["files"]
    assert isinstance(files, list)
    assert len(files) == 1
    entry = files[0]

    assert entry["path"] == "src/tmp.py"
    assert entry["generated"] == "t = 2\n"
    assert entry["committed"] is None

    human_delta = entry["human_delta"]
    assert isinstance(human_delta, str)
    assert "--- ace/src/tmp.py" in human_delta
    assert "+++ /dev/null" in human_delta
    assert "-t = 2" in human_delta

    assert "other_files_in_commit" in payload, (
        "build_payload must emit an other_files_in_commit key"
    )
    assert payload["other_files_in_commit"] == []


def test_build_payload_list_changed_in_commit_yields_sorted_other_files_nested_build_and_learned_events():
    import acezero.utils.commit_delta as commit_delta_mod

    assert hasattr(commit_delta_mod, "build_payload"), (
        "commit_delta must export build_payload"
    )

    snapshot = {
        "feature": "features/w.feature",
        "base_commit": "p1",
        "started_at": "2026-10-29 07:00:00.000000",
        "finished_at": "2026-10-29 07:05:00.000000",
        "success": True,
        "playbook_id": "acezero",
        "model": None,
        "files": {
            "src/w.py": {"before": "x = 1\n", "after": "x = 2\n"},
            "tests/test_w.py": {"before": None, "after": "def test_w(): pass\n"},
        },
    }

    payload = commit_delta_mod.build_payload(
        snapshot,
        commit="c1",
        commit_parent="p1",
        commit_message="feat\n",
        committed={"src/w.py": "x = 2\n", "tests/test_w.py": None},
        changed_in_commit=["src/w.py", "tests/test_cli.py", "docs/a.md"],
        feature_text="Feature: W\n",
        events=[],
    )

    assert "other_files_in_commit" in payload
    assert payload["other_files_in_commit"] == ["docs/a.md", "tests/test_cli.py"]

    assert isinstance(payload["files"], list)
    assert [f["path"] for f in payload["files"]] == ["src/w.py", "tests/test_w.py"]

    assert set(payload.keys()) == {
        "schema",
        "commit",
        "commit_parent",
        "base_commit",
        "base_matches_parent",
        "feature",
        "feature_text",
        "build",
        "commit_message",
        "hand_fixes",
        "files",
        "other_files_in_commit",
        "learned_events",
        "models",
    }

    assert payload["build"] == {
        "started_at": "2026-10-29 07:00:00.000000",
        "finished_at": "2026-10-29 07:05:00.000000",
        "success": True,
        "playbook_id": "acezero",
        "model": None,
    }
    assert payload["learned_events"] == []
    assert payload["models"] == {}


def test_build_payload_flags_commit_whose_parent_differs_from_snapshot_base_commit():
    # Regression coverage for the "A commit not directly on the build's base
    # is flagged" scenario. NOT a valid RED test: the current implementation
    # computes `base_commit is not None and base_commit == commit_parent`,
    # which already yields False for p1/p2, so this is expected to pass
    # against the existing code. It guards against a regression, not a
    # behaviour change.
    import acezero.utils.commit_delta as commit_delta_mod

    assert hasattr(commit_delta_mod, "build_payload"), (
        "commit_delta must export build_payload"
    )

    snapshot = {
        "feature": "features/w.feature",
        "base_commit": "p1",
        "started_at": "2026-10-29 07:00:00.000000",
        "finished_at": "2026-10-29 07:05:00.000000",
        "success": True,
        "playbook_id": "acezero",
        "model": None,
        "files": {"src/w.py": {"before": "x = 1\n", "after": "x = 2\n"}},
    }

    payload = commit_delta_mod.build_payload(
        snapshot,
        commit="c1",
        commit_parent="p2",
        commit_message="feat\n",
        committed={"src/w.py": "x = 2\n"},
        changed_in_commit={"src/w.py"},
        feature_text="Feature: W\n",
        events=[],
    )

    assert "base_matches_parent" in payload
    # Identity check: None, 0, "" or any other falsy value must fail.
    assert payload["base_matches_parent"] is False
    assert payload["base_commit"] == "p1"
    assert payload["commit_parent"] == "p2"
    assert payload["commit"] == "c1"


def test_learned_events_filters_by_playbook_window_and_type_in_id_order_with_parsed_payloads(
    tmp_path,
):
    import sqlite3

    import acezero.utils.commit_delta as commit_delta_mod

    db_path = tmp_path / "audit.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE audit_events ("
        "id INTEGER PRIMARY KEY, event_id TEXT, event_type TEXT, "
        "timestamp TEXT, playbook_id TEXT, actor_id TEXT, payload TEXT)"
    )
    rows = [
        (1, "e1", "PATTERN_LEARNED", "2026-10-29 07:00:00.000000", "acezero", "m/1", '{"bullet": "b1"}'),
        (2, "e2", "PATTERN_LEARNED", "2026-10-29 09:00:00.000000", "acezero", "m/1", '{"bullet": "b2"}'),
        (3, "e3", "PATTERN_LEARNED", "2026-10-29 07:30:00.000000", "other", "m/1", '{"bullet": "b3"}'),
        (4, "e4", "CYCLE_COMPLETED", "2026-10-29 07:45:00.000000", "acezero", "m/2", '{"cycle": 1}'),
        (5, "e5", "TEST_GENERATED", "2026-10-29 07:10:00.000000", "acezero", "m/1", '{"t": 1}'),
    ]
    conn.executemany(
        "INSERT INTO audit_events (id, event_id, event_type, timestamp, playbook_id, actor_id, payload) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    conn.close()

    assert hasattr(commit_delta_mod, "learned_events"), (
        "commit_delta must export learned_events"
    )

    result = commit_delta_mod.learned_events(
        db_path,
        "acezero",
        "2026-10-29 06:00:00.000000",
        "2026-10-29 08:00:00.000000",
    )

    assert isinstance(result, list)
    assert len(result) == 2
    assert result == [
        {
            "event_id": "e1",
            "event_type": "PATTERN_LEARNED",
            "timestamp": "2026-10-29 07:00:00.000000",
            "actor_id": "m/1",
            "payload": {"bullet": "b1"},
        },
        {
            "event_id": "e4",
            "event_type": "CYCLE_COMPLETED",
            "timestamp": "2026-10-29 07:45:00.000000",
            "actor_id": "m/2",
            "payload": {"cycle": 1},
        },
    ]
    assert all(isinstance(e["payload"], dict) for e in result)
    ids = [e["event_id"] for e in result]
    assert "e2" not in ids
    assert "e3" not in ids
    assert "e5" not in ids


def test_learned_events_missing_db_returns_exact_empty_list_and_creates_no_file(tmp_path):
    # Regression coverage for the "A missing audit database has no learned
    # events" scenario. NOT a valid RED test: the current implementation
    # returns [] early when Path(db_path).exists() is False, so this is
    # expected to pass against the existing code. It guards against a
    # regression (e.g. sqlite3.connect silently creating the file, or a
    # None/falsy return), not a behaviour change.
    import acezero.utils.commit_delta as commit_delta_mod

    assert hasattr(commit_delta_mod, "learned_events"), (
        "commit_delta must export learned_events"
    )

    db_path = tmp_path / "absent.db"
    assert not db_path.exists()

    result = commit_delta_mod.learned_events(db_path, "p", "a", "z")

    # Exact empty list: None, (), "" or any other falsy value must fail.
    assert result is not None
    assert type(result) is list
    assert result == []
    assert len(result) == 0

    # No SQLite file may be created as a side effect.
    assert not db_path.exists()
    assert not (tmp_path / "absent.db-journal").exists()
    assert not (tmp_path / "absent.db-wal").exists()

SHA = "0123456789abcdef"
WIDGET_SNAPSHOT = {
    "feature": "features/widget.feature",
    "base_commit": "p1",
    "started_at": "2026-10-29 06:00:00.000000",
    "finished_at": "2026-10-29 08:00:00.000000",
    "success": True,
    "playbook_id": "pb",
    "model": None,
    "files": {
        "src/widget.py": {"before": "x = 1\n", "after": "x = 2\n"},
        "tests/test_widget.py": {"before": None, "after": "def test_x(): pass\n"},
    },
}
COMMITTED = {
    "src/widget.py": "x = 3\n",
    "tests/test_widget.py": "def test_x(): pass\n",
    "features/widget.feature": "Feature: Widget\n",
}
MESSAGE = "feat: widget\n\nHand fixes: x is 3.\n"


@pytest.fixture
def ingest_project(tmp_path, monkeypatch):
    """A project with a widget snapshot, and git_reader reporting commit SHA."""
    project = tmp_path / "proj"
    runs = project / ".ace" / "runs"
    runs.mkdir(parents=True)
    (runs / "widget.snapshot.json").write_text(json.dumps(WIDGET_SNAPSHOT))
    monkeypatch.setattr(git_reader, "resolve_commit",
                        lambda repo, sha: SHA if sha == SHA else None)
    monkeypatch.setattr(git_reader, "commit_message",
                        lambda repo, sha: MESSAGE if sha == SHA else None)
    monkeypatch.setattr(git_reader, "commit_parent", lambda repo, sha: "p1")
    monkeypatch.setattr(git_reader, "changed_files",
                        lambda repo, sha: ["src/widget.py", "README.md"])
    monkeypatch.setattr(git_reader, "show_file", lambda repo, sha, path: COMMITTED.get(path))
    monkeypatch.setattr(git_reader, "renamed_files", lambda repo, sha: {})
    monkeypatch.setenv("AUDIT_DATABASE_URL", f"sqlite:///{tmp_path / 'absent.db'}")
    return project


def _learn(project, *flags, sha=SHA):
    args = _build_parser().parse_args(
        ["learn-from-commit", sha, "--feature", "features/widget.feature",
         "--project", str(project), *flags]
    )
    return cmd_learn_from_commit(args)


def test_learn_from_commit_writes_package_to_ingest_dir(ingest_project, capsys):
    assert _learn(ingest_project) == 0

    out_path = ingest_project / ".ace" / "ingest" / "0123456789ab_widget.json"
    text = out_path.read_text()
    assert text == json.dumps(json.loads(text), indent=2, sort_keys=True) + "\n"
    assert json.loads(text) == build_payload(
        WIDGET_SNAPSHOT,
        commit=SHA,
        commit_parent="p1",
        commit_message=MESSAGE,
        committed={"src/widget.py": "x = 3\n", "tests/test_widget.py": "def test_x(): pass\n"},
        changed_in_commit={"src/widget.py", "README.md"},
        feature_text="Feature: Widget\n",
        events=[],
    )
    assert str(out_path) in capsys.readouterr().out


def test_learn_from_commit_out_chooses_output_dir(ingest_project, tmp_path):
    out_dir = tmp_path / "elsewhere"

    assert _learn(ingest_project, "--out", str(out_dir)) == 0

    assert (out_dir / "0123456789ab_widget.json").exists()
    assert not (ingest_project / ".ace" / "ingest").exists()


def test_learn_from_commit_without_snapshot_is_an_error(ingest_project, capsys):
    (ingest_project / ".ace" / "runs" / "widget.snapshot.json").unlink()

    assert _learn(ingest_project) == 1

    assert "snapshot" in capsys.readouterr().err
    assert not (ingest_project / ".ace" / "ingest").exists()


def test_learn_from_commit_unknown_commit_is_an_error(ingest_project, capsys):
    assert _learn(ingest_project, sha="deadbeef") == 1

    assert "deadbeef" in capsys.readouterr().err
    assert not (ingest_project / ".ace" / "ingest").exists()


def test_learn_from_commit_touching_none_of_the_files_is_an_error(
    ingest_project, monkeypatch, capsys
):
    monkeypatch.setattr(git_reader, "changed_files", lambda repo, sha: ["README.md"])

    assert _learn(ingest_project) == 1

    assert "none of" in capsys.readouterr().err
    assert not (ingest_project / ".ace" / "ingest").exists()


def test_learn_from_commit_expands_short_sha_and_passes_full_sha_to_every_git_reader_call(
    ingest_project, monkeypatch
):
    full_sha = "0123456789abcdef0123456789abcdef01234567"
    short_sha = "0123456"
    seen_shas = []

    monkeypatch.setattr(
        git_reader,
        "resolve_commit",
        lambda repo, sha: full_sha if sha == short_sha else None,
    )

    def fake_commit_message(repo, sha):
        seen_shas.append(sha)
        return MESSAGE if sha == full_sha else None

    def fake_commit_parent(repo, sha):
        seen_shas.append(sha)
        return "p1" if sha == full_sha else None

    def fake_changed_files(repo, sha):
        seen_shas.append(sha)
        return ["src/widget.py", "README.md"] if sha == full_sha else None

    def fake_show_file(repo, sha, path):
        seen_shas.append(sha)
        return COMMITTED.get(path) if sha == full_sha else None

    monkeypatch.setattr(git_reader, "commit_message", fake_commit_message)
    monkeypatch.setattr(git_reader, "commit_parent", fake_commit_parent)
    monkeypatch.setattr(git_reader, "changed_files", fake_changed_files)
    monkeypatch.setattr(git_reader, "show_file", fake_show_file)

    exit_code = _learn(ingest_project, sha=short_sha)

    assert exit_code == 0

    out_path = ingest_project / ".ace" / "ingest" / "0123456789ab_widget.json"
    assert out_path.exists()
    payload = json.loads(out_path.read_text())
    assert payload["commit"] == full_sha

    assert len(seen_shas) > 0
    assert short_sha not in seen_shas
    assert all(sha == full_sha for sha in seen_shas)


def test_learned_events_carries_actor_id_of_the_model_that_made_the_event(tmp_path):
    import sqlite3

    import acezero.utils.commit_delta as commit_delta_mod

    assert hasattr(commit_delta_mod, "learned_events"), (
        "commit_delta must export learned_events"
    )

    db_path = tmp_path / "audit.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE audit_events ("
        "id INTEGER PRIMARY KEY, event_id TEXT, event_type TEXT, "
        "timestamp TEXT, playbook_id TEXT, actor_id TEXT, payload TEXT)"
    )
    conn.execute(
        "INSERT INTO audit_events "
        "(id, event_id, event_type, timestamp, playbook_id, actor_id, payload) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            1,
            "e1",
            "PATTERN_LEARNED",
            "2026-10-29 07:00:00.000000",
            "acezero",
            "openrouter/qwen/qwen3-coder",
            '{"bullet": "b1"}',
        ),
    )
    conn.commit()
    conn.close()

    result = commit_delta_mod.learned_events(
        db_path,
        "acezero",
        "2026-10-29 06:00:00.000000",
        "2026-10-29 08:00:00.000000",
    )

    assert isinstance(result, list)
    assert len(result) == 1
    event = result[0]
    assert event["event_id"] == "e1"
    assert "actor_id" in event, "learned_events must include each event's actor_id"
    assert event["actor_id"] == "openrouter/qwen/qwen3-coder"


def test_build_payload_models_key_is_summarize_models_of_events_crediting_b2_one_pass_and_one_bullet():
    import copy

    import acezero.utils.commit_delta as commit_delta_mod
    import acezero.utils.cycle_routing as cycle_routing_mod

    assert hasattr(commit_delta_mod, "build_payload"), (
        "commit_delta must export build_payload"
    )
    assert hasattr(cycle_routing_mod, "summarize_models"), (
        "acezero.utils.cycle_routing must export summarize_models"
    )

    snapshot = {
        "feature": "features/w.feature",
        "base_commit": "p1",
        "started_at": "2026-10-29 06:00:00.000000",
        "finished_at": "2026-10-29 08:00:00.000000",
        "success": True,
        "playbook_id": "acezero",
        "model": None,
        "files": {"src/w.py": {"before": "x = 1\n", "after": "x = 2\n"}},
    }
    events = [
        {
            "event_id": "e1",
            "event_type": "CYCLE_COMPLETED",
            "timestamp": "2026-10-29 07:00:00.000000",
            "actor_id": "b/2",
            "payload": {"attempt_models": ["a/1", "b/2"], "green_passed": True},
        },
        {
            "event_id": "e2",
            "event_type": "PATTERN_LEARNED",
            "timestamp": "2026-10-29 07:01:00.000000",
            "actor_id": "b/2",
            "payload": {"model": "b/2"},
        },
    ]

    expected = cycle_routing_mod.summarize_models(copy.deepcopy(events))

    payload = commit_delta_mod.build_payload(
        snapshot,
        commit="c1",
        commit_parent="p1",
        commit_message="feat\n",
        committed={"src/w.py": "x = 2\n"},
        changed_in_commit={"src/w.py"},
        feature_text="Feature: W\n",
        events=events,
    )

    assert payload["models"] == expected
    assert payload["models"] == {
        "a/1": {"attempts": 1, "passes": 0, "bullets_learned": 0},
        "b/2": {"attempts": 1, "passes": 1, "bullets_learned": 1},
    }
    assert payload["learned_events"] == events


# Hand-written: the spec's payload shape holds with no events too.


def test_build_payload_with_no_events_has_empty_models():
    import acezero.utils.commit_delta as commit_delta_mod

    snapshot = {
        "feature": "features/w.feature",
        "base_commit": "p1",
        "started_at": "2026-10-29 06:00:00.000000",
        "finished_at": "2026-10-29 08:00:00.000000",
        "success": True,
        "playbook_id": "acezero",
        "model": None,
        "files": {"src/w.py": {"before": "x = 1\n", "after": "x = 2\n"}},
    }
    payload = commit_delta_mod.build_payload(
        snapshot,
        commit="c1",
        commit_parent="p1",
        commit_message="feat\n",
        committed={"src/w.py": "x = 2\n"},
        changed_in_commit={"src/w.py"},
        feature_text="Feature: W\n",
        events=[],
    )
    assert payload["learned_events"] == []
    assert payload["models"] == {}


# --- Part 4: renamed files ---

RENAMED_SNAPSHOT = {
    **WIDGET_SNAPSHOT,
    "files": {
        "src/widget.py": WIDGET_SNAPSHOT["files"]["src/widget.py"],
        "tests/test_api_widget.py": {"before": None, "after": "def test_a(): pass\n"},
    },
}


def _renamed_payload(**overrides):
    kwargs = {
        "commit": SHA,
        "commit_parent": "p1",
        "commit_message": MESSAGE,
        "committed": {"src/widget.py": "x = 3\n", "tests/test_api_widget.py": "def test_b(): pass\n"},
        "changed_in_commit": {"src/widget.py", "tests/test_api_widget.py", "tests/test_widget.py"},
        "feature_text": "Feature: Widget\n",
        "events": [],
        "renamed": {"tests/test_api_widget.py": "tests/test_widget.py"},
        **overrides,
    }
    return build_payload(RENAMED_SNAPSHOT, **kwargs)


def _entry(payload, path):
    (entry,) = [e for e in payload["files"] if e["path"] == path]
    return entry


def test_a_renamed_file_is_paired_with_its_content_under_the_new_name():
    entry = _entry(_renamed_payload(), "tests/test_api_widget.py")

    assert entry["committed_path"] == "tests/test_widget.py"
    assert entry["committed"] == "def test_b(): pass\n"
    assert entry["human_delta"] == (
        "--- ace/tests/test_api_widget.py\n"
        "+++ commit/tests/test_widget.py\n"
        "@@ -1 +1 @@\n"
        "-def test_a(): pass\n"
        "+def test_b(): pass\n"
    )


def test_a_rename_target_is_not_another_file_in_the_commit():
    payload = _renamed_payload(
        changed_in_commit={"src/widget.py", "tests/test_api_widget.py",
                           "tests/test_widget.py", "README.md"},
        renamed={"tests/test_api_widget.py": "tests/test_widget.py", "docs/a.md": "docs/b.md"},
    )

    assert payload["other_files_in_commit"] == ["README.md"]
    assert {e["path"]: e["committed_path"] for e in payload["files"]} == {
        "src/widget.py": "src/widget.py",
        "tests/test_api_widget.py": "tests/test_widget.py",
    }


def test_a_file_kept_under_its_own_name_has_committed_path_equal_to_its_path():
    payload = build_payload(
        WIDGET_SNAPSHOT,
        commit=SHA,
        commit_parent="p1",
        commit_message=MESSAGE,
        committed={"src/widget.py": "x = 3\n", "tests/test_widget.py": "def test_x(): pass\n"},
        changed_in_commit={"src/widget.py"},
    )

    # Without renamed, and for a file committed as generated, too.
    assert [(e["path"], e["committed_path"]) for e in payload["files"]] == [
        ("src/widget.py", "src/widget.py"),
        ("tests/test_widget.py", "tests/test_widget.py"),
    ]


@pytest.fixture
def renamed_project(ingest_project, monkeypatch):
    (ingest_project / ".ace" / "runs" / "widget.snapshot.json").write_text(
        json.dumps(RENAMED_SNAPSHOT))
    shown = []
    committed = {**COMMITTED, "tests/test_widget.py": "def test_b(): pass\n"}

    def show_file(repo, sha, path):
        shown.append(path)
        return committed.get(path)

    monkeypatch.setattr(git_reader, "show_file", show_file)
    monkeypatch.setattr(git_reader, "renamed_files",
                        lambda repo, sha: {"tests/test_api_widget.py": "tests/test_widget.py"})
    monkeypatch.setattr(git_reader, "changed_files", lambda repo, sha: [
        "src/widget.py", "tests/test_api_widget.py", "tests/test_widget.py"])
    return ingest_project, shown


def _package(project):
    return json.loads((project / ".ace" / "ingest" / "0123456789ab_widget.json").read_text())


def test_learn_from_commit_reads_a_renamed_file_at_its_new_path(renamed_project):
    project, shown = renamed_project

    assert _learn(project) == 0

    assert "tests/test_widget.py" in shown
    assert "tests/test_api_widget.py" not in shown
    entry = _entry(_package(project), "tests/test_api_widget.py")
    assert entry["committed_path"] == "tests/test_widget.py"
    assert entry["committed"] == "def test_b(): pass\n"


def test_learn_from_commit_treats_a_failed_rename_lookup_as_no_renames(ingest_project, monkeypatch):
    monkeypatch.setattr(git_reader, "renamed_files", lambda repo, sha: None)

    assert _learn(ingest_project) == 0

    assert all(e["committed_path"] == e["path"] for e in _package(ingest_project)["files"])


# Hand-written: a commit that touches only a rename target still counts.
def test_a_commit_that_changes_only_a_rename_target_is_packaged(renamed_project, monkeypatch):
    project, _ = renamed_project
    monkeypatch.setattr(git_reader, "changed_files", lambda repo, sha: ["tests/test_widget.py"])

    assert _learn(project) == 0


def test_learn_from_commit_explicit_rename_overrides_git_detected_rename(
    renamed_project, monkeypatch
):
    project, _ = renamed_project
    monkeypatch.setattr(
        git_reader,
        "renamed_files",
        lambda repo, sha: {"tests/test_api_widget.py": "tests/test_other.py"},
    )

    assert _learn(
        project,
        "--renamed",
        "tests/test_api_widget.py=tests/test_widget.py",
    ) == 0

    entry = _entry(_package(project), "tests/test_api_widget.py")
    assert entry["committed_path"] == "tests/test_widget.py"
    assert entry["committed"] == "def test_b(): pass\n"


def test_learn_from_commit_rejects_renamed_old_path_not_in_snapshot(
    ingest_project, capsys
):
    assert _learn(
        ingest_project,
        "--renamed",
        "tests/nope.py=tests/test_widget.py",
    ) == 1

    assert capsys.readouterr().err == (
        "error: --renamed OLD 'tests/nope.py' is not one of the build's files: "
        "src/widget.py, tests/test_widget.py\n"
    )
    assert not (ingest_project / ".ace" / "ingest").exists()


def test_learn_from_commit_message_failure_names_typed_short_sha_and_writes_nothing(
    ingest_project, monkeypatch, capsys
):
    short_sha = "0123456"
    full_sha = "0123456789abcdef0123456789abcdef01234567"
    monkeypatch.setattr(
        git_reader, "resolve_commit",
        lambda repo, sha: full_sha if sha == short_sha else None,
    )
    monkeypatch.setattr(git_reader, "commit_message", lambda repo, sha: None)

    assert _learn(ingest_project, sha=short_sha) == 1

    assert short_sha in capsys.readouterr().err
    assert not (ingest_project / ".ace" / "ingest").exists()


def test_learn_from_commit_rejects_explicit_rename_target_absent_from_commit(
    ingest_project, monkeypatch, capsys
):
    monkeypatch.setattr(git_reader, "renamed_files", lambda repo, sha: {})
    monkeypatch.setattr(
        git_reader, "changed_files", lambda repo, sha: ["src/widget.py", "tests/missing.py"]
    )

    assert _learn(
        ingest_project,
        "--renamed",
        "tests/test_widget.py=tests/missing.py",
    ) == 1

    assert capsys.readouterr().err == (
        f"error: --renamed NEW 'tests/missing.py' is not in commit {SHA}\n"
    )
    assert not (ingest_project / ".ace" / "ingest").exists()


def test_learn_from_commit_explicit_rename_counts_target_only_change_as_build_file(
    renamed_project, monkeypatch
):
    project, shown = renamed_project
    monkeypatch.setattr(git_reader, "renamed_files", lambda repo, sha: {})
    monkeypatch.setattr(git_reader, "changed_files", lambda repo, sha: ["tests/test_widget.py"])

    assert _learn(
        project,
        "--renamed",
        "tests/test_api_widget.py=tests/test_widget.py",
    ) == 0

    entry = _entry(_package(project), "tests/test_api_widget.py")
    assert "tests/test_widget.py" in shown
    assert entry["committed_path"] == "tests/test_widget.py"
    assert entry["committed"] == "def test_b(): pass\n"
    assert "tests/test_widget.py" not in _package(project)["other_files_in_commit"]


def test_explicit_rename_override_excludes_target_when_only_target_and_readme_changed(
    renamed_project, monkeypatch
):
    project, shown = renamed_project
    monkeypatch.setattr(
        git_reader,
        "renamed_files",
        lambda repo, sha: {"tests/test_api_widget.py": "tests/test_other.py"},
    )
    monkeypatch.setattr(
        git_reader, "changed_files", lambda repo, sha: ["tests/test_widget.py", "README.md"]
    )

    assert _learn(
        project,
        "--renamed",
        "tests/test_api_widget.py=tests/test_widget.py",
    ) == 0

    payload = _package(project)
    entry = _entry(payload, "tests/test_api_widget.py")
    assert "tests/test_widget.py" in shown
    assert "tests/test_api_widget.py" not in shown
    assert entry["committed_path"] == "tests/test_widget.py"
    assert entry["committed"] == "def test_b(): pass\n"
    assert payload["other_files_in_commit"] == ["README.md"]


def test_learn_from_commit_explicit_rename_overrides_conflict_and_preserves_other_git_rename(
    renamed_project, monkeypatch
):
    project, shown = renamed_project
    monkeypatch.setattr(
        git_reader,
        "renamed_files",
        lambda repo, sha: {
            "src/widget.py": "src/widget_impl.py",
            "tests/test_api_widget.py": "tests/test_other.py",
        },
    )
    monkeypatch.setattr(
        git_reader,
        "changed_files",
        lambda repo, sha: [
            "src/widget_impl.py",
            "tests/test_widget.py",
            "README.md",
        ],
    )
    committed = {
        "src/widget_impl.py": "x = 4\n",
        "tests/test_widget.py": "def test_b(): pass\n",
    }

    def show_file(repo, sha, path):
        shown.append(path)
        return committed.get(path)

    monkeypatch.setattr(git_reader, "show_file", show_file)

    assert _learn(
        project,
        "--renamed",
        "tests/test_api_widget.py=tests/test_widget.py",
    ) == 0

    payload = _package(project)
    source_entry = _entry(payload, "src/widget.py")
    test_entry = _entry(payload, "tests/test_api_widget.py")
    assert source_entry["committed_path"] == "src/widget_impl.py"
    assert source_entry["committed"] == "x = 4\n"
    assert test_entry["committed_path"] == "tests/test_widget.py"
    assert test_entry["committed"] == "def test_b(): pass\n"
    assert "src/widget_impl.py" in shown
    assert "tests/test_widget.py" in shown
    assert "tests/test_api_widget.py" not in shown
    assert payload["other_files_in_commit"] == ["README.md"]


def test_learn_from_commit_accepts_multiple_explicit_rename_pairs(
    renamed_project, monkeypatch
):
    project, shown = renamed_project
    snapshot = {
        **RENAMED_SNAPSHOT,
        "files": {
            **RENAMED_SNAPSHOT["files"],
            "tests/test_old.py": {"before": None, "after": "def test_old(): pass\n"},
        },
    }
    (project / ".ace" / "runs" / "widget.snapshot.json").write_text(
        json.dumps(snapshot)
    )
    committed = {
        "tests/test_widget.py": "def test_b(): pass\n",
        "tests/test_new.py": "def test_new(): pass\n",
    }

    def show_file(repo, sha, path):
        shown.append(path)
        return committed.get(path)

    monkeypatch.setattr(git_reader, "renamed_files", lambda repo, sha: {})
    monkeypatch.setattr(
        git_reader,
        "changed_files",
        lambda repo, sha: ["tests/test_widget.py", "tests/test_new.py"],
    )
    monkeypatch.setattr(git_reader, "show_file", show_file)

    assert _learn(
        project,
        "--renamed",
        "tests/test_api_widget.py=tests/test_widget.py",
        "--renamed",
        "tests/test_old.py=tests/test_new.py",
    ) == 0

    payload = _package(project)
    assert _entry(payload, "tests/test_api_widget.py")["committed_path"] == "tests/test_widget.py"
    assert _entry(payload, "tests/test_api_widget.py")["committed"] == committed["tests/test_widget.py"]
    assert _entry(payload, "tests/test_old.py")["committed_path"] == "tests/test_new.py"
    assert _entry(payload, "tests/test_old.py")["committed"] == committed["tests/test_new.py"]
    assert "tests/test_widget.py" in shown
    assert "tests/test_new.py" in shown
    assert payload["other_files_in_commit"] == []


def test_learn_from_commit_rejects_renamed_value_without_equals(renamed_project, capsys):
    project, _ = renamed_project

    assert _learn(project, "--renamed", "tests/test_widget.py") == 1
    assert capsys.readouterr().err == (
        "error: --renamed needs OLD=NEW, got 'tests/test_widget.py'\n"
    )
    assert not (project / ".ace" / "ingest").exists()


def test_learn_from_commit_rejects_explicit_rename_with_empty_new_path(ingest_project, capsys):
    project = ingest_project

    assert _learn(project, "--renamed", "tests/test_api_widget.py=") == 1
    assert capsys.readouterr().err == (
        "error: --renamed needs OLD=NEW, got 'tests/test_api_widget.py='\n"
    )
    assert not (project / ".ace" / "ingest").exists()


def test_learn_from_commit_rejects_empty_rename_before_unresolved_commit(
    ingest_project, monkeypatch, capsys
):
    snapshot = {
        "feature": "features/widget.feature",
        "base_commit": "p1",
        "started_at": "2026-10-29 06:00:00.000000",
        "finished_at": "2026-10-29 08:00:00.000000",
        "success": True,
        "playbook_id": "pb",
        "model": None,
        "files": {
            "src/widget.py": {"before": None, "after": "x = 1\n"},
            "tests/test_api_widget.py": {"before": None, "after": "def test_x(): pass\n"},
        },
    }
    (ingest_project / ".ace" / "runs" / "widget.snapshot.json").write_text(
        json.dumps(snapshot)
    )
    monkeypatch.setattr(git_reader, "resolve_commit", lambda repo, sha: None)

    assert _learn(
        ingest_project, "--renamed", "tests/test_api_widget.py="
    ) == 1
    assert capsys.readouterr().err == (
        "error: --renamed needs OLD=NEW, got 'tests/test_api_widget.py='\n"
    )
    assert not (ingest_project / ".ace" / "ingest").exists()


def test_learn_from_commit_rejects_unknown_renamed_old_path_before_unresolved_commit(
    ingest_project, monkeypatch, capsys
):
    snapshot = {
        **WIDGET_SNAPSHOT,
        "files": {
            "src/widget.py": {"before": None, "after": "x = 1\n"},
            "tests/test_api_widget.py": {
                "before": None,
                "after": "def test_x(): pass\n",
            },
        },
    }
    (ingest_project / ".ace" / "runs" / "widget.snapshot.json").write_text(
        json.dumps(snapshot)
    )
    monkeypatch.setattr(git_reader, "resolve_commit", lambda repo, sha: None)

    assert _learn(
        ingest_project, "--renamed", "tests/nope.py=tests/test_widget.py"
    ) == 1
    assert capsys.readouterr().err == (
        "error: --renamed OLD 'tests/nope.py' is not one of the build's files: "
        "src/widget.py, tests/test_api_widget.py\n"
    )
    assert not (ingest_project / ".ace" / "ingest").exists()


def test_learn_from_commit_rejects_explicit_rename_with_empty_old_path(ingest_project, capsys):
    assert _learn(ingest_project, "--renamed", "=tests/test_widget.py") == 1
    assert capsys.readouterr().err == (
        "error: --renamed needs OLD=NEW, got '=tests/test_widget.py'\n"
    )
    assert not (ingest_project / ".ace" / "ingest").exists()
