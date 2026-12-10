# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from unittest.mock import MagicMock, patch

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod
from acezero.utils.lint_feedback import DOCSTRING_CODES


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
    assert selects == [DOCSTRING_CODES]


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
        "- line 1: F401 `os` imported but unused\n"
        "- line 1: D103 Missing docstring in public function"
    )
    assert selects == [(), DOCSTRING_CODES]


def _pod(tmp_path, worker, orchestrator, **lint):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    (src_dir / "__init__.py").write_text("")
    (tmp_path / "tests").mkdir()
    return PythonLanguagePod(
        worker, tmp_path, orchestrator, package_layout=True,
        use_patch_mode=False, src_dir=src_dir, **lint,
    )


def _spec(tmp_path, cycle):
    return PodSpec(
        feature_requirement="Add",
        test_file=tmp_path / "tests" / "test_calc.py",
        implementation_file=tmp_path / "src" / "calc.py",
        cycle_number=cycle,
    )


def _worker():
    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.generate_test.return_value = "def test_add():\n    assert True\n"
    worker.generate_refactor.side_effect = lambda spec, current_code, lint: current_code
    return worker


def _finding(line, code, message):
    return {"path": "src/calc.py", "line": line, "col": 1, "code": code,
            "message": message, "fixable": False}


def test_docstring_advice_covers_only_this_cycles_green_change(tmp_path):
    # The refactor scope gate rejects edits to units this cycle's GREEN did
    # not change, so advice on cycle 1's add() would cost cycle 2 its refactor.
    worker = _worker()
    worker.generate_implementation.return_value = (
        "def add(a, b):\n    return a + b\n\n\ndef sub(a, b):\n    return a - b\n"
    )
    red = {"phase": True}
    orchestrator = MagicMock()
    orchestrator.pulse.side_effect = lambda *a, **k: (
        PhaseResult(passed=False, output="1 failed")
        if red["phase"]
        else PhaseResult(passed=True, output="1 passed")
    )
    pod = _pod(tmp_path, worker, orchestrator, lint_docstrings=True)
    impl = tmp_path / "src" / "calc.py"
    docs = [
        _finding(1, "D103", "Missing docstring in public function"),
        _finding(5, "D103", "Missing docstring in public function"),
    ]

    def fake(project_root, rel_path, code, *, fix=False, select=()):
        return (docs if select else []), code

    with patch("acezero.utils.ruff_runner.run_ruff", side_effect=fake):
        pod.run_red(_spec(tmp_path, 1))
        impl.write_text("def add(a, b):\n    return a + b\n")
        pod.run_red(_spec(tmp_path, 2))
        red["phase"] = False
        assert pod.run_green(_spec(tmp_path, 2)).passed
        pod.run_refactor(_spec(tmp_path, 2))

    assert worker.generate_refactor.call_args.kwargs["lint"] == (
        "Lint findings (ruff) in the module; fix each one without changing behaviour:\n"
        "- line 5: D103 Missing docstring in public function"
    )


def test_lint_in_cycle_docstring_findings_are_not_repeated(tmp_path):
    # A project whose own ruff selection has D rules: the docstring findings
    # come only from the filtered run, once each.
    worker = _worker()
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=False, output="1 failed")
    pod = _pod(tmp_path, worker, orchestrator, lint_docstrings=True, lint_in_cycle=True)
    impl = tmp_path / "src" / "calc.py"
    impl.write_text("def old():\n    return 0\n")
    d103_old = _finding(1, "D103", "Missing docstring in public function")
    d103_new = _finding(5, "D103", "Missing docstring in public function")
    f401 = _finding(1, "F401", "`os` imported but unused")

    def fake(project_root, rel_path, code, *, fix=False, select=()):
        return ([d103_old, d103_new] if select else [f401, d103_old, d103_new]), code

    with patch("acezero.utils.ruff_runner.run_ruff", side_effect=fake):
        pod.run_red(_spec(tmp_path, 1))
        impl.write_text("def old():\n    return 0\n\n\ndef new():\n    return 1\n")
        pod.run_refactor(_spec(tmp_path, 1))

    assert worker.generate_refactor.call_args.kwargs["lint"] == (
        "Lint findings (ruff) in the module; fix each one without changing behaviour:\n"
        "- line 1: F401 `os` imported but unused\n"
        "- line 5: D103 Missing docstring in public function"
    )
