# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import inspect

from acezero.cli.project_builder import ProjectBuilder
from acezero.cli.project_options import ProjectOptions


def test_project_builder_wires_explicit_project_options_role_settings():
    a = object()
    w = object()
    options = ProjectOptions(
        llm_client=a,
        model_id="m",
        worker_llm=w,
        diff_editing=True,
        import_allow=("subprocess",),
        entry="app",
    )

    builder = ProjectBuilder(options=options)

    assert builder._options is options
    assert builder._llm is a
    assert builder._worker_llm is w
    assert builder._worker_model_id == "m"
    assert builder._repair_llm is w
    assert builder._diff_editing is True
    assert builder._import_allow == ("subprocess",)
    assert builder._entry == "app"


def test_project_builder_keeps_runner_factory_seam_with_options():
    options = ProjectOptions(llm_client=object())

    def f():
        pass

    builder = ProjectBuilder(options=options, iterative_runner_factory=f)
    assert builder._make_iterative_runner is f


def test_project_builder_requires_options_with_only_test_seams():
    signature = inspect.signature(ProjectBuilder.__init__)
    parameters = list(signature.parameters.values())

    assert [parameter.name for parameter in parameters] == [
        "self",
        "options",
        "audit_client",
        "architect_factory",
        "builder_factory",
        "iterative_runner_factory",
        "assembler",
        "learn_gate_factory",
    ]
    assert parameters[1].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert parameters[1].default is inspect.Parameter.empty
    assert all(
        parameter.kind is inspect.Parameter.KEYWORD_ONLY
        and parameter.default is None
        for parameter in parameters[2:]
    )

    a = object()
    assert ProjectBuilder(ProjectOptions(llm_client=a, diff_editing=True))._diff_editing is True
