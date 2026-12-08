# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""lint_feedback glue (features/lint_feedback.feature, "Hand-written after
the build"): run_ruff on the host with the project's own config, REFACTOR's
optional lint advice, and the end-of-build import cleanup and safe fixes.
Real ruff where installed (ACE's own .venv has it); a project without one is
simulated by patching the lookup."""

import json
import shutil
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from acezero.agents.language_pod import PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod
from acezero.agents.worker_agent import WorkerAgent
from acezero.cli.main import _finish_build_files, _write_run_record
from acezero.utils import ruff_runner
from acezero.utils.ruff_runner import run_ruff

ACE_RUFF = Path(__file__).resolve().parents[1] / ".venv" / "bin" / "ruff"
needs_ruff = pytest.mark.skipif(not ACE_RUFF.is_file() and shutil.which("ruff") is None, reason="no ruff")


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A project whose ruff config selects only F401 and I001, using ACE's ruff."""
    (tmp_path / "pyproject.toml").write_text('[tool.ruff.lint]\nselect = ["F401", "I001"]\n')
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    # tests/conftest.py turns ruff off for every test; these use a real one.
    real = str(ACE_RUFF) if ACE_RUFF.is_file() else shutil.which("ruff")
    monkeypatch.setattr(ruff_runner, "_ruff", lambda root: real)
    return tmp_path


# -- run_ruff ------------------------------------------------------------------


@needs_ruff
def test_run_ruff_uses_the_projects_config(project):
    code = "import os\n\n\ndef f(a, b):\n    return list(zip(a, b))\n"  # B905 not selected here

    findings, same = run_ruff(project, "src/m.py", code)

    assert [(f["path"], f["line"], f["code"], f["fixable"]) for f in findings] == [("src/m.py", 1, "F401", True)]
    assert same == code


@needs_ruff
def test_run_ruff_fix_returns_the_fixed_code_and_what_is_left(project):
    findings, fixed = run_ruff(project, "src/m.py", "import os\n\n\ndef f():\n    return 1\n", fix=True)

    assert findings == []
    assert fixed == "\n\ndef f():\n    return 1\n"


def test_a_project_without_ruff_gets_none(project, monkeypatch):
    monkeypatch.setattr(ruff_runner, "_ruff", lambda root: None)

    assert run_ruff(project, "src/m.py", "import os\n") is None


# -- REFACTOR advice -------------------------------------------------------------


def _spec(project):
    impl = project / "src" / "m.py"
    impl.write_text("import os\n\n\ndef f():\n    return 1\n")
    return PodSpec(
        feature_requirement="f", test_file=project / "tests" / "test_m.py",
        implementation_file=impl, cycle_number=1,
    )


@pytest.mark.parametrize("on", [False, True])
@needs_ruff
def test_refactor_gets_lint_advice_only_when_lint_in_cycle_is_on(project, on):
    worker = MagicMock()
    worker.generate_refactor_patch.return_value = "NO_REFACTOR_CHANGES"
    pod = PythonLanguagePod(worker, project, MagicMock(), use_patch_mode=True, lint_in_cycle=on)

    pod.run_refactor(_spec(project))

    lint = worker.generate_refactor_patch.call_args.kwargs["lint"]
    assert lint == (
        "Lint findings (ruff) in the module; fix each one without changing behaviour:\n"
        "- line 1: F401 `os` imported but unused"
    if on else "")


@pytest.mark.parametrize("prompt", ["_refactor_prompt", "_refactor_patch_prompt"])
def test_both_refactor_prompts_carry_the_lint_section(tmp_path, prompt):
    spec = PodSpec(feature_requirement="f", test_file=tmp_path / "t.py",
                   implementation_file=tmp_path / "m.py", cycle_number=1)
    worker = WorkerAgent(MagicMock())

    assert "Lint findings (ruff)" in getattr(worker, prompt)(spec, "x = 1\n", "Lint findings (ruff) x")
    assert "Lint findings" not in getattr(worker, prompt)(spec, "x = 1\n")


# -- end of build --------------------------------------------------------------


def _config(project, lint_docstrings=False):
    return MagicMock(
        project_root=project, test_dir=project / "tests", lint_docstrings=lint_docstrings,
    )


@needs_ruff
def test_the_end_of_a_build_makes_imports_explicit_and_applies_safe_fixes(project, capsys):
    impl, test = project / "src" / "m.py", project / "tests" / "test_m.py"
    impl.write_text("import json\nimport os\n\n\ndef add(a, b):\n    return a + b\n")
    test.write_text("from m import *\n\n\ndef test_a():\n    assert add(1, 2) == 3\n")

    left = _finish_build_files(_config(project), (test, impl), {"src/m.py": impl, "tests/test_m.py": test})

    assert test.read_text() == "from m import add\n\n\ndef test_a():\n    assert add(1, 2) == 3\n"
    assert impl.read_text() == "\n\ndef add(a, b):\n    return a + b\n"
    assert left == []
    assert "  Lint: 0 finding(s) left" in capsys.readouterr().out


def test_without_ruff_only_the_imports_are_cleaned(project, monkeypatch, capsys):
    monkeypatch.setattr(ruff_runner, "_ruff", lambda root: None)
    impl, test = project / "src" / "m.py", project / "tests" / "test_m.py"
    impl.write_text("import os\n\n\ndef add(a, b):\n    return a + b\n")
    test.write_text("from m import *\n\n\ndef test_a():\n    assert add(1, 2) == 3\n")

    assert _finish_build_files(_config(project), (test, impl), {"src/m.py": impl}) is None
    assert test.read_text().startswith("from m import add\n")
    assert impl.read_text().startswith("import os\n")
    assert "Lint" not in capsys.readouterr().out


def test_the_run_record_keeps_the_remaining_findings(tmp_path):
    feature = tmp_path / "features" / "w.feature"
    _write_run_record(tmp_path, feature, {"ok": True}, lint=[{"path": "src/m.py", "line": 1, "code": "B905", "message": "m"}])
    _write_run_record(tmp_path, tmp_path / "features" / "v.feature", {"ok": True})

    assert json.loads((tmp_path / ".ace" / "runs" / "w.json").read_text())["lint"] == [
        {"path": "src/m.py", "line": 1, "code": "B905", "message": "m"}
    ]
    assert "lint" not in json.loads((tmp_path / ".ace" / "runs" / "v.json").read_text())


def test_a_build_with_no_files_reports_no_lint(project, capsys):
    missing = project / "src" / "gone.py"

    assert _finish_build_files(_config(project), (project / "tests" / "test_gone.py", missing), {"src/gone.py": missing}) is None
    assert "Lint" not in capsys.readouterr().out


# -- missing docstrings (features/lint_feedback.feature part 2) ---------------


@needs_ruff
def test_run_ruff_select_replaces_the_projects_rules(project):
    findings, _ = run_ruff(project, "src/m.py", "import os\n\n\ndef f():\n    return 1\n", select=("D103",))
    assert [(f["line"], f["code"]) for f in findings] == [(4, "D103")]


@needs_ruff
def test_the_end_of_a_build_reports_docstrings_it_left_missing(project, capsys):
    impl, test = project / "src" / "m.py", project / "tests" / "test_m.py"
    impl.write_text('"""M."""\n\n\ndef old():\n    return 1\n\n\ndef new():\n    return 2\n')
    test.write_text("def test_a():\n    assert True\n")
    before = {"src/m.py": '"""M."""\n\n\ndef old():\n    return 1\n', "tests/test_m.py": None}

    left = _finish_build_files(
        _config(project, lint_docstrings=True), (test, impl),
        {"src/m.py": impl, "tests/test_m.py": test}, before=before,
    )

    assert left == [{"path": "src/m.py", "line": 8, "code": "D103",
                     "message": "Missing docstring in public function"}]
    assert "src/m.py:8: D103 Missing docstring in public function" in capsys.readouterr().out


@needs_ruff
def test_a_new_file_reports_every_missing_docstring_and_tests_are_skipped(project):
    impl, test = project / "src" / "m.py", project / "tests" / "test_m.py"
    impl.write_text("def f():\n    return 1\n")
    test.write_text("def test_a():\n    assert True\n")

    left = _finish_build_files(
        _config(project, lint_docstrings=True), (test, impl),
        {"src/m.py": impl, "tests/test_m.py": test}, before={},
    )

    assert [(f["path"], f["line"], f["code"]) for f in left] == [("src/m.py", 1, "D100"), ("src/m.py", 1, "D103")]


@needs_ruff
def test_docstrings_are_not_checked_when_lint_docstrings_is_off(project):
    impl, test = project / "src" / "m.py", project / "tests" / "test_m.py"
    impl.write_text("def f():\n    return 1\n")
    test.write_text("def test_a():\n    assert True\n")

    left = _finish_build_files(_config(project), (test, impl), {"src/m.py": impl, "tests/test_m.py": test}, before={})

    assert left == []


def test_lint_docstrings_is_read_from_yaml_and_off_by_default(tmp_path):
    from acezero.cli.config import ProjectConfig

    assert ProjectConfig.load(tmp_path).lint_docstrings is False
    (tmp_path / ".ace").mkdir()
    (tmp_path / ".ace" / "config.yaml").write_text("lint_docstrings: true\n")
    assert ProjectConfig.load(tmp_path).lint_docstrings is True

