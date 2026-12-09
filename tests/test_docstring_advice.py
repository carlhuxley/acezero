# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from unittest.mock import MagicMock, patch

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod


def test_refactor_advises_missing_docstring_in_new_module(tmp_path):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    (src_dir / "__init__.py").write_text("")
    test_dir = tmp_path / "tests"
    test_dir.mkdir()

    implementation_file = src_dir / "calc.py"
    assert not implementation_file.exists()

    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.generate_test.return_value = "def test_add():\n    assert True\n"
    worker.generate_refactor.side_effect = (
        lambda spec, current_code, lint: current_code
    )

    orchestrator = MagicMock()
    orchestrator.pulse.side_effect = [
        PhaseResult(passed=False, output="1 failed"),
        PhaseResult(passed=True, output="1 passed"),
    ]

    pod = PythonLanguagePod(
        worker,
        tmp_path,
        orchestrator,
        package_layout=True,
        use_patch_mode=False,
        src_dir=src_dir,
        lint_docstrings=True,
    )
    spec = PodSpec(
        feature_requirement="Add",
        test_file=test_dir / "test_calc.py",
        implementation_file=implementation_file,
        cycle_number=1,
    )

    docs = [
        {
            "path": "src/calc.py",
            "line": 1,
            "col": 1,
            "code": "D103",
            "message": "Missing docstring in public function",
            "fixable": False,
        }
    ]
    other = [
        {
            "path": "src/calc.py",
            "line": 1,
            "col": 1,
            "code": "F401",
            "message": "`os` imported but unused",
            "fixable": True,
        }
    ]
    selects = []

    def fake(project_root, rel_path, code, *, fix=False, select=()):
        selects.append(select)
        return (docs if select else other), code

    with patch("acezero.utils.ruff_runner.run_ruff", side_effect=fake):
        pod.run_red(spec)
        implementation_file.write_text("def add(a, b):\n    return a + b\n")
        pod.run_refactor(spec)

    assert worker.generate_refactor.call_args.kwargs["lint"] == (
        "Lint findings (ruff) in the module; fix each one without changing behaviour:\n"
        "- line 1: D103 Missing docstring in public function"
    )


def test_refactor_gives_no_docstring_advice_for_unchanged_module(tmp_path):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    (src_dir / "__init__.py").write_text("")
    test_dir = tmp_path / "tests"
    test_dir.mkdir()

    implementation_file = src_dir / "calc.py"
    implementation_file.write_text("def add(a, b):\n    return a + b\n")

    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.generate_test.return_value = "def test_add():\n    assert True\n"
    worker.generate_refactor.side_effect = (
        lambda spec, current_code, lint: current_code
    )

    orchestrator = MagicMock()
    orchestrator.pulse.side_effect = [
        PhaseResult(passed=False, output="1 failed"),
        PhaseResult(passed=True, output="1 passed"),
    ]

    pod = PythonLanguagePod(
        worker,
        tmp_path,
        orchestrator,
        package_layout=True,
        use_patch_mode=False,
        src_dir=src_dir,
        lint_docstrings=True,
    )
    spec = PodSpec(
        feature_requirement="Add",
        test_file=test_dir / "test_calc.py",
        implementation_file=implementation_file,
        cycle_number=1,
    )

    docs = [
        {
            "path": "src/calc.py",
            "line": 1,
            "col": 1,
            "code": "D103",
            "message": "Missing docstring in public function",
            "fixable": False,
        }
    ]
    other = [
        {
            "path": "src/calc.py",
            "line": 1,
            "col": 1,
            "code": "F401",
            "message": "`os` imported but unused",
            "fixable": True,
        }
    ]
    selects = []

    def fake(project_root, rel_path, code, *, fix=False, select=()):
        selects.append(select)
        return (docs if select else other), code

    with patch("acezero.utils.ruff_runner.run_ruff", side_effect=fake):
        pod.run_red(spec)
        pod.run_refactor(spec)

    assert worker.generate_refactor.call_args.kwargs["lint"] == ""


def test_refactor_skips_ruff_when_lint_options_are_omitted(tmp_path):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    (src_dir / "__init__.py").write_text("")
    test_dir = tmp_path / "tests"
    test_dir.mkdir()

    implementation_file = src_dir / "calc.py"
    assert not implementation_file.exists()

    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.generate_test.return_value = "def test_add():\n    assert True\n"
    worker.generate_refactor.side_effect = (
        lambda spec, current_code, lint: current_code
    )

    orchestrator = MagicMock()
    orchestrator.pulse.side_effect = [
        PhaseResult(passed=False, output="1 failed"),
        PhaseResult(passed=True, output="1 passed"),
    ]

    pod = PythonLanguagePod(
        worker,
        tmp_path,
        orchestrator,
        package_layout=True,
        use_patch_mode=False,
        src_dir=src_dir,
    )
    spec = PodSpec(
        feature_requirement="Add",
        test_file=test_dir / "test_calc.py",
        implementation_file=implementation_file,
        cycle_number=1,
    )

    with patch("acezero.utils.ruff_runner.run_ruff") as run_ruff:
        pod.run_red(spec)
        implementation_file.write_text("def add(a, b):\n    return a + b\n")
        pod.run_refactor(spec)

    assert worker.generate_refactor.call_args.kwargs["lint"] == ""
    run_ruff.assert_not_called()


def test_refactor_combines_normal_and_docstring_lint_advice_when_linting_in_cycle(tmp_path):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    (src_dir / "__init__.py").write_text("")
    test_dir = tmp_path / "tests"
    test_dir.mkdir()

    implementation_file = src_dir / "calc.py"
    assert not implementation_file.exists()

    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.generate_test.return_value = "def test_add():\n    assert True\n"
    worker.generate_refactor.side_effect = (
        lambda spec, current_code, lint: current_code
    )

    orchestrator = MagicMock()
    orchestrator.pulse.side_effect = [
        PhaseResult(passed=False, output="1 failed"),
        PhaseResult(passed=True, output="1 passed"),
    ]

    pod = PythonLanguagePod(
        worker,
        tmp_path,
        orchestrator,
        package_layout=True,
        use_patch_mode=False,
        src_dir=src_dir,
        lint_docstrings=True,
        lint_in_cycle=True,
    )
    spec = PodSpec(
        feature_requirement="Add",
        test_file=test_dir / "test_calc.py",
        implementation_file=implementation_file,
        cycle_number=1,
    )

    other = [
        {
            "path": "src/calc.py",
            "line": 1,
            "col": 1,
            "code": "F401",
            "message": "`os` imported but unused",
            "fixable": True,
        }
    ]
    docs = [
        {
            "path": "src/calc.py",
            "line": 1,
            "col": 1,
            "code": "D103",
            "message": "Missing docstring in public function",
            "fixable": False,
        }
    ]

    def fake(project_root, rel_path, code, *, fix=False, select=()):
        return (docs if select else other), code

    with patch("acezero.utils.ruff_runner.run_ruff", side_effect=fake):
        pod.run_red(spec)
        implementation_file.write_text("def add(a, b):\n    return a + b\n")
        pod.run_refactor(spec)

    assert worker.generate_refactor.call_args.kwargs["lint"] == (
        "Lint findings (ruff) in the module; fix each one without changing behaviour:\n"
        "- line 1: F401 `os` imported but unused\n"
        "- line 1: D103 Missing docstring in public function"
    )
