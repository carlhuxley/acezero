# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""spec_lint glue (features/spec_lint_pinned_text.feature, part 2): `ace tdd`
refuses a spec that changes exact text an existing test pins with ==,
unless --allow-pinned-text. Hand-written: ACE's sandbox cannot import
acezero.cli.main. Stub runner, as in tests/test_rule_coverage_wiring.py;
nothing runs in a sandbox."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from acezero.cli.main import _build_parser, cmd_tdd

OLD = "Widget failed to start because the config is missing.\nRun 'ace setup' to create the default config."
NEW_STEP = (
    '    Then the message is exactly "Widget failed to start because the config is missing.'
    '\\nThe config is read from .ace/config.yaml.\\nRun \'ace setup\' to create the default config."\n'
)
CHANGING = "Feature: W\n\n  Scenario: ok\n" + NEW_STEP
NAMING = "# test_missing_config_message is updated by hand.\n" + CHANGING
PINNING_TEST = (
    "from widget import start\n\n\n"
    "def test_missing_config_message():\n"
    f"    assert start() == {OLD!r}\n"
)
FINDING = (
    "tests/test_widget.py::test_missing_config_message asserts an exact string that "
    "shares the line 'Widget failed to start because the config is missing.' with the "
    "spec but differs from it; update that test if this build changes the text, and "
    "name test_missing_config_message in the spec"
)
REFUSAL = (
    "features/w.feature: existing tests assert exact text this spec changes:\n"
    f"  {FINDING}\n"
    "Update them and name them in the spec, or build anyway with --allow-pinned-text.\n"
)


@pytest.fixture
def project(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "features").mkdir()
    (tmp_path / "widget.py").write_text("def start():\n    return ''\n")
    (tmp_path / "tests" / "test_widget.py").write_text(PINNING_TEST)
    return tmp_path


def _tdd(project, feature_text, *extra):
    (project / "features" / "w.feature").write_text(feature_text)
    args = _build_parser().parse_args(
        ["tdd", "--feature", "features/w.feature", "--project", str(project), *extra]
    )
    handle = MagicMock()
    handle.build_from_feature.return_value = MagicMock(success=True, iterations=1)
    handle.file_paths_for.return_value = (Path("tests/test_w.py"), Path("widget.py"))
    with patch("acezero.cli.factory.build_agent", return_value=handle) as build_agent:
        code = cmd_tdd(args)
    return code, build_agent


def test_a_spec_changing_pinned_text_is_refused_before_anything_is_built(project, capsys):
    code, build_agent = _tdd(project, CHANGING, "--impl", "widget.py")

    assert code == 1
    build_agent.assert_not_called()
    assert capsys.readouterr().err == REFUSAL


def test_the_flag_prints_the_findings_and_builds(project, capsys):
    code, build_agent = _tdd(project, CHANGING, "--impl", "widget.py", "--allow-pinned-text")

    assert code == 0
    build_agent.assert_called_once()
    assert capsys.readouterr().err == REFUSAL


def test_naming_the_test_in_the_spec_builds_silently(project, capsys):
    code, build_agent = _tdd(project, NAMING, "--impl", "widget.py")

    assert code == 0
    build_agent.assert_called_once()
    assert capsys.readouterr().err == ""


def test_an_edit_target_is_linted_too(project, capsys):
    (project / "other.py").write_text("X = 1\n")
    code, build_agent = _tdd(project, CHANGING, "--impl", "other.py", "--edit", "widget.py")

    assert code == 1
    build_agent.assert_not_called()
    assert capsys.readouterr().err == REFUSAL


def test_a_new_module_has_no_pinning_tests(project, capsys):
    code, build_agent = _tdd(project, CHANGING, "--impl", "src/fresh.py")

    assert code == 0
    build_agent.assert_called_once()
    assert capsys.readouterr().err == ""
