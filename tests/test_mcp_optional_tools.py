# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Loading the MCP server imports no plugin package (any acezero_* package
beside core's own); the tools that need one come from plugins
(features/mcp_toolset_plugin.feature,
features/model_router_plugin.feature)."""
import subprocess
import sys
from pathlib import Path


def test_loading_the_server_imports_no_optional_package():
    code = (
        "import sys, acezero.mcp.tools; "
        "sys.exit(1 if any(m.split('.')[0].startswith('acezero_') for m in sys.modules) else 0)"
    )
    assert subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).parents[1]).returncode == 0
