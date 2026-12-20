# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""features/refactor_size.feature: code size in AST nodes, and whether a
refactor grew it."""

import ast


def _is_docstring_statement(node: ast.stmt) -> bool:
    """Return whether a statement is a string-literal expression."""
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def code_size(source: str) -> int:
    """Return the AST node count excluding docstrings and their descendants."""
    tree = ast.parse(source)
    nodes = list(ast.walk(tree))
    excluded = set()
    docstring_containers = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)

    for node in nodes:
        if isinstance(node, docstring_containers) and node.body:
            first_statement = node.body[0]
            if _is_docstring_statement(first_statement):
                excluded.update(ast.walk(first_statement))

    return sum(node not in excluded for node in nodes)


def refactor_growth(green: str, refactored: str) -> tuple[int, int] | None:
    """Return code sizes when refactoring grows the code, else None."""
    try:
        original_size = code_size(green)
        refactored_size = code_size(refactored)
    except SyntaxError:
        return None
    if refactored_size <= original_size:
        return None
    return original_size, refactored_size
