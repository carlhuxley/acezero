# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""
ACE MCP Server - Model Context Protocol server for institutional knowledge.

Exposes ACE's CGR³ knowledge service to Claude Code, Claude Desktop,
and other MCP-compatible clients.

Usage:
    # Run as MCP server (stdio mode)
    python -m acezero.mcp

    # With specific playbook
    python -m acezero.mcp --playbook my_project_playbook

    # Query-only mode (no database required)
    python -m acezero.mcp --playbook-file ./playbook.json
"""

from acezero.mcp.server import ACEMCPServer, main

__all__ = ["ACEMCPServer", "main"]
