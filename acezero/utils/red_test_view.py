# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""RED's view of the test file: all but the last few test bodies folded
by focused_view. Spec: features/red_test_view.feature."""

import ast

from acezero.utils.focused_view import focused_view


def red_test_view(source: str, examples: int = 2) -> str:
    """Return a focused view with all but the final tests folded."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return source

    shown = set()
    tests = []

    def collect(node, scope=()):
        for item in node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = ".".join((*scope, item.name))
                if item.name.startswith("test") and (
                    not scope
                    or (
                        len(scope) == 1
                        and scope[0].startswith("Test")
                    )
                ):
                    tests.append((item.lineno, name))
                else:
                    shown.add(name)
            elif isinstance(item, ast.ClassDef):
                shown.add(".".join((*scope, item.name)))
            else:
                continue
            collect(item, (*scope, item.name))

    collect(tree)
    tests.sort()
    if len(tests) <= examples:
        return source

    if examples > 0:
        shown.update(name for _, name in tests[-examples:])

    return focused_view(source, shown)
