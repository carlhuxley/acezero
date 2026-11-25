# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""One version, acezero.__version__: the CLI and the MCP server report it,
and ACEZero's pyproject.toml reads it rather than repeating it."""

import json
import subprocess
import sys
import tomllib
from pathlib import Path

import acezero

ROOT = Path(__file__).resolve().parents[1]


def test_the_package_has_a_version():
    assert acezero.__version__ == "0.1.0"


def test_ace_version_prints_it(capsys):
    from acezero.cli.main import main

    try:
        main(["--version"])
    except SystemExit as exc:
        assert exc.code == 0
    assert capsys.readouterr().out.strip() == f"ace {acezero.__version__}"


def test_the_mcp_server_reports_acezero_and_its_version():
    request = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
               "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                          "clientInfo": {"name": "test", "version": "0"}}}
    result = subprocess.run(
        [sys.executable, "-m", "acezero.mcp", "--no-tdd"],
        input=json.dumps(request) + "\n", capture_output=True, text=True, timeout=120,
    )
    reply = json.loads(result.stdout.splitlines()[0])
    assert reply["result"]["serverInfo"] == {"name": "acezero", "version": acezero.__version__}


def test_acezero_pyproject_reads_the_version_from_the_package():
    packaging = ROOT / "packaging" / "acezero" / "pyproject.toml"
    if not packaging.is_file():  # the open-source tree, where it is the root pyproject
        packaging = ROOT / "pyproject.toml"
    data = tomllib.loads(packaging.read_text())
    assert "version" in data["project"]["dynamic"]
    assert data["tool"]["setuptools"]["dynamic"]["version"] == {"attr": "acezero.__version__"}
