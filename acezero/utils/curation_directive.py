# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Validate, plan and apply an ace.curation_directive/1 file.

Spec: features/curation_directive.feature. An external judge proposes
which learned bullets to deprecate and which lessons to add; a person
reviews the directive, and `ace apply-directive` carries it out. Nothing
here touches a playbook directly: `apply_plan` calls the writer it is
given.
"""

from __future__ import annotations

import hashlib
import unicodedata


def content_hash(content: str) -> str:
    """Return the 16-char SHA-256 hex prefix of whitespace-stripped content.

    Matches DeltaBullet.content_hash semantics.
    """
    return hashlib.sha256(content.strip().encode()).hexdigest()[:16]


def visible_text(text: str) -> str:
    """Return text with Unicode category-C characters escaped for display."""
    control_escapes = {"\r": "\\r", "\n": "\\n", "\t": "\\t"}
    escaped = []
    for char in text:
        if not unicodedata.category(char).startswith("C"):
            escaped.append(char)
            continue

        if char in control_escapes:
            escaped.append(control_escapes[char])
            continue

        codepoint = ord(char)
        if codepoint < 0x100:
            escaped.append(f"\\x{codepoint:02x}")
        elif codepoint < 0x10000:
            escaped.append(f"\\u{codepoint:04x}")
        else:
            escaped.append(f"\\U{codepoint:08x}")
    return "".join(escaped)


SCHEMA = "ace.curation_directive/1"
LEGACY_SCHEMAS: frozenset[str] = frozenset()
STATUSES = frozenset({"proposed", "skipped"})
_HEX = frozenset("0123456789abcdef")

_SOURCE_FIELDS = ("commit", "feature", "playbook_id")

_ACTION_FIELDS = {
    "add": ("playbook_id", "section", "content", "reason"),
    "deprecate": ("playbook_id", "bullet_id", "content_hash", "reason"),
}


def _nonempty_str(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_content_hash(value: str) -> bool:
    """True when `value` looks like a content_hash(): 16 lowercase hex chars."""
    return len(value) == 16 and set(value) <= _HEX


def _missing_fields(obj: dict, fields, prefix: str) -> list[str]:
    """Return errors for each of `fields` in `obj` that is not a non-empty string."""
    return [
        f"{prefix}.{field}: must be a non-empty string"
        for field in fields
        if not _nonempty_str(obj.get(field))
    ]


def _playbook_mismatch(playbook_id, source_playbook_id) -> list[str]:
    """Flag an action whose playbook_id differs from source.playbook_id."""
    if (
        _nonempty_str(source_playbook_id)
        and _nonempty_str(playbook_id)
        and playbook_id != source_playbook_id
    ):
        return [
            f"playbook_id {playbook_id!r} does not match source.playbook_id "
            f"{source_playbook_id!r}"
        ]
    return []


def _action_problems(action, source_playbook_id) -> list[str]:
    if not isinstance(action, dict):
        return ["must be an object"]

    op = action.get("op")
    if op in _ACTION_FIELDS:
        problems = [
            f"{field} must be a non-empty string"
            for field in _ACTION_FIELDS[op]
            if not _nonempty_str(action.get(field))
        ]
        if op == "deprecate":
            digest = action.get("content_hash")
            if _nonempty_str(digest) and not _is_content_hash(digest):
                problems.append("content_hash must be a 16-char lowercase hex string")
        if op == "add" and not isinstance(action.get("curated", True), bool):
            problems.append("curated must be true or false")
    else:
        problems = [f"op must be one of {sorted(_ACTION_FIELDS)}, got {op!r}"]

    problems.extend(_playbook_mismatch(action.get("playbook_id"), source_playbook_id))
    return problems


def _validate_action(index: int, action, source_playbook_id=None) -> list[str]:
    problems = _action_problems(action, source_playbook_id)
    if not problems:
        return []
    return [f"action {index}: " + "; ".join(problems)]


def _validate_source(source) -> list[str]:
    if not isinstance(source, dict):
        return ["source: must be an object"]
    return _missing_fields(source, _SOURCE_FIELDS, "source")


def _validate_reason(directive: dict) -> list[str]:
    if "reason" not in directive:
        return ["reason: missing (use null when there is none)"]
    reason = directive["reason"]
    if reason is not None and not isinstance(reason, str):
        return ["reason: must be a string or null"]
    return []


def _validate_actions(actions, source_playbook_id=None) -> list[str]:
    if not isinstance(actions, list):
        return ["actions: must be a list"]
    errors: list[str] = []
    for index, action in enumerate(actions):
        errors.extend(_validate_action(index, action, source_playbook_id))
    return errors


def validate_directive(directive) -> list[str]:
    """Return a list of human-readable problems with `directive`; [] when valid."""
    if not isinstance(directive, dict):
        return ["directive: must be an object"]
    errors: list[str] = []

    schema = directive.get("schema")
    if schema != SCHEMA and schema not in LEGACY_SCHEMAS:
        errors.append(f"schema: must be {SCHEMA!r}, got {schema!r}")

    source = directive.get("source")
    errors.extend(_validate_source(source))

    status = directive.get("status")
    if status not in STATUSES:
        errors.append(f"status: must be one of {sorted(STATUSES)}, got {status!r}")

    errors.extend(_validate_reason(directive))
    source_playbook_id = source.get("playbook_id") if isinstance(source, dict) else None
    errors.extend(_validate_actions(directive.get("actions"), source_playbook_id))

    return errors


def _stale_reason(action: dict, bullet_content) -> str | None:
    """Explain why a deprecate action is stale, or return None when it still applies."""
    current = bullet_content(action.get("playbook_id"), action.get("bullet_id"))
    if current is None:
        return "bullet not found"
    if content_hash(current) != action.get("content_hash"):
        return "content changed"
    return None


def _plan_action(index: int, action: dict, bullet_content) -> dict:
    """Plan one action: what applying it would do, and why not when stale."""
    op = action.get("op")
    entry = {**action}
    entry.update({
        "index": index,
        "op": op,
        "playbook_id": action.get("playbook_id"),
        "bullet_id": action.get("bullet_id"),
        "outcome": op,
        "why": None,
    })
    if op == "deprecate":
        why = _stale_reason(action, bullet_content)
        if why is not None:
            entry["outcome"] = "stale"
            entry["why"] = why
    return entry


def plan_directive(directive, *, bullet_content) -> list[dict]:
    """Return one plan entry per action of a valid `directive`.

    `bullet_content(playbook_id, bullet_id)` returns the bullet's current
    content, or None when it does not exist. Each entry has `index`, `op`,
    `playbook_id`, `bullet_id`, `outcome` ("add", "deprecate" or "stale") and
    `why` (None unless stale). Raises ValueError for an invalid directive.
    """
    errors = validate_directive(directive)
    if errors:
        raise ValueError("invalid directive: " + "; ".join(errors))
    return [
        _plan_action(index, action, bullet_content)
        for index, action in enumerate(directive["actions"])
    ]


class ApplyError(Exception):
    """A writer call failed partway through apply_plan.

    `results` holds the results of the entries applied before the failure;
    `error` (and `__cause__`) is the writer's exception.
    """

    def __init__(self, results: list[dict], error: BaseException):
        """Keep the results applied so far and the writer's exception."""
        super().__init__(results, error)
        self.results = results
        self.error = error

    def __str__(self) -> str:
        """How many results were applied before the failure, and the error."""
        return f"apply failed after {len(self.results)} result(s): {self.error}"


def _result(entry: dict, outcome: str, why=None, bullet_id=None) -> dict:
    """The plan entry (every action field, so the receipt keeps each
    content_hash and reason) with its outcome after applying."""
    result = {**entry, "outcome": outcome, "why": why}
    if bullet_id is not None:
        result["bullet_id"] = bullet_id
    return result


def _apply_entry(entry: dict, writer) -> dict:
    outcome = entry.get("outcome")
    if outcome == "stale":
        return _result(entry, "stale", entry.get("why"))
    op = entry.get("op")
    reason = entry.get("reason")
    if op == "deprecate":
        removed = writer.deprecate(entry.get("playbook_id"), entry.get("bullet_id"), reason)
        if removed:
            return _result(entry, "deprecated")
        return _result(entry, "gone", "bullet not found")
    if op == "add":
        new_id = writer.add(
            entry.get("playbook_id"), entry.get("section"), entry.get("content"), reason,
            curated=entry.get("curated", False),
        )
        if new_id is None:
            return _result(entry, "redundant", "duplicate content")
        return _result(entry, "added", bullet_id=new_id)
    return _result(entry, "skipped", f"unknown op {op!r}")


def apply_plan(plan, *, writer) -> list[dict]:
    """Apply each non-stale plan entry through `writer`, in order.

    `writer.deprecate(playbook_id, bullet_id, reason) -> bool` and
    `writer.add(playbook_id, section, content, reason, *, curated) -> str | None`,
    where curated is the add's "curated" (default False).
    Stale entries are reported without calling the writer. Each result has
    `index`, `op`, `playbook_id`, `bullet_id`, `outcome` ("deprecated",
    "added", "stale", "gone", "redundant" or "skipped") and `why`.
    "gone" means the writer no longer held the bullet to deprecate;
    "redundant" means the writer already held the content to add.
    Raises ApplyError (carrying the results so far and the writer's
    exception) when a writer call fails; later entries are not applied.
    """
    results: list[dict] = []
    for entry in plan:
        try:
            results.append(_apply_entry(entry, writer))
        except Exception as exc:
            raise ApplyError(list(results), exc) from exc
    return results
