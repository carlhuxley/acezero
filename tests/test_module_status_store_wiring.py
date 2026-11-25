# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from pathlib import Path

import acezero.cli.project_builder as project_builder


def test_project_builder_uses_module_status_store_wiring():
    source_path = (
        Path(__file__).parents[1] / "acezero" / "cli" / "project_builder.py"
    )
    source = source_path.read_text()

    assert not hasattr(project_builder, "MODULE_STATUS_RELPATH")
    assert not hasattr(project_builder, "_load_module_status")
    assert not hasattr(project_builder, "_save_module_status")
    assert (
        "from acezero.cli.module_status_store import load_module_status, save_module_status"
        in source
    )
    assert "load_module_status(project_root)" in source
    assert "save_module_status(project_root, module_status)" in source
    assert not any(
        line.startswith("MODULE_STATUS_RELPATH =") for line in source.splitlines()
    )
