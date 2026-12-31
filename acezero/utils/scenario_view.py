# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Scenario text selection utilities for Gherkin feature views."""


def _scenario_title(line):
    """Return a scenario title and outline flag, or None for other lines."""
    text = line.strip()
    lowered = text.lower()
    for keyword, is_outline in (
        ("scenario template:", True),
        ("scenario outline:", True),
        ("scenario:", False),
    ):
        if lowered.startswith(keyword):
            return text[len(keyword):].strip(), is_outline
    return None


def _attached_start(lines, index):
    """Return the start of the contiguous tags and comments above a scenario."""
    start = index
    while start > 0 and lines[start - 1].strip().startswith(("@", "#")):
        start -= 1
    return start


def _example_selector(name):
    """Split an optional example-row selector from a scenario name."""
    marker = " [example "
    start = name.lower().rfind(marker)
    if start == -1 or not name.endswith("]"):
        return name, None
    number = name[start + len(marker):-1]
    if not number.isdigit():
        return name, None
    return name[:start], int(number)


def _is_table_row(line):
    """Return whether a line is a Gherkin table row."""
    text = line.strip()
    return text.startswith("|") and text.endswith("|")


def _gherkin_content_lines(lines):
    """Return which lines are outside Gherkin doc strings."""
    content_lines = []
    delimiter = None
    for line in lines:
        text = line.strip()
        if delimiter is not None:
            content_lines.append(False)
            if text == delimiter:
                delimiter = None
        elif text.startswith(('"""', "```")):
            delimiter = text[:3]
            content_lines.append(False)
        else:
            content_lines.append(True)
    return content_lines


def _filter_example_rows(lines, example_number):
    """The outline's lines with only the numbered example row, or None when
    there is no such row."""
    kept, held, in_table, count = [], [], False, 0
    for line, is_content in zip(lines, _gherkin_content_lines(lines), strict=True):
        is_row = is_content and _is_table_row(line)
        if is_content and line.strip().lower().startswith(("examples:", "scenarios:")):
            held, in_table = [line], False
        elif held and in_table and is_row:
            count += 1
            if count == example_number:
                kept += [*held, line]
        elif held and not in_table:
            held.append(line)
            in_table = is_row
        else:
            held = []
            kept.append(line)
    return kept if 1 <= example_number <= count else None


def _scenario_blocks(lines):
    """Each scenario's (title, is_outline, first line, line after its last)."""
    found = [
        (index, _scenario_title(line))
        for index, (line, is_content) in enumerate(zip(lines, _gherkin_content_lines(lines), strict=True))
        if is_content and _scenario_title(line)
    ]
    starts = [_attached_start(lines, index) for index, _ in found]
    return [
        (*title, start, end)
        for (_, title), start, end in zip(found, starts, [*starts[1:], len(lines)], strict=False)
    ]


def scenario_view(feature_text, scenario_name):
    """feature_text with only the named scenario, or unchanged when that
    scenario can't be told for certain."""
    if not scenario_name:
        return feature_text
    lines = feature_text.splitlines()
    blocks = _scenario_blocks(lines)
    example_number = None
    matches = [block for block in blocks if block[0] == scenario_name]
    if not matches:
        outline_name, example_number = _example_selector(scenario_name)
        matches = [block for block in blocks if block[0] == outline_name and block[1]]
    if len(matches) != 1:
        return feature_text

    _, _, start, end = matches[0]
    block = lines[start:end]
    if example_number is not None:
        block = _filter_example_rows(block, example_number)
        if block is None:
            return feature_text
    return "\n".join(lines[:blocks[0][2]] + block).rstrip() + "\n"
