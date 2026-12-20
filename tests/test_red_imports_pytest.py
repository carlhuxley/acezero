# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from unittest.mock import MagicMock

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod


def test_red_generated_pytest_raises_import(tmp_path):
    src_dir = tmp_path / "src"
    test_dir = tmp_path / "tests"
    src_dir.mkdir()
    test_dir.mkdir()

    implementation_file = src_dir / "policy.py"
    implementation_file.write_text("def decide(p):\n    return 'DENY'\n")

    spec = PodSpec(
        feature_requirement="decide",
        test_file=test_dir / "test_policy.py",
        implementation_file=implementation_file,
        cycle_number=1,
    )

    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.generate_test.return_value = (
        "def test_bad_policy_is_refused():\n"
        "    with pytest.raises(ValueError):\n"
        "        decide(None)\n"
    )

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=False,
        output="FAILED tests/test_policy.py::test_x - AssertionError",
    )

    pod = PythonLanguagePod(worker, tmp_path, orchestrator)
    pod.run_red(spec)

    assert spec.test_file.read_text() == (
        "import pytest\n"
        "from policy import decide\n"
        "def test_bad_policy_is_refused():\n"
        "    with pytest.raises(ValueError):\n"
        "        decide(None)\n"
    )


def test_red_generated_pytest_import_is_sorted_with_plain_imports(tmp_path):
    src_dir = tmp_path / "src"
    test_dir = tmp_path / "tests"
    src_dir.mkdir()
    test_dir.mkdir()

    implementation_file = src_dir / "policy.py"
    implementation_file.write_text("def decide(p):\n    return 'DENY'\n")

    spec = PodSpec(
        feature_requirement="decide",
        test_file=test_dir / "test_policy.py",
        implementation_file=implementation_file,
        cycle_number=1,
    )

    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.generate_test.return_value = (
        "def test_copy_is_unchanged():\n"
        "    p = {}\n"
        "    assert copy.deepcopy(p) == p\n"
        "    with pytest.raises(ValueError):\n"
        "        decide(None)\n"
    )

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=False,
        output="FAILED tests/test_policy.py::test_x - AssertionError",
    )

    pod = PythonLanguagePod(worker, tmp_path, orchestrator)
    pod.run_red(spec)

    assert spec.test_file.read_text() == (
        "import copy\n"
        "import pytest\n"
        "from policy import decide\n"
        "def test_copy_is_unchanged():\n"
        "    p = {}\n"
        "    assert copy.deepcopy(p) == p\n"
        "    with pytest.raises(ValueError):\n"
        "        decide(None)\n"
    )


def test_red_generated_pytest_parametrize_import(tmp_path):
    src_dir = tmp_path / "src"
    test_dir = tmp_path / "tests"
    src_dir.mkdir()
    test_dir.mkdir()

    implementation_file = src_dir / "policy.py"
    implementation_file.write_text("def decide(p):\n    return 'DENY'\n")

    spec = PodSpec(
        feature_requirement="decide",
        test_file=test_dir / "test_policy.py",
        implementation_file=implementation_file,
        cycle_number=1,
    )

    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.generate_test.return_value = (
        '@pytest.mark.parametrize("p", [{}, {"a": 1}])\n'
        "def test_any_policy_is_denied(p):\n"
        '    assert decide(p) == "DENY"\n'
    )

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=False,
        output="FAILED tests/test_policy.py::test_x - AssertionError",
    )

    pod = PythonLanguagePod(worker, tmp_path, orchestrator)
    pod.run_red(spec)

    assert spec.test_file.read_text() == (
        "import pytest\n"
        "from policy import decide\n"
        '@pytest.mark.parametrize("p", [{}, {"a": 1}])\n'
        "def test_any_policy_is_denied(p):\n"
        '    assert decide(p) == "DENY"\n'
    )


def test_red_generated_pytest_import_is_not_duplicated(tmp_path):
    src_dir = tmp_path / "src"
    test_dir = tmp_path / "tests"
    src_dir.mkdir()
    test_dir.mkdir()

    implementation_file = src_dir / "policy.py"
    implementation_file.write_text("def decide(p):\n    return 'DENY'\n")

    spec = PodSpec(
        feature_requirement="decide",
        test_file=test_dir / "test_policy.py",
        implementation_file=implementation_file,
        cycle_number=1,
    )

    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.generate_test.return_value = (
        "import pytest\n"
        "\n"
        "\n"
        "def test_bad_policy_is_refused():\n"
        "    with pytest.raises(ValueError):\n"
        "        decide(None)\n"
    )

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=False,
        output="FAILED tests/test_policy.py::test_x - AssertionError",
    )

    pod = PythonLanguagePod(worker, tmp_path, orchestrator)
    pod.run_red(spec)

    assert spec.test_file.read_text() == (
        "import pytest\n"
        "from policy import decide\n"
        "\n"
        "\n"
        "def test_bad_policy_is_refused():\n"
        "    with pytest.raises(ValueError):\n"
        "        decide(None)\n"
    )


def test_red_generated_nonstdlib_package_import_is_not_added(tmp_path):
    src_dir = tmp_path / "src"
    test_dir = tmp_path / "tests"
    src_dir.mkdir()
    test_dir.mkdir()

    implementation_file = src_dir / "policy.py"
    implementation_file.write_text("def decide(p):\n    return 'DENY'\n")

    spec = PodSpec(
        feature_requirement="decide",
        test_file=test_dir / "test_policy.py",
        implementation_file=implementation_file,
        cycle_number=1,
    )

    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.generate_test.return_value = (
        "def test_model():\n"
        '    assert decide(pydantic.BaseModel) == "DENY"\n'
    )

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(
        passed=False,
        output="FAILED tests/test_policy.py::test_x - AssertionError",
    )

    pod = PythonLanguagePod(worker, tmp_path, orchestrator)
    pod.run_red(spec)

    assert spec.test_file.read_text() == (
        "from policy import decide\n"
        "def test_model():\n"
        '    assert decide(pydantic.BaseModel) == "DENY"\n'
    )
