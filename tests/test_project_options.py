# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import ast
from dataclasses import FrozenInstanceError, fields
from pathlib import Path

import pytest

from acezero.cli.project_options import ProjectOptions


def test_project_options_module_has_only_the_declared_options_and_fields():
    module_path = (
        Path(__file__).resolve().parents[1]
        / "acezero"
        / "cli"
        / "project_options.py"
    )
    tree = ast.parse(module_path.read_text())

    definitions = {
        node.name
        for node in tree.body
        if isinstance(node, (ast.ClassDef, ast.FunctionDef))
    }
    assert definitions == {"ProjectOptions"}

    assert [field.name for field in fields(ProjectOptions)] == [
        "llm_client",
        "model_id",
        "worker_llm",
        "worker_model_id",
        "repair_llm",
        "repair_model_id",
        "escalation_llm",
        "escalation_model_id",
        "playbook_id",
        "team_id",
        "skip_learn",
        "cgr3_retrieval",
        "diff_editing",
        "import_allow",
        "allowed_packages",
        "entry",
    ]


def test_project_options_defaults_are_frozen_and_keyword_only():
    client = object()
    options = ProjectOptions(llm_client=client)

    assert options.llm_client is client
    assert options.model_id == "unknown"
    assert options.entry == ""
    assert options.import_allow == ()
    assert options.allowed_packages == ()
    assert options.skip_learn is False
    assert options.cgr3_retrieval is False
    assert options.diff_editing is False
    assert options.worker_llm is None
    assert options.worker_model_id is None
    assert options.repair_llm is None
    assert options.repair_model_id is None
    assert options.escalation_llm is None
    assert options.escalation_model_id is None
    assert options.playbook_id is None
    assert options.team_id is None

    with pytest.raises(FrozenInstanceError):
        options.diff_editing = True

    with pytest.raises(TypeError):
        ProjectOptions(client)


def test_project_options_role_fallbacks_and_escalation_without_fallback():
    a, w, r = object(), object(), object()

    defaults = ProjectOptions(llm_client=a, model_id="m")
    assert defaults.worker_client is a
    assert defaults.worker_model == "m"
    assert defaults.repair_client is a
    assert defaults.repair_model == "m"

    worker = ProjectOptions(
        llm_client=a,
        model_id="m",
        worker_llm=w,
        worker_model_id="wm",
    )
    assert worker.worker_client is w
    assert worker.worker_model == "wm"
    assert worker.repair_client is w
    assert worker.repair_model == "wm"

    repaired = ProjectOptions(
        llm_client=a,
        model_id="m",
        worker_llm=w,
        worker_model_id="wm",
        repair_llm=r,
        repair_model_id="rm",
    )
    assert repaired.repair_client is r
    assert repaired.repair_model == "rm"

    assert ProjectOptions(llm_client=a).escalation_llm is None


def test_project_options_normalizes_import_and_package_iterables():
    client = object()

    assert ProjectOptions(
        llm_client=client,
        import_allow=["subprocess", "os"],
    ).import_allow == ("subprocess", "os")
    assert ProjectOptions(
        llm_client=client,
        allowed_packages=(package for package in ["yaml"]),
    ).allowed_packages == ("yaml",)
