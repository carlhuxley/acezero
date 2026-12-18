# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from unittest.mock import MagicMock, patch

from acezero.agents.import_filter import ForbiddenImportError
from acezero.agents.language_pod import PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod


def test_patch_refactor_model_reply_failure_keeps_green_code(tmp_path):
    implementation = (
        "def total(xs):\n"
        "    result = 0\n"
        "    for x in xs:\n"
        "        result += x\n"
        "    return result\n"
    )
    implementation_file = tmp_path / "src" / "m.py"
    implementation_file.parent.mkdir(parents=True, exist_ok=True)
    implementation_file.write_text(implementation)

    test_file = tmp_path / "tests" / "test_m.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text(
        "from m import total\n\n"
        "def test_total():\n"
        "    assert total([1, 2]) == 3\n"
    )

    worker = MagicMock()
    worker.generate_refactor_patch.side_effect = RuntimeError(
        "all models exhausted: truncated"
    )
    orchestrator = MagicMock()
    pod = PythonLanguagePod(
        worker, tmp_path, orchestrator, use_patch_mode=True
    )
    spec = PodSpec(
        feature_requirement="sum",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=1,
    )

    result = pod.run_refactor(spec)

    assert result.passed is True
    assert result.output == (
        "REFACTOR skipped (model reply failed: all models exhausted: truncated); "
        "GREEN code kept"
    )
    assert implementation_file.read_text() == implementation
    orchestrator.pulse.assert_not_called()


def test_whole_file_refactor_reply_failure_keeps_green_code(tmp_path):
    implementation = (
        "def total(xs):\n"
        "    result = 0\n"
        "    for x in xs:\n"
        "        result += x\n"
        "    return result\n"
    )
    implementation_file = tmp_path / "src" / "m.py"
    implementation_file.parent.mkdir(parents=True, exist_ok=True)
    implementation_file.write_text(implementation)

    test_file = tmp_path / "tests" / "test_m.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text(
        "from m import total\n\n"
        "def test_total():\n"
        "    assert total([1, 2]) == 3\n"
    )

    worker = MagicMock()
    worker.generate_refactor.side_effect = RuntimeError(
        "all models exhausted: truncated"
    )
    orchestrator = MagicMock()
    pod = PythonLanguagePod(worker, tmp_path, orchestrator, use_patch_mode=False)
    spec = PodSpec(
        feature_requirement="sum",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=1,
    )

    result = pod.run_refactor(spec)

    worker.generate_refactor.assert_called_once_with(
        spec, current_code=implementation, lint=""
    )
    assert result.passed is True
    assert result.output == (
        "REFACTOR skipped (model reply failed: all models exhausted: truncated); "
        "GREEN code kept"
    )
    assert implementation_file.read_text() == implementation
    orchestrator.pulse.assert_not_called()


def test_patch_refactor_reply_failure_records_failed_gate_and_usage_once(tmp_path):
    implementation = (
        "def total(xs):\n"
        "    result = 0\n"
        "    for x in xs:\n"
        "        result += x\n"
        "    return result\n"
    )
    implementation_file = tmp_path / "src" / "m.py"
    implementation_file.parent.mkdir(parents=True, exist_ok=True)
    implementation_file.write_text(implementation)

    test_file = tmp_path / "tests" / "test_m.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text(
        "from m import total\n\n"
        "def test_total():\n"
        "    assert total([1, 2]) == 3\n"
    )

    worker = MagicMock()
    worker.generate_refactor_patch.side_effect = RuntimeError(
        "all models exhausted: truncated"
    )
    orchestrator = MagicMock()
    pod = PythonLanguagePod(worker, tmp_path, orchestrator, use_patch_mode=True)
    spec = PodSpec(
        feature_requirement="sum",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=1,
    )

    result = pod.run_refactor(spec)

    worker.generate_refactor_patch.assert_called_once_with(
        spec, current_code=implementation, lint=""
    )
    assert result.passed is True
    assert implementation_file.read_text() == implementation
    orchestrator.pulse.assert_not_called()
    assert pod.last_gates[-1] == {
        "gate": "model reply",
        "passed": False,
        "detail": "all models exhausted: truncated",
    }
    assert len(pod.token_usage()) == 1


def test_patch_refactor_forbidden_import_remains_a_failure(tmp_path):
    implementation = (
        "def total(xs):\n"
        "    result = 0\n"
        "    for x in xs:\n"
        "        result += x\n"
        "    return result\n"
    )
    implementation_file = tmp_path / "src" / "m.py"
    implementation_file.parent.mkdir(parents=True, exist_ok=True)
    implementation_file.write_text(implementation)

    test_file = tmp_path / "tests" / "test_m.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text(
        "from m import total\n\n"
        "def test_total():\n"
        "    assert total([1, 2]) == 3\n"
    )

    worker = MagicMock()
    worker.generate_refactor_patch.side_effect = ForbiddenImportError("subprocess")
    orchestrator = MagicMock()
    pod = PythonLanguagePod(
        worker, tmp_path, orchestrator, use_patch_mode=True
    )
    spec = PodSpec(
        feature_requirement="sum",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=1,
    )

    result = pod.run_refactor(spec)

    worker.generate_refactor_patch.assert_called_once_with(
        spec, current_code=implementation, lint=""
    )
    assert result.passed is False
    assert result.error == "ForbiddenImport: subprocess"
    assert implementation_file.read_text() == implementation


def test_patch_refactor_patcher_crash_remains_a_failure(tmp_path):
    implementation = (
        "def total(xs):\n"
        "    result = 0\n"
        "    for x in xs:\n"
        "        result += x\n"
        "    return result\n"
    )
    implementation_file = tmp_path / "src" / "m.py"
    implementation_file.parent.mkdir(parents=True, exist_ok=True)
    implementation_file.write_text(implementation)

    test_file = tmp_path / "tests" / "test_m.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text(
        "from m import total\n\n"
        "def test_total():\n"
        "    assert total([1, 2]) == 3\n"
    )

    worker = MagicMock()
    worker.generate_refactor_patch.return_value = (
        "<<<<<<< SEARCH\n"
        "    result = 0\n"
        "=======\n"
        "    result = 0\n"
        ">>>>>>> REPLACE\n"
    )
    orchestrator = MagicMock()
    pod = PythonLanguagePod(worker, tmp_path, orchestrator, use_patch_mode=True)
    spec = PodSpec(
        feature_requirement="sum",
        test_file=test_file,
        implementation_file=implementation_file,
        cycle_number=1,
    )

    with patch(
        "acezero.agents.python_language_pod.apply_patch",
        side_effect=RuntimeError("patcher crashed"),
    ):
        result = pod.run_refactor(spec)

    worker.generate_refactor_patch.assert_called_once_with(
        spec, current_code=implementation, lint=""
    )
    assert result.passed is False
    assert result.error == "patcher crashed"
    assert pod.last_gates == [
        {"gate": "model reply", "passed": True, "detail": ""}
    ]
    assert len(pod.token_usage()) == 1
    assert implementation_file.read_text() == implementation
    orchestrator.pulse.assert_not_called()
