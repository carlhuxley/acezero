# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from pathlib import Path
from unittest.mock import patch

import acezero.cli.project_builder as project_builder
from acezero.cli.batch_module_build import ModuleBuildRequest
from acezero.cli.project_builder import ProjectBuilder
from acezero.cli.project_options import ProjectOptions
from acezero.contracts.project_architect import ModuleSpec


def test_project_builder_routes_batch_build_through_request_object(tmp_path):
    assert not hasattr(project_builder, "_transitive_deps")
    assert not hasattr(project_builder, "_context_from_built")
    assert not hasattr(project_builder, "render_integration_tests")

    src = tmp_path / "src"
    tests = tmp_path / "tests"
    module = ModuleSpec("cli", "the cli module")
    expected_request = ModuleBuildRequest(
        module,
        src / "cli.py",
        tests / "test_cli.py",
        (),
        {},
        existing_code="X = 1\n",
        entry=True,
    )
    sentinel = object()
    calls = []
    architect = object()
    builder = object()
    factory_calls = []

    def architect_factory():
        factory_calls.append("architect")
        return architect

    def builder_factory():
        factory_calls.append("builder")
        return builder

    def record_build(request, *, architect, builder):
        calls.append((request, architect, builder))
        return sentinel

    project = ProjectBuilder(
        options=ProjectOptions(llm_client=object(), entry="cli"),
        architect_factory=architect_factory,
        builder_factory=builder_factory,
    )
    with patch.object(
        project_builder, "build_batch_module", side_effect=record_build, create=True
    ):
        result = project._build_module(
            module,
            [],
            src / "cli.py",
            tests / "test_cli.py",
            {},
            existing_code="X = 1\n",
        )

    assert result is sentinel
    assert len(calls) == 1
    assert calls[0] == (expected_request, architect, builder)
    assert factory_calls == ["architect", "builder"]
    assert (
        "from acezero.cli.batch_module_build import ModuleBuildRequest, build_batch_module"
        in Path(project_builder.__file__).read_text()
    )
