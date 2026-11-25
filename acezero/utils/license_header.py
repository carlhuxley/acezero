# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""A project's licence header: checking it, finding it, and stamping it.

`ace tdd` stamps the header (.ace/config.yaml's license_header) onto the
Python files a build creates, and onto those whose header the build
removed. See features/license_header_stamp.feature.
"""

from __future__ import annotations

from collections.abc import Sequence


def validate_header(lines: object) -> list[str]:
    """The problems with a configured header; [] when it is usable."""
    if type(lines) not in (list, tuple):
        return ["license_header must be a list of strings"]

    if any(type(line) is not str for line in lines):
        return ["license_header must be a list of strings"]

    if not lines:
        return ["license_header is empty"]

    messages = []
    for line_number, line in enumerate(lines, start=1):
        if "\n" in line:
            messages.append(f"license_header line {line_number} must be one line")
        elif not line.startswith("#"):
            messages.append(f"license_header line {line_number} must start with '#'")
    return messages


def _is_ignorable_line(line: str) -> bool:
    """A shebang or an encoding declaration. Both are comments: a code line
    such as `open(p, encoding="utf-8")` contains "coding=" but is neither."""
    normalized = line.lstrip().lower()
    if not normalized.startswith("#"):
        return False
    return normalized.startswith("#!") or "coding:" in normalized or "coding=" in normalized


def has_header(source: str, header: Sequence[str]) -> bool:
    """Whether source starts with header, after any shebang and encoding lines."""
    lines = source.splitlines()
    position = 0

    while position < len(lines) and _is_ignorable_line(lines[position]):
        position += 1

    if len(lines) - position < len(header):
        return False

    return all(
        lines[position + offset].rstrip() == expected.rstrip()
        for offset, expected in enumerate(header)
    )


def stamp(source: str, header: Sequence[str]) -> str:
    """source with header after its shebang and encoding lines; unchanged when present."""
    if has_header(source, header):
        return source

    lines = source.splitlines(keepends=True)
    position = 0
    while position < len(lines) and _is_ignorable_line(lines[position]):
        position += 1

    prefix = "".join(lines[:position])
    if prefix and not prefix.endswith(("\n", "\r")):
        prefix += "\n"

    header_text = "".join(line.rstrip("\r\n") + "\n" for line in header)
    rest = "".join(lines[position:])
    if rest.strip():
        return prefix + header_text + "\n" + rest
    return prefix + header_text


def should_stamp(path: str, before: str | None, after: str | None, header: Sequence[str]) -> bool:
    """Whether a build's .py file needs the header: it was created, or lost it."""
    if type(path) is not str or not path.endswith(".py"):
        return False
    if type(after) is not str or has_header(after, header):
        return False
    if before is None:
        return True
    return type(before) is str and has_header(before, header)
