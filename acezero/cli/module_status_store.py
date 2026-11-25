# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Per-module build status of an `ace project` target (issue #118).

Kept in the target project so `--resume` can tell a module that actually
passed from one that merely left files on disk after failing (issue #52).
Moved out of project_builder.py; a status file that is not a JSON object now
loads as empty instead of breaking the build.
"""

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

# Relative to project_root.
MODULE_STATUS_RELPATH = Path(".ace") / "module_status.json"


def _module_status_path(project_root: Path) -> Path:
    return Path(project_root) / MODULE_STATUS_RELPATH


def save_module_status(project_root: Path, status: dict[str, str]) -> None:
    """Write the status mapping as sorted, indented JSON. Best effort: an
    OSError is logged as a warning, never raised."""
    path = _module_status_path(project_root)
    serialized_status = json.dumps(status, indent=2, sort_keys=True)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(serialized_status, encoding="utf-8")
    except OSError:
        logger.warning("failed to persist module status", exc_info=True)


def load_module_status(project_root: Path) -> dict[str, str]:
    """The saved status mapping, or {} when the file is missing, unreadable,
    not JSON, or not a JSON object."""
    path = _module_status_path(project_root)
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return parsed if isinstance(parsed, dict) else {}
