# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Extract failed test IDs from pytest output.

Spec: failed_test_ids in call_trace.py.
Caller: consumers importing acezero.utils.call_trace.
"""


def failed_test_ids(output: str) -> list[str]:
    """Return distinct failed test IDs in output order."""
    failed_ids = []
    seen_ids = set()

    for line in output.splitlines():
        if line.startswith("FAILED "):
            test_id = line[len("FAILED "):].split(" - ", 1)[0].strip()
            if test_id not in seen_ids:
                seen_ids.add(test_id)
                failed_ids.append(test_id)

    return failed_ids


def functions_run(
    trace_output: str, workspace: str = "/workspace"
) -> dict[str, set[str]]:
    """Return workspace-relative files and function names from ACE-RAN records."""
    functions = {}
    workspace_prefix = workspace + "/"

    for line in trace_output.splitlines():
        if not line.startswith("ACE-RAN "):
            continue

        record_parts = line[len("ACE-RAN "):].rsplit(" ", 1)
        if len(record_parts) != 2:
            continue
        path, qualified_name = record_parts
        if not path or not qualified_name or not path.startswith(workspace_prefix):
            continue

        function_name = qualified_name.replace(".<locals>", "")
        leaf_name = function_name.rsplit(".", 1)[-1]
        if leaf_name.startswith("<"):
            continue

        relative_path = path[len(workspace_prefix):]
        functions.setdefault(relative_path, set()).add(function_name)

    return functions


def mark_ran(outline: str, ran: set[str]) -> str:
    """Return the outline with reached definitions and enclosing classes marked."""
    lines = outline.splitlines(keepends=True)
    stack = []
    marked = set()

    for line_index, line in enumerate(lines):
        body = line.rstrip("\r\n")
        indent = len(body) - len(body.lstrip(" "))
        content = body[indent:]
        kind = next(
            (
                candidate
                for candidate in ("async def", "class", "def")
                if content.startswith(candidate + " ")
            ),
            None,
        )
        if kind is None:
            continue

        delimiter = "  (lines "
        name_end = content.find(delimiter, len(kind) + 1)
        if name_end == -1:
            continue
        name = content[len(kind) + 1:name_end]

        while stack and stack[-1]["indent"] >= indent:
            stack.pop()
        parent = stack[-1] if stack else None
        qualified_name = (
            f"{parent['qualified_name']}.{name}" if parent else name
        )
        entry = {
            "indent": indent,
            "kind": kind,
            "qualified_name": qualified_name,
            "parent": parent,
            "line_index": line_index,
        }
        stack.append(entry)

        if kind != "class" and qualified_name in ran:
            marked.add(line_index)
            ancestor = parent
            while ancestor is not None:
                if ancestor["kind"] == "class":
                    marked.add(ancestor["line_index"])
                ancestor = ancestor["parent"]

    result = []
    for line_index, line in enumerate(lines):
        if line_index not in marked:
            result.append(line)
            continue
        body = line.rstrip("\r\n")
        result.append(body + "  [ran by the failing test]" + line[len(body):])

    return "".join(result)
