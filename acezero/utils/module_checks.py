# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Static checks a batch-built module must pass (issue #115).

Spec: features/module_checks.feature. Caller: _run_integration_tests in
acezero/contracts/module_tdd_builder.py. Pure: parses the source, runs nothing.
"""

import ast
import builtins

# PEP 695 type parameters (def f[T], class C[T]); Python 3.12+.
_TYPE_PARAMS = tuple(
    getattr(ast, name) for name in ("TypeVar", "ParamSpec", "TypeVarTuple") if hasattr(ast, name)
)


def _is_main_guard(node: ast.stmt) -> bool:
    """Return whether a top-level if tests __name__ against "__main__"."""
    if not isinstance(node, ast.If) or not isinstance(node.test, ast.Compare):
        return False

    test = node.test
    if (
        len(test.ops) != 1
        or not isinstance(test.ops[0], ast.Eq)
        or len(test.comparators) != 1
    ):
        return False

    left, right = test.left, test.comparators[0]
    return (
        isinstance(left, ast.Name)
        and left.id == "__name__"
        and isinstance(right, ast.Constant)
        and right.value == "__main__"
    ) or (
        isinstance(left, ast.Constant)
        and left.value == "__main__"
        and isinstance(right, ast.Name)
        and right.id == "__name__"
    )


def module_check_failures(source: str, *, entry: bool = False) -> list[str]:
    """Return one message per finding: names read but never bound, and, for an
    entry module, a missing top-level main block. [] for a clean module."""
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [f"syntax error at line {exc.lineno}: {exc.msg}"]
    has_main_guard = any(_is_main_guard(node) for node in tree.body)
    bound_names = set()
    read_nodes = []
    star_import = False

    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            if isinstance(node.ctx, (ast.Store, ast.Del)):
                bound_names.add(node.id)
            elif isinstance(node.ctx, ast.Load):
                read_nodes.append(node)
            continue

        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound_names.add(node.name)
        elif isinstance(node, ast.arg):
            bound_names.add(node.arg)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                if alias.name == "*":
                    star_import = True
                else:
                    bound_names.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(node, ast.ExceptHandler) and node.name:
            bound_names.add(node.name)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            bound_names.update(node.names)
        elif isinstance(node, ast.MatchAs) and node.name:
            bound_names.add(node.name)
        elif isinstance(node, ast.MatchStar) and node.name:
            bound_names.add(node.name)
        elif isinstance(node, ast.MatchMapping) and node.rest:
            bound_names.add(node.rest)
        elif isinstance(node, _TYPE_PARAMS):
            bound_names.add(node.name)

    first_undefined_reads = {}
    if not star_import:
        known_names = bound_names | set(dir(builtins)) | {
            "__file__",
            "__name__",
            "__doc__",
            "__builtins__",
            "__annotations__",
            "__path__",
            "__cached__",
        }
        for node in sorted(read_nodes, key=lambda item: (item.lineno, item.col_offset)):
            if node.id not in known_names:
                first_undefined_reads.setdefault(node.id, node.lineno)

    failures = [
        f"undefined name '{name}' at line {line}: import it or define it"
        for name, line in sorted(
            first_undefined_reads.items(), key=lambda item: (item[1], item[0])
        )
    ]
    if entry and not has_main_guard:
        failures.append(
            'no if __name__ == "__main__": block: running this module as a script must call main and exit with its status'
        )
    return failures
