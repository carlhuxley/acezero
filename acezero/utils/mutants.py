# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Mutants of the lines a cycle changed, for the mutation advice gate.

Spec: features/mutation_advice.feature (part 1). Pure and stdlib only; the
sandbox runs and the gate are glue outside it.
"""

import ast
import difflib


def line_mutants(source: str, lines, *, limit: int = 10) -> list[dict]:
    """Return source mutants for supported AST nodes on the selected lines."""
    if limit < 1:
        raise ValueError("limit must be at least 1")
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return []
    selected_lines = set(lines)
    source_lines = source.splitlines(keepends=True)
    line_offsets = [0]
    for text in source_lines:
        line_offsets.append(line_offsets[-1] + len(text))

    def ast_offset(line, byte_column):
        text = source_lines[line - 1] if line <= len(source_lines) else ""
        column = len(
            text.encode("utf-8")[:byte_column].decode("utf-8", errors="ignore")
        )
        return line_offsets[line - 1] + column

    def token_offset(position):
        line, column = position
        return line_offsets[line - 1] + column

    def matching_token(start, end, spelling):
        parts = spelling.split()
        for candidate in range(start, end):
            cursor = candidate
            for index, part in enumerate(parts):
                if index:
                    while cursor < end and source[cursor].isspace():
                        cursor += 1
                if not source.startswith(part, cursor, end):
                    break
                if part.isidentifier():
                    if cursor > start and (
                        source[cursor - 1].isalnum() or source[cursor - 1] == "_"
                    ):
                        break
                    after = cursor + len(part)
                    if after < end and (
                        source[after].isalnum() or source[after] == "_"
                    ):
                        break
                cursor += len(part)
            else:
                return candidate, cursor
        return None

    comparison_swaps = {
        "==": "!=",
        "!=": "==",
        "<": ">=",
        ">=": "<",
        ">": "<=",
        "<=": ">",
        "in": "not in",
        "not in": "in",
        "is": "is not",
        "is not": "is",
    }
    operator_names = {
        ast.Eq: "==",
        ast.NotEq: "!=",
        ast.Lt: "<",
        ast.GtE: ">=",
        ast.Gt: ">",
        ast.LtE: "<=",
        ast.In: "in",
        ast.NotIn: "not in",
        ast.Is: "is",
        ast.IsNot: "is not",
    }
    candidates = []

    def add(node, priority, sequence, description, start, end, replacement):
        candidates.append(
            (
                node.lineno,
                node.col_offset,
                priority,
                sequence,
                description,
                start,
                end,
                replacement,
            )
        )

    for node in ast.walk(tree):
        if not hasattr(node, "lineno") or node.lineno not in selected_lines:
            continue

        if isinstance(node, ast.Compare):
            operands = [node.left, *node.comparators]

            for index, operator in enumerate(node.ops):
                old = operator_names.get(type(operator))
                if old is None:
                    continue
                start = ast_offset(
                    operands[index].end_lineno, operands[index].end_col_offset
                )
                end = ast_offset(
                    node.comparators[index].lineno,
                    node.comparators[index].col_offset,
                )
                span = matching_token(start, end, old)
                if span is not None:
                    add(
                        node,
                        0,
                        index,
                        f"`{old}` -> `{comparison_swaps[old]}`",
                        *span,
                        comparison_swaps[old],
                    )

        elif isinstance(node, ast.BoolOp):
            old, replacement = (
                ("and", "or") if isinstance(node.op, ast.And) else ("or", "and")
            )
            for index, (left, right) in enumerate(
                zip(node.values, node.values[1:], strict=False)
            ):
                start = ast_offset(left.end_lineno, left.end_col_offset)
                end = ast_offset(right.lineno, right.col_offset)
                span = matching_token(start, end, old)
                if span is not None:
                    add(
                        node,
                        1,
                        index,
                        f"`{old}` -> `{replacement}`",
                        *span,
                        replacement,
                    )

        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            start = ast_offset(node.lineno, node.col_offset)
            end = ast_offset(node.operand.lineno, node.operand.col_offset)
            span = matching_token(start, end, "not")
            if span is not None:
                add(node, 2, 0, "`not` removed", *span, "")

        elif isinstance(node, ast.Constant) and type(node.value) is bool:
            replacement = "False" if node.value else "True"
            start = ast_offset(node.lineno, node.col_offset)
            end = ast_offset(node.end_lineno, node.end_col_offset)
            add(
                node,
                3,
                0,
                f"`{node.value}` -> `{replacement}`",
                start,
                end,
                replacement,
            )

        elif isinstance(node, ast.Constant) and type(node.value) is int:
            replacement = str(node.value + 1)
            start = ast_offset(node.lineno, node.col_offset)
            end = ast_offset(node.end_lineno, node.end_col_offset)
            add(
                node,
                4,
                0,
                f"`{node.value}` -> `{replacement}`",
                start,
                end,
                replacement,
            )

        elif isinstance(node, ast.Return) and node.value is not None:
            if not (
                isinstance(node.value, ast.Constant)
                and node.value.value is None
            ):
                start = ast_offset(node.value.lineno, node.value.col_offset)
                end = ast_offset(node.value.end_lineno, node.value.end_col_offset)
                add(
                    node,
                    5,
                    0,
                    "return value -> `None`",
                    start,
                    end,
                    "None",
                )

    candidates.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
    by_line = {}
    for candidate in candidates:
        by_line.setdefault(candidate[0], []).append(candidate)

    mutants = []

    ordered_lines = sorted(by_line)
    max_rounds = max((len(candidates) for candidates in by_line.values()), default=0)

    for round_index in range(max_rounds):
        for line in ordered_lines:
            if round_index >= len(by_line[line]):
                continue

            candidate = by_line[line][round_index]
            _, _, _, _, description, start, end, replacement = candidate
            mutants.append(
                {
                    "line": line,
                    "description": description,
                    "source": source[:start] + replacement + source[end:],
                }
            )
            if len(mutants) >= limit:
                return mutants

    return mutants


def mutation_report(path: str, survivors) -> str:
    """Return formatted lines for surviving mutations."""
    report_lines = [
        f"{path}:{survivor['line']}: {survivor['description']} survived"
        for survivor in survivors
    ]
    return "\n".join(report_lines)


def changed_lines(before: str, after: str) -> frozenset[int]:
    """Return 1-based after-text line numbers changed from before."""
    before_lines = before.splitlines()
    after_lines = after.splitlines()
    matcher = difflib.SequenceMatcher(
        None, before_lines, after_lines, autojunk=False
    )

    changed = set()
    for tag, _, _, after_start, after_end in matcher.get_opcodes():
        if tag in {"replace", "insert"}:
            changed.update(range(after_start + 1, after_end + 1))
    return frozenset(changed)


def recheck_plan(source: str, survivors) -> list[dict]:
    """Return mutation plans for surviving changes in the source."""
    source_lines = source.splitlines()
    plan = []
    used_mutants = set()

    def unmatched_plan(survivor):
        return {
            "line": None,
            "source": None,
            "description": survivor["description"],
            "text": survivor["text"],
        }

    for survivor in survivors:
        text = survivor["text"]
        previous_line = survivor["line"]
        matching_lines = [
            line_number
            for line_number, source_line in enumerate(source_lines, start=1)
            if source_line.strip() == text.strip()
        ]
        if not matching_lines:
            plan.append(unmatched_plan(survivor))
            continue
        # On equal distance, prefer the earlier matching line.
        matched_line = min(
            matching_lines,
            key=lambda line_number: (abs(line_number - previous_line), line_number),
        )
        matching_mutants = [
            mutant
            for mutant in line_mutants(
                source, [matched_line], limit=1000
            )
            if mutant["description"] == survivor["description"]
        ]
        matching_mutant = None
        for mutant in matching_mutants:
            mutant_key = (matched_line, mutant["source"])
            if mutant_key not in used_mutants:
                matching_mutant = mutant
                break
        if matching_mutant is None:
            plan.append(unmatched_plan(survivor))
            continue
        used_mutants.add((matched_line, matching_mutant["source"]))
        plan.append(
            {
                "line": matched_line,
                "source": matching_mutant["source"],
                "description": survivor["description"],
                "text": text,
            }
        )
    return plan
