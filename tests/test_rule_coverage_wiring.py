# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""rule_coverage glue (features/rule_coverage.feature, "Hand-written after
the build"): `ace tdd` refuses a spec that marks a rule [Rn] no scenario is
tagged @rule-Rn with, unless --allow-uncovered-rules. Hand-written: ACE's
sandbox cannot import acezero.cli.main. Stub runner; nothing runs in a sandbox."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from acezero.cli.main import _build_parser, cmd_tdd

_COVERED = "# [R1] One.\nFeature: W\n\n  @rule-R1\n  Scenario: ok\n    Given a w\n"
_UNCOVERED = "# [R1] One.\n# [R2] Two.\nFeature: W\n\n  @rule-R1\n  Scenario: ok\n    Given a w\n"


@pytest.fixture
def project(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "features").mkdir()
    return tmp_path


def _tdd(project, feature_text, *extra):
    (project / "features" / "w.feature").write_text(feature_text)
    args = _build_parser().parse_args(
        ["tdd", "--feature", "features/w.feature", "--project", str(project), *extra]
    )
    handle = MagicMock()
    handle.build_from_feature.return_value = MagicMock(success=True, iterations=1)
    handle.file_paths_for.return_value = (Path("tests/test_w.py"), Path("src/w.py"))
    with patch("acezero.cli.factory.build_agent", return_value=handle) as build_agent:
        code = cmd_tdd(args)
    return code, build_agent


def test_an_uncovered_rule_is_refused_before_anything_is_built(project, capsys):
    code, build_agent = _tdd(project, _UNCOVERED)

    assert code == 1
    build_agent.assert_not_called()
    assert capsys.readouterr().err == (
        "features/w.feature: rules with no scenario: R2. Give each a scenario tagged "
        "@rule-<id> with one concrete example of it.\n"
        "Build anyway with --allow-uncovered-rules.\n"
    )


def test_the_flag_builds_anyway(project):
    code, build_agent = _tdd(project, _UNCOVERED, "--allow-uncovered-rules")

    assert code == 0
    build_agent.assert_called_once()


def test_a_covered_spec_builds(project):
    code, build_agent = _tdd(project, _COVERED)

    assert code == 0
    build_agent.assert_called_once()


def test_a_spec_without_markers_builds_as_before(project):
    code, build_agent = _tdd(project, "Feature: W\n\n  Scenario: ok\n    Given a w\n")

    assert code == 0
    build_agent.assert_called_once()


@pytest.mark.parametrize("extra", [(), ("--allow-uncovered-rules",)])
def test_a_rule_stated_twice_is_refused_even_with_the_flag(project, capsys, extra):
    code, build_agent = _tdd(project, "# [R1] a\n# [R1] b\nFeature: W\n", *extra)

    assert code == 1
    build_agent.assert_not_called()
    assert capsys.readouterr().err == "error: features/w.feature: rule R1 is stated twice\n"
