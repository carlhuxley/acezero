# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Limit REFACTOR to the code this cycle's GREEN changed.

REFACTOR is shown the whole module, and without a limit it tidies code the
feature never touched (seen in three builds in a row, each reverted by
hand). A module is split into units -- functions, methods, the rest of each
class, imports, other module statements -- and a refactor may only change
units GREEN changed, add new units, or change imports.
"""

import ast
from collections.abc import Iterable

_FUNCTION_NODES = (ast.FunctionDef, ast.AsyncFunctionDef)
_IMPORT_NODES = (ast.Import, ast.ImportFrom)


def _segment(source_lines: list[str], node: ast.stmt) -> str:
    """Source text of `node`, decorators included."""
    start = min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))])
    return "\n".join(source_lines[start - 1:node.end_lineno])


def _units(source: str) -> dict[str, str]:
    """Unit name -> its source text, parts joined in source order."""
    tree = ast.parse(source)
    lines = source.splitlines()
    parts: dict[str, list[str]] = {}

    for node in tree.body:
        if isinstance(node, _FUNCTION_NODES):
            parts.setdefault(node.name, []).append(_segment(lines, node))
        elif isinstance(node, ast.ClassDef):
            # The class unit is its header line(s) plus every non-method member.
            header_start = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            class_parts = ["\n".join(lines[header_start - 1:node.body[0].lineno - 1])]
            for member in node.body:
                if isinstance(member, _FUNCTION_NODES):
                    parts.setdefault(f"{node.name}.{member.name}", []).append(_segment(lines, member))
                else:
                    class_parts.append(_segment(lines, member))
            parts.setdefault(node.name, []).extend(class_parts)
        elif isinstance(node, _IMPORT_NODES):
            parts.setdefault("<imports>", []).append(_segment(lines, node))
        else:
            parts.setdefault("<module>", []).append(_segment(lines, node))

    return {name: "\n".join(texts) for name, texts in parts.items()}


def changed_units(before: str, after: str) -> set[str]:
    """Names of units whose text differs, or that exist in only one source.
    Raises SyntaxError if either source does not parse."""
    old, new = _units(before), _units(after)
    return {name for name in old.keys() | new.keys() if old.get(name) != new.get(name)}


def out_of_scope_changes(cycle_start: str, green: str, refactored: str) -> list[str]:
    """Units REFACTOR changed that GREEN did not, excluding units REFACTOR
    added (an extracted helper) and imports. Empty means in scope."""
    scope = changed_units(cycle_start, green)
    touched = changed_units(green, refactored)
    added = _units(refactored).keys() - _units(green).keys()
    return sorted(touched - scope - added - {"<imports>"})


def scope_note(scope: Iterable[str]) -> str:
    """Return the note describing which units may be refactored."""
    scope = set(scope)
    names = sorted(scope - {"<module>", "<imports>"})
    has_module = "<module>" in scope

    if not names and not has_module:
        return (
            "Scope: this cycle changed no existing def, class or module-level statement. "
            "Leave all existing code exactly as it is: you may only add new functions "
            "or classes, or change imports."
        )

    labels = [f"`{name}`" for name in names]
    if has_module:
        labels.append("module-level statements")
    note = f"Scope: this cycle changed only {', '.join(labels)}."
    note += (
        "\nLeave every other def, method, class and module-level statement exactly as "
        "it is, even where it repeats the code in scope. You may add new functions or "
        "classes (such as a helper extracted from the code in scope) and change imports, "
        "but don't call a new helper from code outside the scope."
    )
    if not has_module:
        note += (
            "\nDon't add, change or remove module-level statements (constants or other "
            "code outside any def or class): they are outside the scope."
        )
    return note
