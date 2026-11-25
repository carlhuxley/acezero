# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Where ACE keeps its own data: playbooks (data/playbooks), the local audit
database (.local/audit.db) and its .env file.

- ACE_HOME, when set, wins.
- A source checkout (a pyproject.toml beside the acezero package) uses the
  checkout, as ACE always has.
- An installed package uses ~/.acezero, never a directory inside
  site-packages.

Resolved on each call, not at import, so tests and callers can set ACE_HOME
late. Pure: stdlib only, no acezero imports.
"""

import os
from pathlib import Path

ENV_VAR = "ACE_HOME"
INSTALLED_HOME = ".acezero"


def ace_home(module_file: str | Path = __file__) -> Path:
    override = os.environ.get(ENV_VAR, "").strip()
    if override:
        return Path(override).expanduser()
    checkout = Path(module_file).resolve().parents[2]
    if (checkout / "pyproject.toml").is_file():
        return checkout
    return Path.home() / INSTALLED_HOME
