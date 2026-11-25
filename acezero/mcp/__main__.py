# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""
Entry point for running ACE MCP server as a module.

Usage:
    python -m acezero.mcp
    python -m acezero.mcp --playbook my_playbook
    python -m acezero.mcp --playbook-file ./playbook.json
"""

from acezero.mcp.server import main

if __name__ == "__main__":
    main()
