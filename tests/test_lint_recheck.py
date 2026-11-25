# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from unittest.mock import MagicMock

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod


def test_recheck_pulses_package_files_and_guard_tests_without_worker_calls(tmp_path):
    src = tmp_path / "src"
    tests = tmp_path / "tests"
    src.mkdir(parents=True)
    tests.mkdir(parents=True)

    init_file = src / "__init__.py"
    init_file.write_text("")
    implementation_file = src / "add.py"
    implementation_file.write_text("VALUE = 1\n")
    test_file = tests / "test_add.py"
    test_file.write_text(
        "from src.add import VALUE\n\n"
        "def test_add():\n"
        "    assert VALUE == 1\n"
    )
    guard_file = tests / "test_guard.py"
    guard_file.write_text(
        "from src.add import VALUE\n\n"
        "def test_guard():\n"
        "    assert VALUE == 1\n"
    )

    worker = MagicMock()
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="2 passed")
    pod = PythonLanguagePod(
        worker, tmp_path, orchestrator, package_layout=True
    )
    spec = PodSpec(
        feature_requirement="",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=0,
    )

    result = pod.recheck(spec)

    assert result.passed
    expected_files = {
        "src/__init__.py": init_file.read_text(),
        "tests/test_add.py": test_file.read_text(),
        "src/add.py": implementation_file.read_text(),
        "tests/test_guard.py": guard_file.read_text(),
    }
    assert orchestrator.pulse.call_count >= 1
    assert orchestrator.pulse.call_args_list[-1].args[0] == expected_files
    assert worker.mock_calls == []
    assert pod.token_usage() == []


def test_recheck_failure_reports_missing_value_in_error_digest(tmp_path):
    src = tmp_path / "src"
    tests = tmp_path / "tests"
    src.mkdir(parents=True)
    tests.mkdir(parents=True)

    implementation_file = src / "add.py"
    implementation_file.write_text("")
    test_file = tests / "test_add.py"
    test_file.write_text(
        "import src.add\n\n"
        "def test_add():\n"
        "    assert src.add.VALUE == 1\n"
    )

    worker = MagicMock()
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=False,
        output=(
            "FAILED test_add.py::test_add - "
            "AttributeError: module 'src.add' has no attribute 'VALUE'"
        ),
    )
    pod = PythonLanguagePod(worker, tmp_path, orchestrator, package_layout=True)
    spec = PodSpec(
        feature_requirement="",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=0,
    )

    result = pod.recheck(spec)

    assert not result.passed
    assert result.error is not None
    assert result.error.startswith(
        "RECHECK_FAILED: test_add.py fails after the end-of-build lint fixes\n"
    )
    assert "has no attribute 'VALUE'" in result.error


def test_recheck_reports_podman_image_not_found_when_sandbox_raises(tmp_path):
    src = tmp_path / "src"
    tests = tmp_path / "tests"
    src.mkdir(parents=True)
    tests.mkdir(parents=True)

    implementation_file = src / "add.py"
    implementation_file.write_text("def add(a, b):\n    return a + b\n")
    test_file = tests / "test_add.py"
    test_file.write_text(
        "from src.add import add\n\n"
        "def test_add():\n"
        "    assert add(2, 3) == 5\n"
    )

    worker = MagicMock()
    orchestrator = MagicMock()
    orchestrator.pulse.side_effect = RuntimeError("podman: image not found")
    pod = PythonLanguagePod(worker, tmp_path, orchestrator, package_layout=True)
    spec = PodSpec(
        feature_requirement="",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=0,
    )

    result = pod.recheck(spec)

    assert result.error == (
        "RECHECK_FAILED: could not run the sandbox: podman: image not found"
    )


def test_recheck_long_failure_error_contains_only_the_digest(tmp_path):
    from acezero.utils.pytest_digest import failure_digest

    src = tmp_path / "src"
    tests = tmp_path / "tests"
    src.mkdir(parents=True)
    tests.mkdir(parents=True)

    implementation_file = src / "add.py"
    implementation_file.write_text("")
    test_file = tests / "test_add.py"
    test_file.write_text("def test_add():\n    assert False\n")

    output = "\n".join(
        [f"E   filler line {i}" for i in range(300)]
        + ["FAILED test_add.py::test_add - AssertionError"]
    )
    worker = MagicMock()
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=False, output=output)
    pod = PythonLanguagePod(worker, tmp_path, orchestrator, package_layout=True)
    spec = PodSpec(
        feature_requirement="",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=0,
    )

    result = pod.recheck(spec)

    assert result.error == (
        "RECHECK_FAILED: test_add.py fails after the end-of-build lint fixes\n"
        + failure_digest(output, 2000)
    )
    assert len(result.error) < 2200
    assert result.output == output


def test_runner_recheck_forwards_edit_file_to_pod(tmp_path):
    from acezero.agents.iterative_tdd_runner import IterativeTDDRunner

    test_file = tmp_path / "tests" / "test_add.py"
    impl_file = tmp_path / "src" / "add.py"
    edit_file = tmp_path / "src" / "helper.py"
    for path in (test_file, impl_file, edit_file):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("")

    pod = MagicMock()
    expected = PhaseResult(passed=True, output="ok")
    pod.recheck.return_value = expected
    runner = IterativeTDDRunner(
        pod=pod, planner=MagicMock(), extra_target_files=[edit_file]
    )

    result = runner.recheck(test_file, impl_file)

    assert result is expected
    pod.recheck.assert_called_once_with(
        PodSpec(
            feature_requirement="",
            test_file=test_file,
            implementation_file=impl_file,
            cycle_number=0,
            extra_target_files=[edit_file],
        )
    )


def test_runner_recheck_returns_none_when_pod_has_no_recheck(tmp_path):
    from acezero.agents.iterative_tdd_runner import IterativeTDDRunner

    runner = IterativeTDDRunner(pod=object(), planner=MagicMock())

    result = runner.recheck(
        tmp_path / "tests" / "test_add.py",
        tmp_path / "src" / "add.py",
    )

    assert result is None


def _stub_lint_recheck_handle(project):
    def build(feature_path, **kwargs):
        (project / "src" / "widget.py").write_text("import os\nx = 2\n")
        return MagicMock(success=True, iterations=1, scenario_outcomes=None)

    handle = MagicMock(routing=None)
    handle.file_paths_for.return_value = (
        project / "tests" / "test_widget.py",
        project / "src" / "widget.py",
    )
    handle.build_from_feature.side_effect = build
    return handle


def _tdd_lint_recheck(project, handle):
    from unittest.mock import patch

    from acezero.cli.main import _build_parser, cmd_tdd

    args = _build_parser().parse_args(
        ["tdd", "--project", str(project), "--feature", "features/widget.feature", "--no-learn"]
    )
    with patch("acezero.cli.factory.build_agent", return_value=handle):
        return cmd_tdd(args)


def test_lint_fixes_are_rechecked_before_the_handle_stops(tmp_path, monkeypatch):
    from acezero.utils import git_reader

    project = tmp_path / "proj"
    (project / "features").mkdir(parents=True)
    (project / "src").mkdir()
    (project / "tests").mkdir()
    (project / "features" / "widget.feature").write_text(
        "Feature: Widget\n\n  Scenario: S\n    Given a widget\n"
    )
    (project / "src" / "widget.py").write_text("x = 1\n")
    monkeypatch.setattr(git_reader, "head_commit", lambda repo: "abc123")

    def fake_ruff(root, rel_path, code, *, fix=False):
        if fix:
            return [], code.replace("import os\n", "")
        if "import os\n" in code:
            return [
                {
                    "line": 1,
                    "code": "F401",
                    "message": "`os` imported but unused",
                    "fixable": True,
                }
            ], code
        return [], code

    monkeypatch.setattr("acezero.utils.ruff_runner.run_ruff", fake_ruff)

    handle = _stub_lint_recheck_handle(project)
    handle.runner.recheck.return_value = PhaseResult(passed=True, output="1 passed")
    events = []
    handle.runner.recheck.side_effect = lambda *args: (
        events.append("recheck") or PhaseResult(passed=True, output="1 passed")
    )
    handle.stop.side_effect = lambda: events.append("stop")

    assert _tdd_lint_recheck(project, handle) == 0
    assert (project / "src" / "widget.py").read_text() == "x = 2\n"
    handle.runner.recheck.assert_called_once_with(
        project / "tests" / "test_widget.py", project / "src" / "widget.py"
    )
    assert events.index("recheck") < events.index("stop")


def test_failed_lint_recheck_reverts_widget_and_records_original_lint(tmp_path, monkeypatch, capsys):
    import json

    from acezero.utils import git_reader

    project = tmp_path / "proj"
    (project / "features").mkdir(parents=True)
    (project / "src").mkdir()
    (project / "tests").mkdir()
    (project / "features" / "widget.feature").write_text(
        "Feature: Widget\n\n  Scenario: S\n    Given a widget\n"
    )
    (project / "src" / "widget.py").write_text("x = 1\n")
    monkeypatch.setattr(git_reader, "head_commit", lambda repo: "abc123")

    def fake_ruff(root, rel_path, code, *, fix=False):
        if fix:
            return [], code.replace("import os\n", "")
        if "import os\n" in code:
            return [
                {
                    "line": 1,
                    "code": "F401",
                    "message": "`os` imported but unused",
                    "fixable": True,
                }
            ], code
        return [], code

    monkeypatch.setattr("acezero.utils.ruff_runner.run_ruff", fake_ruff)

    handle = _stub_lint_recheck_handle(project)

    def build(feature_path, **kwargs):
        (project / "src" / "widget.py").write_text("import os\nx = 2\n")
        return MagicMock(
            success=True, iterations=1, scenario_outcomes={"S": True}
        )

    handle.build_from_feature.side_effect = build
    handle.runner.recheck.return_value = PhaseResult(
        passed=False,
        output="",
        error=(
            "RECHECK_FAILED: test_widget.py fails after the end-of-build lint fixes\n"
            "E   NameError: name 'os' is not defined"
        ),
    )

    assert _tdd_lint_recheck(project, handle) == 0
    expected = "import os\nx = 2\n"
    assert (project / "src" / "widget.py").read_text() == expected

    snapshot_path = project / ".ace" / "runs" / "widget.snapshot.json"
    snapshot = json.loads(snapshot_path.read_text())
    snapshot_files = snapshot["files"]
    if isinstance(snapshot_files, dict):
        widget_snapshot = snapshot_files["src/widget.py"]
    else:
        widget_snapshot = next(
            item for item in snapshot_files if item["path"] == "src/widget.py"
        )
    assert widget_snapshot["after"] == expected

    run_files = [
        path
        for path in (project / ".ace" / "runs").iterdir()
        if path.suffix == ".json" and path != snapshot_path
    ]
    assert len(run_files) == 1
    run_record = json.loads(run_files[0].read_text())
    assert run_record["lint"] == [
        {
            "path": "src/widget.py",
            "line": 1,
            "code": "F401",
            "message": "`os` imported but unused",
        }
    ]

    output = capsys.readouterr().out
    notice = "  Lint fixes failed the build's tests; reverted 1 file(s): src/widget.py"
    diagnostic = "NameError: name 'os' is not defined"
    assert notice in output and diagnostic in output
    assert output.index(notice) < output.index(diagnostic)


def test_tdd_skips_recheck_for_unchanged_lint(tmp_path, monkeypatch):
    from acezero.utils import git_reader

    project = tmp_path / "proj"
    (project / "features").mkdir(parents=True)
    (project / "src").mkdir()
    (project / "tests").mkdir()
    (project / "features" / "widget.feature").write_text(
        "Feature: Widget\n\n  Scenario: S\n    Given a widget\n"
    )
    (project / "src" / "widget.py").write_text("x = 1\n")
    monkeypatch.setattr(git_reader, "head_commit", lambda repo: "abc123")

    def fake_ruff(root, rel_path, code, *, fix=False):
        if fix:
            return [], code.replace("import os\n", "")
        if "import os\n" in code:
            return [
                {
                    "line": 1,
                    "code": "F401",
                    "message": "`os` imported but unused",
                    "fixable": True,
                }
            ], code
        return [], code

    monkeypatch.setattr("acezero.utils.ruff_runner.run_ruff", fake_ruff)

    successful_handle = _stub_lint_recheck_handle(project)

    def successful_build(feature_path, **kwargs):
        (project / "src" / "widget.py").write_text("x = 2\n")
        return MagicMock(success=True, iterations=1, scenario_outcomes=None)

    successful_handle.build_from_feature.side_effect = successful_build
    assert _tdd_lint_recheck(project, successful_handle) == 0
    assert (project / "src" / "widget.py").read_text() == "x = 2\n"
    successful_handle.runner.recheck.assert_not_called()


def test_failed_lint_recheck_reverts_new_test_with_license_header(tmp_path, monkeypatch, capsys):
    from acezero.utils import git_reader

    project = tmp_path / "proj"
    (project / "features").mkdir(parents=True)
    (project / "src").mkdir()
    (project / "tests").mkdir()
    (project / "features" / "widget.feature").write_text(
        "Feature: Widget\n\n  Scenario: S\n    Given a widget\n"
    )
    (project / "src" / "widget.py").write_text("x = 1\n")
    (project / ".ace").mkdir()
    (project / ".ace" / "config.yaml").write_text('license_header:\n  - "# A"\n')
    monkeypatch.setattr(git_reader, "head_commit", lambda repo: "abc123")

    def fake_ruff(root, rel_path, code, *, fix=False):
        if fix:
            return [], code.replace("import os\n", "")
        if "import os\n" in code:
            return [
                {
                    "line": 1,
                    "code": "F401",
                    "message": "`os` imported but unused",
                    "fixable": True,
                }
            ], code
        return [], code

    monkeypatch.setattr("acezero.utils.ruff_runner.run_ruff", fake_ruff)

    handle = _stub_lint_recheck_handle(project)

    def build(feature_path, **kwargs):
        (project / "tests" / "test_widget.py").write_text("def test_x(): pass\n")
        (project / "src" / "widget.py").write_text("import os\nx = 2\n")
        return MagicMock(success=True, iterations=1, scenario_outcomes={"S": True})

    handle.build_from_feature.side_effect = build
    handle.runner.recheck.return_value = PhaseResult(
        passed=False,
        output="",
        error="RECHECK_FAILED: test_widget.py fails after the end-of-build lint fixes",
    )

    assert _tdd_lint_recheck(project, handle) == 0

    output = capsys.readouterr().out
    assert (
        "  Lint fixes failed the build's tests; reverted 2 file(s): "
        "src/widget.py, tests/test_widget.py"
    ) in output
    assert (project / "src" / "widget.py").read_text() == "import os\nx = 2\n"
    assert (project / "tests" / "test_widget.py").read_text() == (
        "# A\n\ndef test_x(): pass\n"
    )


def test_recheck_includes_extra_target_outside_source_root(tmp_path):
    src = tmp_path / "src"
    scripts = tmp_path / "scripts"
    tests = tmp_path / "tests"
    for directory in (src, scripts, tests):
        directory.mkdir(parents=True)

    files = {
        "src/__init__.py": "",
        "src/export.py": "VALUE = 1\n",
        "scripts/boundary.py": "LIMIT = 2\n",
        "tests/test_export.py": (
            "from src.export import VALUE\n\n"
            "def test_export():\n"
            "    assert VALUE == 1\n"
        ),
    }
    paths = {}
    for relative_path, text in files.items():
        path = tmp_path / relative_path
        path.write_text(text)
        paths[relative_path] = path

    worker = MagicMock()
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="1 passed")
    pod = PythonLanguagePod(worker, tmp_path, orchestrator, package_layout=True)
    spec = PodSpec(
        feature_requirement="",
        test_file=paths["tests/test_export.py"],
        implementation_file=paths["src/export.py"],
        cycle_number=0,
        extra_target_files=[paths["scripts/boundary.py"]],
    )

    result = pod.recheck(spec)

    assert result.passed
    assert orchestrator.pulse.call_args_list[-1].args[0] == files
    assert worker.mock_calls == []
    assert pod.token_usage() == []


def test_failed_build_keeps_lint_fixes_unapplied_and_records_findings(
    tmp_path, monkeypatch, capsys
):
    import json

    from acezero.utils import git_reader

    project = tmp_path / "proj"
    (project / "features").mkdir(parents=True)
    (project / "src").mkdir()
    (project / "tests").mkdir()
    (project / "features" / "widget.feature").write_text(
        "Feature: Widget\n\n  Scenario: S\n    Given a widget\n"
    )
    (project / "src" / "widget.py").write_text("x = 1\n")
    monkeypatch.setattr(git_reader, "head_commit", lambda repo: "abc123")

    def fake_ruff(root, rel_path, code, *, fix=False):
        if fix:
            return [], code.replace("import os\n", "")
        if "import os\n" in code:
            return [
                {
                    "line": 1,
                    "code": "F401",
                    "message": "`os` imported but unused",
                    "fixable": True,
                }
            ], code
        return [], code

    monkeypatch.setattr("acezero.utils.ruff_runner.run_ruff", fake_ruff)

    handle = _stub_lint_recheck_handle(project)

    def build(feature_path, **kwargs):
        (project / "src" / "widget.py").write_text("import os\nx = 2\n")
        return MagicMock(success=False, iterations=1, scenario_outcomes={"S": False})

    handle.build_from_feature.side_effect = build

    assert _tdd_lint_recheck(project, handle) == 1
    assert (project / "src" / "widget.py").read_text() == "import os\nx = 2\n"
    handle.runner.recheck.assert_not_called()
    assert "  Lint: 1 finding(s) left" in capsys.readouterr().out

    run_files = [
        path
        for path in (project / ".ace" / "runs").iterdir()
        if path.suffix == ".json" and not path.name.endswith(".snapshot.json")
    ]
    assert len(run_files) == 1
    run_record = json.loads(run_files[0].read_text())
    assert run_record["lint"] == [
        {
            "path": "src/widget.py",
            "line": 1,
            "code": "F401",
            "message": "`os` imported but unused",
        }
    ]
