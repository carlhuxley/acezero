# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import ast
import inspect
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import acezero.agents.python_language_pod as python_language_pod
from acezero.agents.import_filter import ForbiddenImportError
from acezero.agents.python_language_pod import PythonLanguagePod
from acezero.cli.config import ProjectConfig
from acezero.cli.project_builder import ProjectBuilder
from acezero.cli.project_options import ProjectOptions


def test_project_config_defaults_dependency_allow_lists_when_unset(tmp_path):
    ace_dir = tmp_path / ".ace"
    ace_dir.mkdir(parents=True, exist_ok=True)
    (ace_dir / "config.yaml").write_text("{}\n")

    config = ProjectConfig.load(tmp_path)

    assert config.import_allow == []
    assert config.allowed_packages == []


def test_project_config_loads_dependency_allow_lists_from_yaml(tmp_path):
    ace_dir = tmp_path / ".ace"
    ace_dir.mkdir(parents=True, exist_ok=True)
    (ace_dir / "config.yaml").write_text(
        "import_allow: [os, subprocess]\nallowed_packages: [yaml]\n"
    )

    config = ProjectConfig.load(tmp_path)

    assert config.import_allow == ["os", "subprocess"]
    assert config.allowed_packages == ["yaml"]


def test_project_config_rejects_unblocked_import_allow_entry(tmp_path):
    ace_dir = tmp_path / ".ace"
    ace_dir.mkdir(parents=True, exist_ok=True)
    (ace_dir / "config.yaml").write_text("import_allow: [subprocess, requests]\n")

    with pytest.raises(ValueError) as exc_info:
        ProjectConfig.load(tmp_path)

    assert str(exc_info.value) == (
        "import_allow: 'requests' is not in the import blocklist "
        "(ctypes, os, shutil, socket, subprocess, sys)"
    )


def test_project_config_rejects_hyphenated_allowed_package_name(tmp_path):
    ace_dir = tmp_path / ".ace"
    ace_dir.mkdir(parents=True, exist_ok=True)
    (ace_dir / "config.yaml").write_text("allowed_packages: [python-dateutil]\n")

    with pytest.raises(ValueError) as exc_info:
        ProjectConfig.load(tmp_path)

    assert str(exc_info.value) == "allowed_packages: 'python-dateutil' is not an import name"


def test_python_language_pod_uses_instance_owned_import_filter(tmp_path):
    PythonLanguagePod(
        worker_agent=SimpleNamespace(llm_client=MagicMock()),
        project_root=tmp_path,
        orchestrator=None,
    )

    assert "import_allow" in inspect.signature(PythonLanguagePod).parameters
    assert not hasattr(python_language_pod, "_import_filter")

    tree = ast.parse(inspect.getsource(PythonLanguagePod))
    check_calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "check"
    ]

    assert check_calls
    assert all(
        isinstance(call.func.value, ast.Attribute)
        and call.func.value.attr == "_import_filter"
        and isinstance(call.func.value.value, ast.Name)
        and call.func.value.value.id == "self"
        for call in check_calls
    )


def test_build_agent_configures_pod_to_allow_project_imports(tmp_path, monkeypatch):
    import acezero.cli.factory as factory

    config = ProjectConfig(
        project_root=tmp_path,
        test_dir=tmp_path / "tests",
        src_dir=tmp_path / "src",
        import_allow=["subprocess"],
    )
    pods = []

    def capture_pod(worker_agent, project_root, orchestrator, **kwargs):
        pod = PythonLanguagePod(
            SimpleNamespace(llm_client=MagicMock()),
            project_root,
            orchestrator,
            **kwargs,
        )
        pods.append(pod)
        return pod

    monkeypatch.setattr(python_language_pod, "PythonLanguagePod", capture_pod)

    factory.build_agent(config, skip_learn=True)

    assert len(pods) == 1
    pods[0]._import_filter.check("import subprocess\n")


def test_default_architect_receives_project_allowed_packages():
    builder = ProjectBuilder(
        options=ProjectOptions(llm_client=object(), allowed_packages=("yaml",)),
    )

    architect = builder._default_architect()

    assert architect._allowed_packages == ("yaml",)


def test_python_language_pod_without_import_allow_blocks_subprocess(tmp_path):
    pod = PythonLanguagePod(
        worker_agent=SimpleNamespace(llm_client=MagicMock()),
        project_root=tmp_path,
        orchestrator=MagicMock(),
    )

    with pytest.raises(ForbiddenImportError, match="subprocess"):
        pod._import_filter.check("import subprocess\nsubprocess.run(['ls'])\n")


def test_python_language_pod_allows_configured_import_and_blocks_other_imports(tmp_path):
    pod = PythonLanguagePod(
        worker_agent=SimpleNamespace(llm_client=MagicMock()),
        project_root=tmp_path,
        orchestrator=MagicMock(),
        import_allow=("subprocess",),
    )

    pod._import_filter.check("import subprocess\nsubprocess.run(['ls'])\n")

    with pytest.raises(ForbiddenImportError, match="socket"):
        pod._import_filter.check("import socket\n")


def test_python_language_pod_import_allow_os_permits_system(tmp_path):
    pod = PythonLanguagePod(
        worker_agent=SimpleNamespace(llm_client=MagicMock()),
        project_root=tmp_path,
        orchestrator=MagicMock(),
        import_allow=("os",),
    )

    pod._import_filter.check("import os\nos.system('ls')\n")


def test_project_builder_iterative_runner_allows_configured_subprocess_import(tmp_path):
    builder = ProjectBuilder(
        options=ProjectOptions(llm_client=MagicMock(), import_allow=("subprocess",)),
    )
    builder._project_root = tmp_path

    runner, _ = builder._default_iterative_runner(tmp_path / "src", tmp_path / "tests")

    runner._pod._import_filter.check("import subprocess\n")
