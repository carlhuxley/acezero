# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Every Python file in the package and the tests carries the project's
licence header, so a file copied out on its own still says what it is
licensed under (REUSE-style SPDX tags; the full text is in LICENSE)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEADER = (
    "# SPDX-FileCopyrightText: 2025 Carl Huxley",
    "# SPDX-License-Identifier: Apache-2.0",
)
_PREAMBLE = re.compile(r"^#!|^#.*coding[:=]")


def header_lines(source: str) -> list[str]:
    """The first lines after any shebang or encoding line."""
    lines = source.splitlines()
    while lines and _PREAMBLE.match(lines[0]):
        lines.pop(0)
    return lines[: len(HEADER)]


def python_files():
    for tree in ("acezero", "tests"):
        for path in sorted((ROOT / tree).rglob("*.py")):
            if not {"attempts", "__pycache__", "node_modules"} & set(path.parts):
                yield path


def test_every_python_file_has_the_licence_header():
    missing = [
        path.relative_to(ROOT).as_posix() for path in python_files()
        if tuple(header_lines(path.read_text(encoding="utf-8"))) != HEADER
    ]
    assert missing == [], (
        "add these two lines at the top (after any shebang): "
        + " / ".join(HEADER) + f"\nmissing in: {missing}"
    )


def test_the_header_check_skips_a_shebang_and_an_encoding_line():
    source = "#!/usr/bin/env python\n# -*- coding: utf-8 -*-\n" + "\n".join(HEADER) + "\n"
    assert tuple(header_lines(source)) == HEADER
