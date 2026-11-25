# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""build_paths glue (features/build_paths.feature, "Hand-written after the
build"): TDDRunHandle's build_from_feature and file_paths_for both take the
test file from test_file_for, so the build, the snapshot and the printed
plan agree; and `ace tdd --test` (part 2), moved here from
tests/test_build_paths.py because ACE's sandbox cannot import
src.cli.factory. Stub runner; nothing runs in a sandbox."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from acezero.cli.config import ProjectConfig
from acezero.cli.factory import TDDRunHandle, build_agent
from acezero.cli.main import _build_parser, cmd_tdd


@pytest.fixture
def project(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    feature = tmp_path / "features" / "api_idempotency.feature"
    feature.parent.mkdir()
    feature.write_text("Feature: Idempotency\n\n  Scenario: ok\n    Given a key\n")
    return tmp_path


def _handle(project, impl=None, test_file=None):
    runner = MagicMock()
    handle = TDDRunHandle(
        runner=runner, orchestrator=MagicMock(),
        test_dir=project / "tests", src_dir=project / "src",
        impl_file=project / impl if impl else None, test_file=test_file,
    )
    return handle, runner


def _paths(handle, project):
    """(test file built, test file planned) for the project's feature."""
    feature = project / "features" / "api_idempotency.feature"
    handle.build_from_feature(feature)
    built = handle.runner.run.call_args.kwargs["test_file"]
    planned, _ = handle.file_paths_for(feature)
    return built, planned


@pytest.mark.parametrize(
    ("impl", "present", "expected"),
    [
        (None, [], "tests/test_api_idempotency.py"),
        ("src/idempotency.py", [], "tests/test_idempotency.py"),
        ("src/idempotency.py", ["tests/test_api_idempotency.py"], "tests/test_api_idempotency.py"),
        ("src/idempotency.py", ["tests/test_idempotency.py"], "tests/test_api_idempotency.py"),
    ],
)
def test_the_build_and_the_plan_use_test_file_for(project, impl, present, expected):
    for rel in present:
        (project / rel).write_text("")
    handle, _ = _handle(project, impl)

    assert _paths(handle, project) == (project / expected, project / expected)


@pytest.mark.parametrize(
    ("run_record", "project_root", "expected"),
    [
        (True, True, "tests/test_idempotency.py"),
        (False, True, "tests/test_api_idempotency.py"),
        (True, False, "tests/test_api_idempotency.py"),
    ],
)
def test_a_feature_built_before_keeps_its_module_named_tests(project, run_record, project_root, expected):
    # features/build_paths.feature part 4: a run record means built before.
    (project / "tests" / "test_idempotency.py").write_text("")
    if run_record:
        (project / ".ace" / "runs").mkdir(parents=True)
        (project / ".ace" / "runs" / "api_idempotency.json").write_text("{}")
    handle, _ = _handle(project, "src/idempotency.py")
    handle.project_root = project if project_root else None

    assert _paths(handle, project) == (project / expected, project / expected)


def test_ace_tdd_test_overrides_both(project):
    handle, _ = _handle(project, "src/idempotency.py", test_file=project / "tests" / "test_x.py")

    assert _paths(handle, project) == (project / "tests" / "test_x.py",) * 2


def test_build_agent_passes_the_configured_test_file(project):
    config = ProjectConfig(
        project_root=project, test_dir=project / "tests", src_dir=project / "src",
        playbook_id="p", max_iterations=1, test_file=project / "tests" / "test_x.py",
    )

    assert build_agent(config).test_file == Path(project / "tests" / "test_x.py")


# --- ace tdd --test ---


@pytest.fixture
def cli_project(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "features").mkdir()
    (tmp_path / "features" / "w.feature").write_text("Feature: W\n\n  Scenario: ok\n    Given a w\n")
    return tmp_path


def _stub_handle():
    handle = MagicMock()
    handle.build_from_feature.return_value = MagicMock(success=True, iterations=1)
    handle.file_paths_for.return_value = (Path("tests/test_w.py"), Path("src/w.py"))
    return handle


def built_config(cli_project, *extra):
    args = _build_parser().parse_args(
        ["tdd", "--feature", "features/w.feature", "--project", str(cli_project), *extra]
    )
    with patch("acezero.cli.factory.build_agent", return_value=_stub_handle()) as build_agent:
        assert cmd_tdd(args) == 0
    return build_agent.call_args.args[0]


@pytest.mark.parametrize(
    ("arg", "resolved"),
    [
        ("tests/test_y.py", "<project>/tests/test_y.py"),
        ("/abs/tests/test_y.py", "/abs/tests/test_y.py"),
    ],
)
def test_ace_tdd_test_resolves_like_impl(cli_project, arg, resolved):
    expected = Path(resolved.replace("<project>", str(cli_project.resolve())))

    assert built_config(cli_project, "--test", arg).test_file == expected


def test_without_test_the_config_has_no_test_file(cli_project):
    assert built_config(cli_project).test_file is None


# --- ace tdd refuses a new --impl that exists elsewhere (part 3) ---


def _tdd(project, *extra):
    args = _build_parser().parse_args(
        ["tdd", "--feature", "features/w.feature", "--project", str(project), *extra]
    )
    with patch("acezero.cli.factory.build_agent", return_value=_stub_handle()) as build_agent:
        code = cmd_tdd(args)
    return code, build_agent


def _module(project, rel):
    path = project / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("")


def test_a_new_impl_with_a_namesake_is_refused_before_anything_is_built(cli_project, capsys):
    _module(cli_project, "src/utils/curation_directive.py")

    code, build_agent = _tdd(cli_project, "--impl", "src/learn/curation_directive.py")

    assert code == 1
    build_agent.assert_not_called()
    assert capsys.readouterr().err == (
        "error: --impl src/learn/curation_directive.py does not exist, but a module of "
        "that name does: src/utils/curation_directive.py; pass that path, or add "
        "--new-module to create it anyway\n"
    )


def test_several_namesakes_are_all_named(cli_project, capsys):
    _module(cli_project, "src/a/x.py")
    _module(cli_project, "src/b/x.py")

    code, _ = _tdd(cli_project, "--impl", "src/x.py")

    assert code == 1
    assert capsys.readouterr().err == (
        "error: --impl src/x.py does not exist, but a module of that name does: "
        "src/a/x.py, src/b/x.py; pass that path, or add --new-module to create it anyway\n"
    )


@pytest.mark.parametrize(
    ("present", "impl", "extra"),
    [
        ("src/utils/curation_directive.py", "src/utils/curation_directive.py", []),
        ("src/utils/curation_directive.py", "src/learn/curation_directive.py", ["--new-module"]),
        ("src/utils/other.py", "src/learn/curation_directive.py", []),
    ],
)
def test_the_build_goes_ahead_when_there_is_nothing_to_warn_about(cli_project, present, impl, extra):
    _module(cli_project, present)

    code, build_agent = _tdd(cli_project, "--impl", impl, *extra)

    assert code == 0
    build_agent.assert_called_once()
