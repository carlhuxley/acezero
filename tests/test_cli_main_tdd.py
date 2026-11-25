# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for `ace tdd` (acezero/cli/main.py::cmd_tdd).

build_agent() is patched throughout -- these tests check cmd_tdd's own
control flow (path resolution, error handling, handle lifecycle), not the
sandboxed engine itself (covered by tests/test_cli_factory.py).
"""
import argparse
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from acezero.cli.main import cmd_tdd

needs_dashboard = pytest.mark.skipif(
    find_spec("textual") is None, reason="needs the dashboard extra (textual)"
)


def _args(**overrides):
    defaults = {
        "project": Path("."),
        "feature": None,
        "requirement": None,
        "model": None,
        "playbook_id": None,
        "max_iterations": None,
        "no_learn": False,
        "keep_going": False,
        "diff_editing": False,
        "edit": [],
        "impl": None,
        "watch": False,
        "verbose": False,
    }
    defaults.update(overrides)
    return argparse.Namespace(**defaults)


@pytest.fixture
def project(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "features").mkdir()
    feature = tmp_path / "features" / "login.feature"
    feature.write_text("Feature: User login\n\n  Scenario: ok\n    Given a user\n")
    return tmp_path


def _stub_handle(success=True, iterations=2):
    handle = MagicMock()
    handle.build_from_feature.return_value = MagicMock(success=success, iterations=iterations)
    handle.file_paths_for.return_value = (Path("tests/test_login.py"), Path("src/login.py"))
    return handle


class TestErrorPaths:
    def test_missing_project_dir_returns_1(self, tmp_path, capsys):
        rc = cmd_tdd(_args(project=tmp_path / "does_not_exist"))
        assert rc == 1
        assert "not found" in capsys.readouterr().err

    def test_no_feature_files_returns_1(self, tmp_path, capsys):
        (tmp_path / "src").mkdir()
        (tmp_path / "tests").mkdir()
        rc = cmd_tdd(_args(project=tmp_path))
        assert rc == 1
        assert "no .feature files found" in capsys.readouterr().err

    def test_explicit_missing_feature_file_returns_1(self, project, capsys):
        rc = cmd_tdd(_args(project=project, feature=Path("nope.feature")))
        assert rc == 1
        assert "feature file not found" in capsys.readouterr().err


class TestSuccessPath:
    def test_builds_from_discovered_feature(self, project):
        with patch("acezero.cli.factory.build_agent", return_value=_stub_handle()) as build_agent:
            rc = cmd_tdd(_args(project=project))
        assert rc == 0
        build_agent.assert_called_once()
        _, kwargs = build_agent.call_args
        assert kwargs["skip_learn"] is False

    def test_no_learn_flag_forwarded(self, project):
        with patch("acezero.cli.factory.build_agent", return_value=_stub_handle()) as build_agent:
            cmd_tdd(_args(project=project, no_learn=True))
        _, kwargs = build_agent.call_args
        assert kwargs["skip_learn"] is True

    def test_diff_editing_flag_sets_config_before_build_agent(self, project):
        with patch("acezero.cli.factory.build_agent", return_value=_stub_handle()) as build_agent:
            cmd_tdd(_args(project=project, diff_editing=True))
        config = build_agent.call_args.args[0]
        assert config.diff_editing is True

    def test_no_diff_editing_flag_leaves_config_default(self, project):
        with patch("acezero.cli.factory.build_agent", return_value=_stub_handle()) as build_agent:
            cmd_tdd(_args(project=project))
        config = build_agent.call_args.args[0]
        assert config.diff_editing is False

    def test_requirement_override_forwarded_to_handle(self, project):
        handle = _stub_handle()
        with patch("acezero.cli.factory.build_agent", return_value=handle):
            cmd_tdd(_args(project=project, requirement="custom text"))
        _, kwargs = handle.build_from_feature.call_args
        assert kwargs["requirement"] == "custom text"

    def test_incomplete_result_returns_1(self, project):
        with patch("acezero.cli.factory.build_agent", return_value=_stub_handle(success=False)):
            rc = cmd_tdd(_args(project=project))
        assert rc == 1

    def test_handle_is_stopped_after_success(self, project):
        handle = _stub_handle()
        with patch("acezero.cli.factory.build_agent", return_value=handle):
            cmd_tdd(_args(project=project))
        handle.stop.assert_called_once()

    def test_handle_is_stopped_even_if_build_raises(self, project):
        handle = _stub_handle()
        handle.build_from_feature.side_effect = RuntimeError("container boom")
        with patch("acezero.cli.factory.build_agent", return_value=handle):
            with pytest.raises(RuntimeError):
                cmd_tdd(_args(project=project))
        handle.stop.assert_called_once()

    def test_explicit_feature_path_relative_to_project(self, project):
        with patch("acezero.cli.factory.build_agent", return_value=_stub_handle()) as build_agent:
            rc = cmd_tdd(_args(project=project, feature=Path("features/login.feature")))
        assert rc == 0
        build_agent.assert_called_once()

    def test_explicit_feature_path_outside_project_does_not_crash(self, project, tmp_path_factory):
        # Regression: found live -- running `ace tdd --project <scratch dir>
        # --feature <real repo's spec>` (building into a throwaway
        # directory from a real project's spec, without touching that real
        # project) crashed with ValueError on the summary print's
        # features[0].relative_to(project_root), since the feature file is
        # deliberately outside project_root. That's display-only and must
        # never fail the build.
        outside_dir = tmp_path_factory.mktemp("outside_project")
        outside_feature = outside_dir / "login.feature"
        outside_feature.write_text("Feature: User login\n\n  Scenario: ok\n    Given a user\n")

        with patch("acezero.cli.factory.build_agent", return_value=_stub_handle()) as build_agent:
            rc = cmd_tdd(_args(project=project, feature=outside_feature))
        assert rc == 0
        build_agent.assert_called_once()


class TestModelOverride:
    def test_model_ref_forwarded_to_build_agent(self, project):
        with patch("acezero.cli.factory.build_agent", return_value=_stub_handle()) as build_agent:
            rc = cmd_tdd(_args(project=project, model="openrouter/qwen/qwen3-coder"))
        assert rc == 0
        _, kwargs = build_agent.call_args
        assert kwargs["model_ref"] == "openrouter/qwen/qwen3-coder"

    def test_no_model_flag_passes_none(self, project):
        with patch("acezero.cli.factory.build_agent", return_value=_stub_handle()) as build_agent:
            cmd_tdd(_args(project=project))
        _, kwargs = build_agent.call_args
        assert kwargs["model_ref"] is None

    def test_bad_model_ref_is_rejected_before_building(self, project, capsys):
        with patch("acezero.cli.factory.build_agent") as build_agent:
            rc = cmd_tdd(_args(project=project, model="qwen/qwen3-coder"))  # missing provider
        assert rc == 1
        build_agent.assert_not_called()
        assert "unknown provider" in capsys.readouterr().err

    def test_model_ref_without_slash_is_rejected(self, project, capsys):
        with patch("acezero.cli.factory.build_agent") as build_agent:
            rc = cmd_tdd(_args(project=project, model="justqwen"))
        assert rc == 1
        build_agent.assert_not_called()
        assert "<provider>/<model>" in capsys.readouterr().err


class TestMultiFeature:
    @pytest.fixture
    def multi_project(self, tmp_path):
        (tmp_path / "src").mkdir()
        (tmp_path / "tests").mkdir()
        feats = tmp_path / "features"
        feats.mkdir()
        (feats / "db.feature").write_text("Feature: DB\n\n  Scenario: s\n    Given x\n")
        (feats / "auth.feature").write_text(
            "@depends_on(db)\nFeature: Auth\n\n  Scenario: s\n    Given x\n"
        )
        (feats / "api.feature").write_text(
            "@depends_on(auth, db)\nFeature: API\n\n  Scenario: s\n    Given x\n"
        )
        return tmp_path

    def _paths_for(self, feature_path):
        stem = Path(feature_path).stem
        return (Path(f"tests/test_{stem}.py"), Path(f"src/{stem}.py"))

    def test_builds_every_feature_in_dependency_order(self, multi_project):
        handle = _stub_handle()
        handle.file_paths_for.side_effect = self._paths_for
        built = []
        handle.build_from_feature.side_effect = lambda fp, requirement=None, only_scenarios=None: (
            built.append(Path(fp).stem) or MagicMock(success=True, iterations=1)
        )
        with patch("acezero.cli.factory.build_agent", return_value=handle):
            rc = cmd_tdd(_args(project=multi_project))
        assert rc == 0
        assert built == ["db", "auth", "api"]

    def test_lexical_order_when_no_depends_on_tags(self, tmp_path):
        (tmp_path / "src").mkdir()
        (tmp_path / "tests").mkdir()
        feats = tmp_path / "features"
        feats.mkdir()
        for name in ("charlie", "alpha", "bravo"):
            (feats / f"{name}.feature").write_text(
                f"Feature: {name}\n\n  Scenario: s\n    Given x\n"
            )
        handle = _stub_handle()
        handle.file_paths_for.side_effect = self._paths_for
        built = []
        handle.build_from_feature.side_effect = lambda fp, requirement=None, only_scenarios=None: (
            built.append(Path(fp).stem) or MagicMock(success=True, iterations=1)
        )
        with patch("acezero.cli.factory.build_agent", return_value=handle):
            cmd_tdd(_args(project=tmp_path))
        assert built == ["alpha", "bravo", "charlie"]

    def test_stops_at_first_failure_by_default(self, multi_project):
        handle = _stub_handle()
        handle.file_paths_for.side_effect = self._paths_for
        built = []

        def build(fp, requirement=None, only_scenarios=None):
            stem = Path(fp).stem
            built.append(stem)
            return MagicMock(success=(stem != "db"), iterations=1)

        handle.build_from_feature.side_effect = build
        with patch("acezero.cli.factory.build_agent", return_value=handle):
            rc = cmd_tdd(_args(project=multi_project))
        assert rc == 1
        assert built == ["db"]  # auth/api never attempted

    def test_keep_going_builds_the_rest(self, multi_project):
        handle = _stub_handle()
        handle.file_paths_for.side_effect = self._paths_for
        built = []

        def build(fp, requirement=None, only_scenarios=None):
            stem = Path(fp).stem
            built.append(stem)
            return MagicMock(success=(stem != "db"), iterations=1)

        handle.build_from_feature.side_effect = build
        with patch("acezero.cli.factory.build_agent", return_value=handle):
            rc = cmd_tdd(_args(project=multi_project, keep_going=True))
        assert rc == 1
        assert built == ["db", "auth", "api"]

    def test_per_feature_playbook_scoping(self, multi_project):
        seen_playbook_ids = []
        handle = _stub_handle()
        handle.file_paths_for.side_effect = self._paths_for

        def fake_build_agent(config, skip_learn=False, model_ref=None):
            seen_playbook_ids.append(config.playbook_id)
            return handle

        with patch("acezero.cli.factory.build_agent", side_effect=fake_build_agent):
            cmd_tdd(_args(project=multi_project))
        assert seen_playbook_ids == [
            f"{multi_project.name}_db",
            f"{multi_project.name}_auth",
            f"{multi_project.name}_api",
        ]

    def test_cycle_is_reported(self, tmp_path, capsys):
        (tmp_path / "src").mkdir()
        (tmp_path / "tests").mkdir()
        feats = tmp_path / "features"
        feats.mkdir()
        (feats / "a.feature").write_text("@depends_on(b)\nFeature: A\n\n  Scenario: s\n    Given x\n")
        (feats / "b.feature").write_text("@depends_on(a)\nFeature: B\n\n  Scenario: s\n    Given x\n")
        rc = cmd_tdd(_args(project=tmp_path))
        assert rc == 1
        assert "cycle" in capsys.readouterr().err

    def test_unknown_dependency_is_reported(self, tmp_path, capsys):
        (tmp_path / "src").mkdir()
        (tmp_path / "tests").mkdir()
        feats = tmp_path / "features"
        feats.mkdir()
        (feats / "a.feature").write_text("@depends_on(ghost)\nFeature: A\n\n  Scenario: s\n    Given x\n")
        rc = cmd_tdd(_args(project=tmp_path))
        assert rc == 1
        assert "unknown node" in capsys.readouterr().err


class TestWatchFlag:
    """--watch inverts control: the dashboard becomes the foreground
    process and the normal build runs as a background worker inside it --
    never a spawned subprocess fighting for the TTY (see acezero/ui/dashboard.py)."""

    @needs_dashboard
    def test_watch_dispatches_to_run_dashboard_with_worker(self, project):
        with patch("acezero.ui.dashboard.run_dashboard_with_worker", return_value=0) as mock_run:
            rc = cmd_tdd(_args(project=project, watch=True))
        assert rc == 0
        mock_run.assert_called_once()
        _, kwargs = mock_run.call_args
        assert kwargs["project_root"] == project

    @needs_dashboard
    def test_watch_passes_the_real_build_as_the_worker_function(self, project):
        with patch("acezero.ui.dashboard.run_dashboard_with_worker") as mock_run:
            cmd_tdd(_args(project=project, watch=True))
        build_fn = mock_run.call_args.args[0]
        with patch("acezero.cli.factory.build_agent", return_value=_stub_handle()) as build_agent:
            result = build_fn()
        build_agent.assert_called_once()
        assert result == 0

    @needs_dashboard
    def test_no_watch_never_imports_the_dashboard(self, project):
        with patch("acezero.cli.factory.build_agent", return_value=_stub_handle()), \
             patch("acezero.ui.dashboard.run_dashboard_with_worker") as mock_run:
            cmd_tdd(_args(project=project))
        mock_run.assert_not_called()

    def test_watch_without_the_dashboard_extra_reports_a_clear_error(self, project, capsys):
        import builtins
        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == "acezero.ui.dashboard":
                raise ImportError("No module named 'textual'")
            return real_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=fake_import):
            rc = cmd_tdd(_args(project=project, watch=True))
        assert rc == 1
        assert "dashboard' extra" in capsys.readouterr().err


class TestProjectRootBroadcasting:
    """Regression: set_project_root() must be called with the REAL
    resolved --project before any build logic runs, so broadcast_event()
    calls anywhere in the process (which carry no project_root of their
    own) reach the right socket -- found live, running ace tdd from a
    different CWD than --project, where this was silently missing."""

    def test_run_tdd_build_sets_the_broadcaster_project_root(self, project):
        with patch("acezero.cli.factory.build_agent", return_value=_stub_handle()), \
             patch("acezero.ui.broadcaster.set_project_root") as mock_set:
            cmd_tdd(_args(project=project))
        mock_set.assert_called_once_with(project.resolve())


class TestEditFlag:
    """#64: `--edit FILE` makes multi-file GREEN patching reachable from the
    CLI -- previously nothing outside the pods ever set extra_target_files."""

    def test_edit_files_resolved_against_project_and_imply_diff_editing(self, project):
        (project / "src" / "existing.py").write_text("X = 1\n")
        with patch("acezero.cli.factory.build_agent", return_value=_stub_handle()) as build_agent:
            cmd_tdd(_args(project=project, edit=[Path("src/existing.py")]))
        config = build_agent.call_args.args[0]
        assert config.edit_files == [(project / "src" / "existing.py").resolve()]
        assert config.diff_editing is True

    def test_no_edit_flag_leaves_edit_files_empty(self, project):
        with patch("acezero.cli.factory.build_agent", return_value=_stub_handle()) as build_agent:
            cmd_tdd(_args(project=project))
        assert build_agent.call_args.args[0].edit_files == []

    def test_missing_edit_file_is_rejected_before_building(self, project, capsys):
        with patch("acezero.cli.factory.build_agent") as build_agent:
            rc = cmd_tdd(_args(project=project, edit=[Path("src/nope.py")]))
        assert rc == 1
        assert "--edit file not found" in capsys.readouterr().err
        build_agent.assert_not_called()


class TestImplFlag:
    def test_impl_resolved_against_project(self, project):
        with patch("acezero.cli.factory.build_agent", return_value=_stub_handle()) as build_agent:
            cmd_tdd(_args(project=project, impl=Path("acezero/agents/existing.py")))
        assert build_agent.call_args.args[0].impl_file == (project / "acezero/agents/existing.py").resolve()

    def test_no_impl_flag_leaves_default_target(self, project):
        with patch("acezero.cli.factory.build_agent", return_value=_stub_handle()) as build_agent:
            cmd_tdd(_args(project=project))
        assert build_agent.call_args.args[0].impl_file is None
