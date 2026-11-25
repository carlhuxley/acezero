# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from pathlib import Path

import acezero.cli.project_builder as project_builder
import acezero.cli.project_results as project_results


def test_project_builder_uses_canonical_project_result_types():
    assert project_builder.ModuleStatus is project_results.ModuleStatus
    assert project_builder.ModuleOutcome is project_results.ModuleOutcome
    assert project_builder.ProjectBuildResult is project_results.ProjectBuildResult

    source = Path(project_builder.__file__).read_text()
    assert (
        "from acezero.cli.project_results import ModuleOutcome, ModuleStatus, ProjectBuildResult"
        in source
    )
    assert not any(
        line.startswith(
            ("class ModuleStatus", "class ModuleOutcome", "class ProjectBuildResult")
        )
        for line in source.splitlines()
    )
