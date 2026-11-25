# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for the build snapshot `ace tdd` writes (features/commit_delta.feature,
part 1): acezero/cli/main.py::_build_feature.

Kept apart from tests/test_commit_delta.py because these patch
acezero.cli.factory.build_agent, and acezero.cli.factory cannot be imported inside
ACE's sandbox (its import chain needs scipy, which the harness image lacks);
the sandbox runs a feature's whole test file, so one unimportable seam there
fails every GREEN. git_reader is patched; no real git runs.
"""
import json
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest

from acezero.cli.main import _build_parser, cmd_tdd
from acezero.utils import git_reader
from acezero.utils.commit_delta import generated_patch


@pytest.fixture
def project(tmp_path, monkeypatch):
    project = tmp_path / "proj"
    (project / "features").mkdir(parents=True)
    (project / "src").mkdir()
    (project / "tests").mkdir()
    (project / "features" / "widget.feature").write_text(
        "Feature: Widget\n\n  Scenario: S\n    Given a widget\n    Then it works\n"
    )
    (project / "src" / "widget.py").write_text("x = 1\n")
    monkeypatch.setattr(git_reader, "head_commit", lambda repo: "abc123")
    return project


def _stub_handle(project, writes, success=True):
    """A handle whose build writes `writes` ({relative path: content})."""
    def build(feature_path, **kwargs):
        for rel, content in writes.items():
            (project / rel).write_text(content)
        return MagicMock(success=success, iterations=1, scenario_outcomes=None)

    handle = MagicMock(routing=None)
    handle.file_paths_for.return_value = (
        project / "tests" / "test_widget.py", project / "src" / "widget.py",
    )
    handle.build_from_feature.side_effect = build
    return handle


def _tdd(project, handle, *flags):
    args = _build_parser().parse_args(
        ["tdd", "--project", str(project), "--feature", "features/widget.feature",
         "--no-learn", *flags]
    )
    with patch("acezero.cli.factory.build_agent", return_value=handle):
        return cmd_tdd(args)


def _snapshot(project):
    return json.loads((project / ".ace" / "runs" / "widget.snapshot.json").read_text())


def test_build_snapshots_its_files_before_and_after(project):
    handle = _stub_handle(project, {
        "src/widget.py": "x = 2\n", "tests/test_widget.py": "def test_x(): pass\n",
    })

    assert _tdd(project, handle) == 0

    snapshot = _snapshot(project)
    assert snapshot["files"] == {
        "src/widget.py": {"before": "x = 1\n", "after": "x = 2\n"},
        "tests/test_widget.py": {"before": None, "after": "def test_x(): pass\n"},
    }
    assert snapshot["base_commit"] == "abc123"
    assert snapshot["success"] is True
    assert snapshot["feature"] == "features/widget.feature"
    fmt = "%Y-%m-%d %H:%M:%S.%f"
    datetime.strptime(snapshot["started_at"], fmt)
    datetime.strptime(snapshot["finished_at"], fmt)
    assert snapshot["started_at"] <= snapshot["finished_at"]


def test_snapshot_records_playbook_and_model_in_sorted_json(project):
    handle = _stub_handle(project, {"src/widget.py": "x = 2\n"})

    _tdd(project, handle, "--playbook-id", "pb", "--model", "claude-cli/opus")

    text = (project / ".ace" / "runs" / "widget.snapshot.json").read_text()
    snapshot = json.loads(text)
    assert snapshot["playbook_id"] == "pb"
    assert snapshot["model"] == "claude-cli/opus"
    assert text == json.dumps(snapshot, indent=2, sort_keys=True) + "\n"


def test_edit_files_are_snapshotted_too(project):
    (project / "src" / "cli.py").write_text("a = 1\n")
    handle = _stub_handle(project, {"src/cli.py": "a = 2\n"})

    _tdd(project, handle, "--edit", "src/cli.py")

    assert _snapshot(project)["files"]["src/cli.py"] == {"before": "a = 1\n", "after": "a = 2\n"}


def test_failed_build_is_still_snapshotted(project):
    handle = _stub_handle(project, {"src/widget.py": "x = 2\n"}, success=False)

    assert _tdd(project, handle) == 1

    snapshot = _snapshot(project)
    assert snapshot["success"] is False
    assert snapshot["files"]["src/widget.py"]["after"] == "x = 2\n"


def test_build_writes_patch_of_what_ace_changed(project):
    handle = _stub_handle(project, {
        "src/widget.py": "x = 2\n", "tests/test_widget.py": "def test_x(): pass\n",
    })

    _tdd(project, handle)

    patch_text = (project / ".ace" / "runs" / "widget.patch").read_text()
    assert patch_text == generated_patch(_snapshot(project)["files"])
    assert "--- a/src/widget.py" in patch_text
    assert "+++ b/src/widget.py" in patch_text
    assert "--- /dev/null" in patch_text


def test_skip_passed_with_nothing_to_build_writes_no_snapshot(project):
    runs = project / ".ace" / "runs"
    runs.mkdir(parents=True)
    (runs / "widget.json").write_text(json.dumps(
        {"feature": "features/widget.feature", "scenarios": {"S": "passed"}}
    ))
    handle = _stub_handle(project, {"src/widget.py": "x = 2\n"})

    assert _tdd(project, handle, "--skip-passed") == 0

    handle.build_from_feature.assert_not_called()
    assert not (runs / "widget.snapshot.json").exists()
    assert not (runs / "widget.patch").exists()


def test_build_that_raises_writes_no_snapshot(project):
    handle = _stub_handle(project, {})
    handle.build_from_feature.side_effect = RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        _tdd(project, handle)

    assert not (project / ".ace" / "runs" / "widget.snapshot.json").exists()
    assert not (project / ".ace" / "runs" / "widget.patch").exists()


# features/build_report_cli.feature part 2 (hand-written): the build's
# totals are kept in its snapshot and printed.


def _audit_rows(rows):
    """Write CYCLE_COMPLETED rows into the per-test audit DB (conftest)."""
    import os
    import sqlite3
    from pathlib import Path

    db = Path(os.environ["AUDIT_DATABASE_URL"].removeprefix("sqlite:///"))
    db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS audit_events (id INTEGER PRIMARY KEY, event_id TEXT, "
            "event_type TEXT, timestamp TEXT, actor_id TEXT, playbook_id TEXT, payload TEXT)"
        )
        for timestamp, playbook_id, payload in rows:
            conn.execute(
                "INSERT INTO audit_events (event_id, event_type, timestamp, actor_id, "
                "playbook_id, payload) VALUES (?, 'CYCLE_COMPLETED', ?, 'm', ?, ?)",
                (timestamp, timestamp, playbook_id, json.dumps(payload)),
            )


def test_snapshot_holds_the_totals_of_the_builds_own_cycles(project, monkeypatch, capsys):
    from acezero.utils import commit_delta

    cycle = {"success": True, "green_attempts": 1, "input_tokens": 1000, "output_tokens": 200,
             "llm_calls": 2, "priced_calls": 2, "cost_usd": 0.01}

    def build(feature_path, **kwargs):
        # Written during the build, so inside its window; one far outside it.
        _audit_rows([(commit_delta.now_timestamp(), "pb", cycle),
                     ("2000-01-01 00:00:00.000000", "pb", cycle)])
        return MagicMock(success=True, iterations=1, scenario_outcomes=None)

    handle = _stub_handle(project, {})
    handle.build_from_feature.side_effect = build

    _tdd(project, handle, "--playbook-id", "pb")

    totals = _snapshot(project)["totals"]
    assert (totals["cycles"], totals["passed"], totals["cost_usd"]) == (1, 1, 0.01)
    assert totals["cost_complete"] is True
    assert ("    cost:            1 cycle (1 passed, 0 already satisfied, 0 failed), "
            "1 GREEN attempt, 1200 tokens, $0.0100") in capsys.readouterr().out


def test_a_build_with_no_audit_database_still_has_totals(project, capsys):
    _tdd(project, _stub_handle(project, {"src/widget.py": "x = 2\n"}))

    totals = _snapshot(project)["totals"]
    assert totals["cycles"] == 0
    assert totals["cost_usd"] is None
    assert "    cost:            0 cycles (0 passed" in capsys.readouterr().out
