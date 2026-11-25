# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""What a failed pytest run says about why it failed, in a few lines.

pytest prints each failure (its location and "E" lines) before the warnings
summary, so the end of its output is often only warnings and the count.
failure_digest keeps each failing test's name, location and E lines, then
the count. See features/pytest_failure_digest.feature.
"""

from __future__ import annotations

import re

_HEADING = re.compile(r"=+ (.+) =+")
_BLOCK = re.compile(r"_+ (.+) _+")
_LOCATION = re.compile(r"^(\S+):(\d+): in ")
_LOCAL = re.compile(r"^ {8}(\S+) += ")


def _is_e_line(line: str) -> bool:
    return line.startswith("E ") or line.rstrip() == "E"


def _failure_details(block_lines: list[str]) -> list[str]:
    """Return error lines and any local-variable lines that follow them."""
    details = []
    seen_error = False
    for line in block_lines:
        if line.startswith("E "):
            seen_error = True
            if line.rstrip() != "E":
                details.append(line.rstrip())
        elif seen_error:
            local = _LOCAL.match(line)
            if local and local.group(1).isidentifier():
                details.append(line.rstrip())
    return details


def failure_digest(output: str, limit: int) -> str:
    """Each failing test's name, location and E lines, then pytest's count,
    within limit characters; the output's end when it has no failures."""
    if limit <= 0:
        return ""

    lines = output.splitlines()
    headings = []

    for index, line in enumerate(lines):
        match = _HEADING.fullmatch(line.strip())
        if match:
            headings.append((index, match.group(1)))

    parts = []
    for heading_index, (start, heading_text) in enumerate(headings):
        if heading_text not in ("FAILURES", "ERRORS"):
            continue

        end = headings[heading_index + 1][0] if heading_index + 1 < len(headings) else len(lines)
        block_starts = []
        for index in range(start + 1, end):
            match = _BLOCK.fullmatch(lines[index].strip())
            if match:
                block_starts.append((index, match.group(1)))

        for block_index, (block_start, name) in enumerate(block_starts):
            block_end = (
                block_starts[block_index + 1][0]
                if block_index + 1 < len(block_starts)
                else end
            )
            block_lines = lines[block_start + 1:block_end]
            first_error_index = next(
                (
                    index
                    for index, line in enumerate(block_lines)
                    if _is_e_line(line)
                ),
                len(block_lines),
            )
            locations = [
                match
                for line in block_lines[:first_error_index]
                if (match := _LOCATION.match(line))
            ]

            title = name
            if locations:
                title += f" ({locations[-1].group(1)}:{locations[-1].group(2)})"

            details = _failure_details(block_lines)
            parts.append([title, *details])

    if not parts:
        return output[-limit:]

    summary = next(
        (
            text
            for _, text in reversed(headings)
            if " failed" in text or " error" in text
        ),
        None,
    )
    def render_blocks() -> str:
        return "\n".join("\n".join(part) for part in parts)

    def remove_last_local() -> bool:
        for part in reversed(parts):
            for index in range(len(part) - 1, 0, -1):
                if _LOCAL.match(part[index]):
                    del part[index]
                    return True
        return False

    blocks = render_blocks()
    while len("\n".join([blocks, summary]) if summary is not None else blocks) > limit:
        if not remove_last_local():
            break
        blocks = render_blocks()

    if summary is not None:
        digest = "\n".join([blocks, summary]) if blocks else summary
        if len(digest) > limit:
            suffix = "…\n" + summary
            if len(suffix) > limit:
                return summary[-limit:]
            block_limit = max(0, limit - len(suffix))
            return blocks[:block_limit] + suffix
        return digest

    if len(blocks) > limit:
        return blocks[:max(0, limit - 1)] + "…"
    return blocks
