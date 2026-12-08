# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from unittest.mock import MagicMock

from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod


def test_refactor_stages_external_source_package_python_files_only(tmp_path):
    src = tmp_path / "src"
    (src / "__init__.py").parent.mkdir(parents=True, exist_ok=True)
    (src / "__init__.py").write_text("")
    (src / "export.py").write_text("VALUE = 1\n")

    test_file = tmp_path / "tests" / "test_export.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("from src.export import VALUE\n\n\ndef test_export():\n    assert VALUE == 1\n")

    package = tmp_path / "site" / "corepkg"
    package.mkdir(parents=True, exist_ok=True)
    (package / "__init__.py").write_text("")
    (package / "util.py").write_text("X = 1\n")
    (package / "sub").mkdir(parents=True, exist_ok=True)
    (package / "sub" / "deep.py").write_text("Y = 2\n")
    (package / "__pycache__").mkdir()
    (package / "__pycache__" / "junk.py").write_text("")
    (package / "attempts").mkdir()
    (package / "attempts" / "old.py").write_text("")

    worker = MagicMock()
    worker.generate_refactor.return_value = "VALUE = 1\n"
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="1 passed")

    pod = PythonLanguagePod(
        worker,
        tmp_path,
        orchestrator,
        use_patch_mode=False,
        package_layout=True,
        source_packages=[package],
    )
    spec = PodSpec(
        feature_requirement="Keep the export unchanged",
        test_file=test_file,
        implementation_file=src / "export.py",
        cycle_number=1,
    )

    pod.run_refactor(spec)

    assert orchestrator.pulse.call_args_list[-1].args[0] == {
        "src/__init__.py": "",
        "src/export.py": "VALUE = 1\n",
        "tests/test_export.py": (
            "from src.export import VALUE\n\n\ndef test_export():\n    assert VALUE == 1\n"
        ),
        "corepkg/__init__.py": "",
        "corepkg/util.py": "X = 1\n",
        "corepkg/sub/deep.py": "Y = 2\n",
    }


def test_refactor_project_file_wins_over_same_key_in_source_package(tmp_path):
    src = tmp_path / "src"
    src.mkdir(parents=True, exist_ok=True)
    (src / "__init__.py").write_text("")
    (src / "export.py").write_text("VALUE = 1\n")

    test_file = tmp_path / "tests" / "test_export.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text(
        "from src.export import VALUE\n\n\ndef test_export():\n    assert VALUE == 1\n"
    )

    package = tmp_path / "site" / "src"
    package.mkdir(parents=True, exist_ok=True)
    (package / "__init__.py").write_text("")
    (package / "export.py").write_text("VALUE = 99\n")

    worker = MagicMock()
    worker.generate_refactor.return_value = "VALUE = 1\n"
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="1 passed")

    pod = PythonLanguagePod(
        worker,
        tmp_path,
        orchestrator,
        use_patch_mode=False,
        package_layout=True,
        source_packages=[package],
    )
    spec = PodSpec(
        feature_requirement="Keep the export unchanged",
        test_file=test_file,
        implementation_file=src / "export.py",
        cycle_number=1,
    )

    pod.run_refactor(spec)

    assert orchestrator.pulse.call_args_list[-1].args[0]["src/export.py"] == "VALUE = 1\n"


def test_flat_layout_ignores_source_packages(tmp_path):
    src = tmp_path / "src"
    src.mkdir(parents=True, exist_ok=True)
    (src / "__init__.py").write_text("")
    (src / "export.py").write_text("VALUE = 1\n")

    test_file = tmp_path / "tests" / "test_export.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text(
        "from src.export import VALUE\n\n\ndef test_export():\n    assert VALUE == 1\n"
    )

    package = tmp_path / "site" / "corepkg"
    package.mkdir(parents=True, exist_ok=True)
    (package / "__init__.py").write_text("")
    (package / "util.py").write_text("X = 1\n")
    (package / "sub").mkdir(parents=True, exist_ok=True)
    (package / "sub" / "deep.py").write_text("Y = 2\n")

    worker = MagicMock()
    worker.generate_refactor.return_value = "VALUE = 1\n"
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="1 passed")

    pod = PythonLanguagePod(
        worker,
        tmp_path,
        orchestrator,
        use_patch_mode=False,
        package_layout=False,
        source_packages=[package],
    )
    spec = PodSpec(
        feature_requirement="Keep the export unchanged",
        test_file=test_file,
        implementation_file=src / "export.py",
        cycle_number=1,
    )

    pod.run_refactor(spec)

    files = orchestrator.pulse.call_args_list[-1].args[0]
    assert not any(key.startswith("corepkg/") for key in files)
    assert "util.py" not in files
    assert "deep.py" not in files


# Glue, written by hand (features/edit_file_staging.feature part 2): the
# factory resolves sandbox_source_packages to installed package directories.

def test_factory_passes_installed_package_directories_to_the_pod(tmp_path):
    from pathlib import Path

    import acezero
    from acezero.cli.config import ProjectConfig
    from acezero.cli.factory import build_agent

    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    config = ProjectConfig(
        project_root=tmp_path, test_dir=tmp_path / "tests", src_dir=tmp_path / "src",
        playbook_id="p", max_iterations=1, sandbox_layout="package",
        sandbox_source_packages=["acezero"],
    )
    pod = build_agent(config).runner._pod
    assert pod._source_packages == (Path(acezero.__file__).parent,)


def test_factory_refuses_a_name_that_is_not_an_installed_package(tmp_path):
    import pytest

    from acezero.cli.config import ProjectConfig
    from acezero.cli.factory import build_agent

    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    for name in ("no_such_package_xyz", "json.decoder"):
        config = ProjectConfig(
            project_root=tmp_path, test_dir=tmp_path / "tests", src_dir=tmp_path / "src",
            playbook_id="p", max_iterations=1, sandbox_layout="package",
            sandbox_source_packages=[name],
        )
        with pytest.raises(ValueError, match="is not an installed package"):
            build_agent(config)
