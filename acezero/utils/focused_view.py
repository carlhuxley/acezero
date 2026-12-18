# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Focused source views with unshown definition bodies folded."""

import ast


def focused_view(source, show):
    """Return source with unshown definition bodies folded."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return source
    lines = source.splitlines(keepends=True)
    ranges = []

    def docstring_end(node):
        first_statement = node.body[0] if node.body else None
        if (
            isinstance(first_statement, ast.Expr)
            and isinstance(first_statement.value, ast.Constant)
            and isinstance(first_statement.value.value, str)
        ):
            return first_statement.end_lineno
        return None

    def add_fold(node, body):
        end_of_docstring = docstring_end(node)
        statements = body[1:] if end_of_docstring is not None else body
        if not statements:
            return

        first = statements[0].lineno
        last = node.end_lineno
        if first <= node.lineno or last <= first:
            return

        line = lines[first - 1]
        indentation = line[: len(line) - len(line.lstrip())]
        marker = f"{indentation}...  # lines {first}-{last} not shown\n"
        ranges.append((first, last, marker))

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name not in show:
                add_fold(node, node.body)
        elif isinstance(node, ast.ClassDef):
            method_definitions = [
                member
                for member in node.body
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            class_or_method_is_shown = node.name in show or any(
                f"{node.name}.{member.name}" in show
                for member in method_definitions
            )
            if not class_or_method_is_shown:
                add_fold(node, node.body)
            else:
                for member in method_definitions:
                    if f"{node.name}.{member.name}" not in show:
                        add_fold(member, member.body)

    for first, last, marker in sorted(ranges, reverse=True):
        lines[first - 1 : last] = [marker]

    return "".join(lines)


def scope_blocks(reply: str, source: str, show) -> str:
    """Return reply with repeated SEARCH blocks scoped to a shown source unit."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return reply

    source_lines = source.splitlines(keepends=True)
    units = []

    def unit_range(node):
        start = min(
            (decorator.lineno for decorator in node.decorator_list),
            default=node.lineno,
        )
        return start, node.end_lineno

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            start, end = unit_range(node)
            if node.name in show:
                units.append((node.name, start, end, None, "function"))
        elif isinstance(node, ast.ClassDef):
            start, end = unit_range(node)
            if node.name in show:
                units.append((node.name, start, end, None, "class"))
            for member in node.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    name = f"{node.name}.{member.name}"
                    start, end = unit_range(member)
                    if name in show:
                        units.append((name, start, end, node.name, "method"))

    reply_lines = reply.splitlines(keepends=True)
    insertions = {}
    for index, line in enumerate(reply_lines):
        if line.rstrip("\r\n") != "<<<<<<< SEARCH":
            continue
        separator = next(
            (
                position
                for position in range(index + 1, len(reply_lines))
                if reply_lines[position].rstrip("\r\n") == "======="
            ),
            None,
        )
        if separator is None:
            continue

        search_text = "".join(reply_lines[index + 1 : separator])
        if source.count(search_text) <= 1:
            continue
        if index and reply_lines[index - 1].rstrip("\r\n").startswith("###"):
            continue

        matching = [
            unit
            for unit in units
            if search_text in "".join(source_lines[unit[1] - 1 : unit[2]])
        ]
        matching_method_parents = {
            unit[3] for unit in matching if unit[4] == "method"
        }
        eligible_units = [
            unit
            for unit in matching
            if unit[4] != "class" or unit[0] not in matching_method_parents
        ]
        if len(eligible_units) == 1:
            insertions[index] = f"### IN: {eligible_units[0][0]}\n"

    result = []
    for index, line in enumerate(reply_lines):
        if index in insertions:
            result.append(insertions[index])
        result.append(line)
    return "".join(result)
