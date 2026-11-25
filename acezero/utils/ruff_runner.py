# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Run the target project's ruff on one file's code, host-side.

Hand-written glue for features/lint_feedback.feature: ACE's import filter
blocks subprocess. Ruff only parses source and never runs it, so it needs no
sandbox: the code goes in on stdin with --stdin-filename, from the project
root, so the project's own ruff configuration applies.
"""

import shutil
import subprocess
from pathlib import Path

from acezero.utils.lint_feedback import parse_ruff_concise


def _ruff(project_root: Path) -> str | None:
    local = project_root / ".venv" / "bin" / "ruff"
    return str(local) if local.is_file() else shutil.which("ruff")


def run_ruff(project_root, rel_path, code, *, fix=False):
    """(findings, code after safe fixes) for code as rel_path, or None when
    the project has no ruff or it cannot run. Without fix, the code comes
    back unchanged."""
    ruff = _ruff(Path(project_root))
    if ruff is None:
        return None
    cmd = [ruff, "check", "--output-format", "concise", "--no-cache",
           *(["--fix"] if fix else []), "--stdin-filename", str(rel_path), "-"]
    try:
        result = subprocess.run(
            cmd, input=code, capture_output=True, text=True, cwd=project_root, timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode not in (0, 1):  # 2: ruff itself failed (config, crash)
        return None
    # With --fix ruff prints the fixed code on stdout and its findings on
    # stderr; without it, the findings on stdout.
    if fix:
        return parse_ruff_concise(result.stderr), result.stdout
    return parse_ruff_concise(result.stdout), code
