# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Build event log: one JSON line per step of a build, for ace watch.

Spec: features/build_events.feature. Standard library only and imports
nothing from acezero, so it stays standalone. Written as a build runs and
never read by it; a filesystem error disables the log instead of failing
the build.
"""

import json
import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

SCHEMA_VERSION = 1
KINDS = frozenset(
    {
        "build_start",
        "build_end",
        "guard_selection",
        "phase_start",
        "phase_end",
        "prompt_context",
        "test_code",
        "code_diff",
        "pulse",
        "red_rejected",
        "cognitive_trace",
        "bullets_retrieved",
        "bullet_learned",
        "bullet_retired",
        "record_written",
        "reply_delta",
        "scenario_start",
        "scenario_end",
        "build_step",
        "mutation_advice",
        "test_planned",
    }
)


def _ensure_gitignore_entry(path: Path, entry: str) -> None:
    """Add an entry to a gitignore file, preserving existing lines."""
    if not path.exists():
        path.write_text(entry + "\n", encoding="utf-8")
        return

    text = path.read_text(encoding="utf-8")
    if entry in text.splitlines():
        return

    separator = "" if not text or text.endswith("\n") else "\n"
    path.write_text(text + separator + entry + "\n", encoding="utf-8")


class BuildEventLog:
    """Create and append events to a unique build-run JSON Lines file."""

    def __init__(
        self,
        project_root: Path | str,
        feature_stem: str,
        *,
        run_id: str | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        # Normalize before filesystem setup so this stays a Path even if setup fails.
        self.project_root = Path(project_root)
        self.run_id = run_id if run_id is not None else uuid.uuid4().hex
        self._clock = clock if clock is not None else lambda: datetime.now(UTC)
        self._seq = 0
        self._disabled = False
        self._closed = False
        self._warned = False
        self._file = None
        self.path = None

        started_at = self._clock()
        if started_at.tzinfo is None:
            started_at = started_at.replace(tzinfo=UTC)
        else:
            started_at = started_at.astimezone(UTC)
        start_stamp = started_at.strftime("%Y%m%dT%H%M%SZ")

        try:
            directory = self.project_root / ".ace" / "runs"
            directory.mkdir(parents=True, exist_ok=True)
            ignore_path = directory / ".gitignore"
            ignore_entry = "*.events.jsonl"
            _ensure_gitignore_entry(ignore_path, ignore_entry)
            stem = feature_stem
            suffix = 1
            while True:
                extra = "" if suffix == 1 else f"-{suffix}"
                candidate = directory / f"{stem}.{start_stamp}{extra}.events.jsonl"
                try:
                    with candidate.open("x", encoding="utf-8"):
                        pass
                except FileExistsError:
                    suffix += 1
                else:
                    self.path = candidate
                    break
            self._file = self.path.open("a", encoding="utf-8")
        except OSError as error:
            self._disable(error)

    def _disable(self, error: OSError) -> None:
        """Disable the log and warn once about a filesystem error."""
        self._disabled = True
        if self._warned:
            return

        self._warned = True
        logging.getLogger("acezero.ui.build_events").warning(
            "Build event logging disabled after filesystem error: %s", error
        )

    def __enter__(self) -> "BuildEventLog":
        """Return this open build event log."""
        return self

    def __exit__(self, exc_type: object, exc_value: object, traceback: object) -> None:
        """Close the event file when leaving a context."""
        self.close()

    def close(self) -> None:
        """Close the log's event file; repeated calls are safe."""
        if self._closed:
            return None
        self._closed = True
        if self._file is not None:
            try:
                self._file.close()
            except OSError as error:
                self._disable(error)
        return None

    def _write_event(self, event: dict) -> bool:
        """Serialize and flush one event, disabling logging on filesystem errors."""
        if self._file is None:
            return False
        try:
            self._file.write(
                json.dumps(event, ensure_ascii=False, default=str) + "\n"
            )
            self._file.flush()
        except OSError as error:
            self._disable(error)
            return False
        return True

    def emit(
        self,
        kind: str,
        *,
        scenario: str | None = None,
        cycle: int | None = None,
        phase: str | None = None,
        data: dict | None = None,
    ) -> None:
        """Write one event line and flush it; nothing once the log is disabled or closed."""
        if self._disabled or self._closed:
            return None
        if kind not in KINDS:
            raise ValueError(f"unknown build event kind: {kind!r}")
        event = {
            "schema": SCHEMA_VERSION,
            "run_id": self.run_id,
            "seq": self._seq,
            "time": self._clock().isoformat(timespec="milliseconds"),
            "kind": kind,
            "scenario": scenario,
            "cycle": cycle,
            "phase": phase,
            "data": {} if data is None else data,
        }
        if not self._write_event(event):
            return None
        self._seq += 1
        return None


def read_events(path: Path | str) -> list[dict]:
    """Return the decoded events stored in a JSON Lines file."""
    text = Path(path).read_text(encoding="utf-8")
    lines = text.splitlines()
    events = []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            is_unterminated_final_line = (
                number == len(lines) and not text.endswith("\n")
            )
            if is_unterminated_final_line:
                continue
            raise ValueError(f"{path}:{number}: not a JSON object") from None
        if not isinstance(event, dict):
            raise ValueError(f"{path}:{number}: not a JSON object")
        schema = event.get("schema", 0)
        if schema > SCHEMA_VERSION:
            raise ValueError(
                f"{path}:{number}: schema {schema} is newer than {SCHEMA_VERSION}"
            )
        events.append(event)
    return events
