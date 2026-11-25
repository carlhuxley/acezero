# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""The MCP server lists and accepts the tools that need an optional
package (the model router, the ensemble runner) only
when that package is installed, and imports none of them at load time."""
import subprocess
import sys
from pathlib import Path

import pytest

import acezero.mcp.tools as mcp_tools
from acezero.mcp.tools import ACETools


@pytest.fixture
def tools():
    t = ACETools(playbook_id="pb1")
    t._audit = None
    return t


def _without(monkeypatch, *missing):
    real = mcp_tools._installed
    monkeypatch.setattr(mcp_tools, "_installed", lambda module: module not in missing and real(module))


def _definition(tools, name):
    return next(tool for tool in tools.get_tool_definitions() if tool["name"] == name)


def test_loading_the_server_imports_no_optional_package():
    code = (
        "import sys, acezero.mcp.tools; "
        "sys.exit(1 if any(m.startswith(('acezero.broker', 'acezero.ensemble', 'acezero.benchmark')) "
        "for m in sys.modules) else 0)"
    )
    assert subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).parents[1]).returncode == 0


def test_without_the_ensemble_runner_its_tool_is_neither_listed_nor_accepted(tools, monkeypatch):
    _without(monkeypatch, mcp_tools._ENSEMBLE_PACKAGE)

    names = [tool["name"] for tool in tools.get_tool_definitions()]
    assert "build_feature_ensemble" not in names
    assert "build_feature" in names
    with pytest.raises(ValueError, match="Unknown tool: build_feature_ensemble"):
        tools.call_tool("build_feature_ensemble", {})


def test_without_the_router_build_feature_offers_no_models(tools, monkeypatch):
    _without(monkeypatch, mcp_tools._ROUTER_PACKAGE)

    properties = _definition(tools, "build_feature")["inputSchema"]["properties"]
    assert "models" not in properties
    assert "model" in properties


def test_without_the_router_two_models_are_refused(tools, monkeypatch):
    _without(monkeypatch, mcp_tools._ROUTER_PACKAGE)

    with pytest.raises(ValueError) as raised:
        tools._route_model({"models": ["a/m", "b/m"]}, task_type="python", playbook_id="pb1")

    assert str(raised.value) == "'models' lists 2 models; name one with 'model'"


def test_without_the_router_fewer_than_two_models_need_no_routing(tools, monkeypatch):
    _without(monkeypatch, mcp_tools._ROUTER_PACKAGE)

    assert tools._route_model({"models": ["a/m"]}, task_type="python", playbook_id="pb1") is None


def test_installed_reports_a_missing_package_without_raising():
    assert mcp_tools._installed("src.no_such_package") is False
    assert mcp_tools._installed("src.no_such_package.module") is False
