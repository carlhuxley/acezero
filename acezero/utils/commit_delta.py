# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Pure functions behind ``ace learn-from-commit``.

A build's snapshot (written by ``ace tdd``, see acezero/cli/main.py) holds each
file's content before and after ACE ran. These functions diff that output,
pair it with what was finally committed, and package both with the commit's
"Hand fixes:" paragraph and the audit events the build learned from, for an
offline consumer to judge. Stdlib only; nothing here mutates a playbook.
"""

from __future__ import annotations

import difflib
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from acezero.utils.cycle_routing import summarize_models

TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S.%f"
PAYLOAD_SCHEMA = "ace.commit_delta/1"

LEARNED_EVENT_TYPES = ("PATTERN_LEARNED", "CYCLE_COMPLETED")


def _parse_payload(raw):
    """Parse a JSON payload column into a dict (empty dict when unparseable)."""
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str):
        return {}
    try:
        value = json.loads(raw)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {"value": value}


def learned_events(db_path, playbook_id: str, started_at: str, finished_at: str) -> list[dict]:
    """Return learning audit events for ``playbook_id`` within the build window.

    Events are read from the ``audit_events`` table of the SQLite database at
    ``db_path``, filtered to ``LEARNED_EVENT_TYPES`` with a timestamp between
    ``started_at`` and ``finished_at`` (inclusive), ordered by row id.
    """
    path = Path(db_path)
    if not path.exists():
        return []
    placeholders = ", ".join("?" for _ in LEARNED_EVENT_TYPES)
    query = (
        "SELECT event_id, event_type, timestamp, actor_id, payload FROM audit_events "
        f"WHERE playbook_id = ? AND event_type IN ({placeholders}) "
        "AND timestamp >= ? AND timestamp <= ? ORDER BY id"
    )
    params = (playbook_id, *LEARNED_EVENT_TYPES, started_at, finished_at)
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        rows = conn.execute(query, params).fetchall()
    finally:
        conn.close()
    return [
        {
            "event_id": event_id,
            "event_type": event_type,
            "timestamp": timestamp,
            "actor_id": actor_id,
            "payload": _parse_payload(payload),
        }
        for event_id, event_type, timestamp, actor_id, payload in rows
    ]


HAND_FIXES_PREFIX = "Hand fixes:"
_CO_AUTHORED_BY_PREFIX = "co-authored-by:"


def hand_fixes_section(message: str) -> str | None:
    """Return the commit message's "Hand fixes:" paragraph, or ``None``.

    The section runs from a line starting with ``Hand fixes:`` up to the next
    blank line or ``Co-Authored-By:`` trailer, whichever comes first.
    """
    if not isinstance(message, str):
        return None
    collected: list[str] = []
    for line in message.splitlines():
        stripped = line.strip()
        if not collected:
            # Still searching for the section header.
            if stripped.startswith(HAND_FIXES_PREFIX):
                collected.append(stripped)
            continue
        if not stripped or stripped.lower().startswith(_CO_AUTHORED_BY_PREFIX):
            break
        collected.append(line.rstrip())
    if not collected:
        return None
    return "\n".join(collected).strip()


def now_timestamp() -> str:
    """Current UTC time in the audit log's timestamp format, so snapshot
    times compare as strings against audit_events.timestamp."""
    return datetime.now(UTC).strftime(TIMESTAMP_FORMAT)


def _lines(text: str | None) -> list[str]:
    if text is None:
        return []
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] = lines[-1] + "\n\\ No newline at end of file\n"
    return lines


def generated_patch(files: dict) -> str:
    """Return a unified diff covering every before/after pair in ``files``."""
    chunks: list[str] = []
    for key in sorted(files):
        entry = files[key] or {}
        before = entry.get("before")
        after = entry.get("after")
        if before == after:
            continue
        fromfile = f"a/{key}" if before is not None else "/dev/null"
        tofile = f"b/{key}" if after is not None else "/dev/null"
        diff = difflib.unified_diff(
            _lines(before), _lines(after), fromfile=fromfile, tofile=tofile
        )
        chunks.append("".join(diff))
    return "".join(chunks)


def human_delta(
    path: str, generated: str | None, committed: str | None, committed_path: str | None = None,
) -> str:
    """Unified diff from ACE's generated version to the committed version,
    which lives at committed_path (default path) when the commit renamed it."""
    if generated == committed:
        return ""
    fromfile = f"ace/{path}" if generated is not None else "/dev/null"
    tofile = f"commit/{committed_path or path}" if committed is not None else "/dev/null"
    return "".join(
        difflib.unified_diff(
            _lines(generated), _lines(committed), fromfile=fromfile, tofile=tofile
        )
    )


def _payload_file(path: str, entry: dict, committed_text, committed_path: str) -> dict:
    """Build the payload record pairing one generated file with its commit."""
    before = entry.get("before")
    generated = entry.get("after")
    return {
        "path": path,
        "before": before,
        "generated": generated,
        "committed": committed_text,
        "committed_path": committed_path,
        "ace_patch": generated_patch({path: {"before": before, "after": generated}}),
        "human_delta": human_delta(path, generated, committed_text, committed_path),
    }


def build_payload(
    snapshot: dict,
    *,
    commit: str | None,
    commit_parent: str | None,
    commit_message: str | None,
    committed: dict,
    changed_in_commit=(),
    feature_text: str | None = None,
    events=None,
    renamed=None,
) -> dict:
    """Pair each generated file in ``snapshot`` with its committed version.

    ``committed`` is keyed by snapshot path; ``renamed`` maps a snapshot path
    to its path at the commit when the commit renamed it.
    """
    snapshot = snapshot or {}
    committed = committed or {}
    renamed = renamed or {}
    changed = set(changed_in_commit or ())
    snap_files = snapshot.get("files") or {}
    base_commit = _str_or_none(snapshot.get("base_commit"))

    files = [
        _payload_file(
            path, snap_files.get(path) or {}, committed.get(path), renamed.get(path, path)
        )
        for path in sorted(snap_files)
    ]
    # Files changed by the commit that ACE never touched (snapshot paths,
    # including ones deleted in the commit, and the paths they were renamed
    # to are not "other" files).
    rename_targets = {renamed[path] for path in snap_files if path in renamed}
    other_files_in_commit = sorted(
        path for path in changed if path not in snap_files and path not in rename_targets
    )
    event_list = list(events or [])

    return {
        "schema": PAYLOAD_SCHEMA,
        "commit": commit,
        "commit_parent": commit_parent,
        "base_commit": base_commit,
        "base_matches_parent": base_commit is not None and base_commit == commit_parent,
        "feature": snapshot.get("feature"),
        "feature_text": feature_text,
        "build": {
            "started_at": snapshot.get("started_at"),
            "finished_at": snapshot.get("finished_at"),
            "success": bool(snapshot.get("success", False)),
            "playbook_id": _str_or_none(snapshot.get("playbook_id")),
            "model": _str_or_none(snapshot.get("model")),
        },
        "commit_message": commit_message,
        "hand_fixes": hand_fixes_section(commit_message) if commit_message else None,
        "files": files,
        "other_files_in_commit": other_files_in_commit,
        "learned_events": event_list,
        "models": summarize_models(event_list),
    }


def _str_or_none(value) -> str | None:
    """Return ``value`` if it is a string, otherwise ``None``."""
    return value if isinstance(value, str) else None
