# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from pathlib import Path

import acezero.cli.project_builder as project_builder
from acezero.cli.batch_module_build import ModuleBuildRequest
from acezero.cli.project_options import ProjectOptions
from acezero.contracts.project_architect import ModuleSpec


def test_project_builder_routes_iterative_modules_through_request_api(tmp_path, monkeypatch):
    assert not hasattr(project_builder, "_render_dependency_context")
    assert not hasattr(project_builder.ProjectBuilder, "_build_module_iterative")
    assert not hasattr(project_builder.ProjectBuilder, "_try_scaffold_module")

    src = tmp_path / "src"
    tests = tmp_path / "tests"
    src.mkdir(parents=True, exist_ok=True)
    tests.mkdir(parents=True, exist_ok=True)
    feature_path = tmp_path / "widget.feature"
    feature_path.write_text("Feature: widget\n", encoding="utf-8")

    module = ModuleSpec(
        "widget",
        "the widget module",
        feature_path=feature_path,
    )
    impl_path = src / "widget.py"
    test_path = tests / "test_widget.py"

    def runner_factory():
        return None

    builder = project_builder.ProjectBuilder(
        options=ProjectOptions(llm_client=object(), diff_editing=True),
        iterative_runner_factory=runner_factory,
    )

    calls = []
    scalar_result = object()

    def record_build(request, *, make_runner, diff_editing):
        calls.append((request, make_runner, diff_editing))
        return scalar_result

    monkeypatch.setattr(
        project_builder, "build_iterative_module", record_build, raising=False
    )

    result = builder._build_module(module, [], impl_path, test_path, {})

    assert result is scalar_result
    assert len(calls) == 1
    request, make_runner, diff_editing = calls[0]
    assert request == ModuleBuildRequest(
        module,
        impl_path,
        test_path,
        (),
        {},
        existing_code=None,
        entry=False,
    )
    assert make_runner == builder._make_iterative_runner
    assert diff_editing is True
    source = Path(project_builder.__file__).read_text(encoding="utf-8")
    assert (
        "from acezero.cli.iterative_module_build import build_iterative_module"
        in source
    )
