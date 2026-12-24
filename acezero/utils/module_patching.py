# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""features/module_patching.feature: the attributes a source sets or deletes
on names it imported, which change another module when it runs."""

import ast
from collections.abc import Iterator

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)


def _scope(body: list[ast.AST], skip: tuple = _FUNCTIONS) -> Iterator[ast.AST]:
    """The nodes of body, without looking inside any of the skip types."""
    pending = list(body)
    while pending:
        node = pending.pop()
        yield node
        if not isinstance(node, skip):
            pending.extend(ast.iter_child_nodes(node))


def _imported_names(body: list[ast.AST]) -> set[str]:
    """The names body's own imports bind, and "a.b.c" for "import a.b.c"."""
    names = set()
    for node in _scope(body):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                names |= {alias.asname} if alias.asname else {alias.name, alias.name.split(".")[0]}
    return names


def _own_names(function: ast.AST, body: list[ast.AST]) -> set[str]:
    """The names function takes as parameters or binds in its own body."""
    names = {node.arg for node in ast.walk(function.args) if isinstance(node, ast.arg)}
    return names | {
        node.id for node in _scope(body, (*_FUNCTIONS, ast.ClassDef))
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)
    }


def _patched_attribute(node: ast.AST, imported: set[str]) -> str | None:
    """The dotted attribute node sets or deletes on an imported name, if any."""
    if isinstance(node, ast.Attribute) and isinstance(node.ctx, (ast.Store, ast.Del)):
        owner, attribute = node.value, node.attr
    elif (
        isinstance(node, ast.Call) and len(node.args) > 1
        and isinstance(node.func, ast.Name) and node.func.id in ("setattr", "delattr")
    ):
        owner, name = node.args[:2]
        attribute = name.value if isinstance(name, ast.Constant) and isinstance(name.value, str) else "*"
    else:
        return None
    dotted = ast.unparse(owner)
    return f"{dotted}.{attribute}" if dotted in imported else None


def module_patches(source: str) -> list[str]:
    """The attributes source sets or deletes directly on something it
    imported, as dotted text, each once, in line order."""
    found = []

    def visit(node: ast.AST, imported: set[str]) -> None:
        patched = _patched_attribute(node, imported)
        if patched:
            found.append((node.lineno, patched))
        inside, body = imported, []
        if isinstance(node, _FUNCTIONS):
            body = node.body if isinstance(node.body, list) else [node.body]
            own = _own_names(node, body)
            inside = {name for name in imported if name.split(".")[0] not in own} | _imported_names(body)
        for child in ast.iter_child_nodes(node):
            visit(child, inside if child in body else imported)

    tree = ast.parse(source)
    visit(tree, _imported_names(tree.body))
    return list(dict.fromkeys(name for _, name in sorted(found, key=lambda item: item[0])))


def new_module_patches(baseline: str, source: str) -> list[str]:
    """The module_patches of source that baseline does not already have."""
    try:
        patches = module_patches(source)
    except (SyntaxError, ValueError):  # the sandbox run reports the real error
        return []
    try:
        existing = module_patches(baseline)
    except (SyntaxError, ValueError):
        existing = []
    return [name for name in patches if name not in existing]
