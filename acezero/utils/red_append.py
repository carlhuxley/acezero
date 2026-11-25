# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""RED replies with only what it adds; merge_red_reply appends that to the
test file on disk, so existing tests are never retyped.

Spec: features/red_append.feature. Pure and stdlib only; PythonLanguagePod's
run_red applies it before red_guard's check_red.
"""

import ast

from acezero.utils.red_guard import test_functions


def _plain_append(text, body):
    body = body.strip("\n")
    if not body:
        return text.rstrip("\n") + "\n"
    return text.rstrip("\n") + "\n\n\n" + body + "\n"


def _dump(node):
    return ast.dump(node, include_attributes=False)


def _is_import(node):
    return isinstance(node, (ast.Import, ast.ImportFrom))


def _header_end(tree):
    """Line the header ends on: the module docstring, if any, and the
    imports directly after it. 0 when there is no header."""
    nodes = list(tree.body)
    end = 0
    if (
        nodes
        and isinstance(nodes[0], ast.Expr)
        and isinstance(nodes[0].value, ast.Constant)
        and isinstance(nodes[0].value.value, str)
    ):
        end = nodes.pop(0).end_lineno
    for node in nodes:
        if not _is_import(node):
            break
        end = node.end_lineno
    return end


def merge_red_reply(existing, reply):
    """The test file to check and pulse: reply appended to existing, with
    reply's new imports moved into existing's header. The first rule that
    applies wins:

    1. existing is "" -> reply;
    2. either does not parse -> plain append, left to the pulse;
    3. reply holds every test existing has -> reply (the whole file);
    4. otherwise reply is an addition, appended.
    """
    if existing == "":
        return reply
    try:
        existing_tree = ast.parse(existing)
        reply_tree = ast.parse(reply)
    except SyntaxError:
        return _plain_append(existing, reply)

    existing_tests = test_functions(existing)
    reply_tests = set(test_functions(reply))
    if existing_tests and all(name in reply_tests for name in existing_tests):
        return reply

    present = {_dump(node) for node in existing_tree.body}
    reply_lines = reply.splitlines(keepends=True)
    import_lines = set()
    new_imports = []
    for node in reply_tree.body:
        if not _is_import(node):
            continue
        import_lines.update(range(node.lineno - 1, node.end_lineno))
        if _dump(node) not in present:
            source = "".join(reply_lines[node.lineno - 1 : node.end_lineno])
            new_imports.append(source.rstrip("\n") + "\n")
    body = "".join(line for i, line in enumerate(reply_lines) if i not in import_lines)

    existing_lines = existing.splitlines(keepends=True)
    end = _header_end(existing_tree)
    # A header that ends the file may lack its final newline.
    if new_imports and end and not existing_lines[end - 1].endswith("\n"):
        existing_lines[end - 1] += "\n"
    text = "".join(existing_lines[:end]) + "".join(new_imports) + "".join(existing_lines[end:])
    return _plain_append(text, body)
