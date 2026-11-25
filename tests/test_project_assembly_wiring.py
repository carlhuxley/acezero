# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from pathlib import Path

import acezero.cli.project_assembly as project_assembly
import acezero.cli.project_builder as project_builder
from acezero.cli.project_options import ProjectOptions


def test_issue_118_project_builder_delegates_assembly_wiring():
    assert not hasattr(project_builder, "ENTRY_SMOKE_TEST")
    assert not hasattr(project_builder, "entry_smoke_test")
    assert not hasattr(project_builder, "_run_assembly")

    builder = project_builder.ProjectBuilder(options=ProjectOptions(llm_client=object()))
    assert builder._assemble is project_assembly.run_assembly

    source = Path(project_builder.__file__).read_text()
    assert (
        "from acezero.cli.project_assembly import entry_extra_tests, run_assembly"
        in source
    )
    assert "extra_tests = entry_extra_tests(self._entry, src_dir)" in source

    forbidden_prefixes = (
        "ENTRY_SMOKE_TEST =",
        "def entry_smoke_test",
        "def _run_assembly",
    )
    assert not any(
        line.startswith(forbidden)
        for line in source.splitlines()
        for forbidden in forbidden_prefixes
    )
