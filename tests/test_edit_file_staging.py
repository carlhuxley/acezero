# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from unittest.mock import MagicMock

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod


def test_run_red_stages_extra_target_outside_package_source_root(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src" / "__init__.py").write_text("")
    (tmp_path / "src" / "export.py").write_text("VALUE = 1\n")
    (tmp_path / "scripts" / "boundary.py").write_text("LIMIT = 2\n")

    test_file = tmp_path / "tests" / "test_export.py"
    test_source = "def test_export_value():\n    assert True\n"
    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.generate_test.return_value = test_source

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=False, output="1 failed")
    pod = PythonLanguagePod(worker, tmp_path, orchestrator, package_layout=True)
    spec = PodSpec(
        feature_requirement="Export VALUE",
        test_file=test_file,
        implementation_file=tmp_path / "src" / "export.py",
        cycle_number=1,
        extra_target_files=[tmp_path / "scripts" / "boundary.py"],
    )

    pod.run_red(spec)

    files = orchestrator.pulse.call_args_list[-1].args[0]
    assert files["scripts/boundary.py"] == "LIMIT = 2\n"
    assert files["src/export.py"] == "VALUE = 1\n"
    assert "tests/test_export.py" in files
    assert test_source in files["tests/test_export.py"]


def test_run_refactor_stages_extra_target_outside_package_source_root(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src" / "__init__.py").write_text("")
    (tmp_path / "src" / "export.py").write_text("VALUE = 1\n")
    (tmp_path / "scripts" / "boundary.py").write_text("LIMIT = 2\n")
    test_source = "def test_export_value():\n    assert True\n"
    (tmp_path / "tests" / "test_export.py").write_text(test_source)

    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.generate_refactor.return_value = "VALUE = 1\n"
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="1 passed")
    pod = PythonLanguagePod(
        worker, tmp_path, orchestrator, use_patch_mode=False, package_layout=True
    )
    spec = PodSpec(
        feature_requirement="Export VALUE",
        test_file=tmp_path / "tests" / "test_export.py",
        implementation_file=tmp_path / "src" / "export.py",
        cycle_number=1,
        extra_target_files=[tmp_path / "scripts" / "boundary.py"],
    )

    pod.run_refactor(spec)

    assert orchestrator.pulse.call_args_list[-1].args[0] == {
        "src/__init__.py": "",
        "src/export.py": "VALUE = 1\n",
        "scripts/boundary.py": "LIMIT = 2\n",
        "tests/test_export.py": test_source,
    }


def test_run_refactor_without_extra_targets_stages_only_package_files(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src" / "__init__.py").write_text("")
    (tmp_path / "src" / "export.py").write_text("VALUE = 1\n")
    test_source = "def test_export_value():\n    assert True\n"
    test_file = tmp_path / "tests" / "test_export.py"
    test_file.write_text(test_source)

    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.generate_refactor.return_value = "VALUE = 1\n"
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="1 passed")
    pod = PythonLanguagePod(
        worker, tmp_path, orchestrator, use_patch_mode=False, package_layout=True
    )
    spec = PodSpec(
        feature_requirement="Export VALUE",
        test_file=test_file,
        implementation_file=tmp_path / "src" / "export.py",
        cycle_number=1,
    )

    pod.run_refactor(spec)

    assert orchestrator.pulse.call_args_list[-1].args[0] == {
        "src/__init__.py": "",
        "src/export.py": "VALUE = 1\n",
        "tests/test_export.py": test_source,
    }
