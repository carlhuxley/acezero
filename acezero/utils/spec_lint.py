# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Detect stale pinned test strings; spec: spec_lint.py; caller: the spec lint pipeline."""

import ast


def _step_strings(feature_text):
    """Return decoded quoted strings from feature step lines."""
    lines = feature_text.splitlines()
    feature_index = next(
        (index for index, line in enumerate(lines) if line.strip().startswith("Feature:")),
        None,
    )
    if feature_index is None:
        return []

    strings = []
    keywords = ("Given", "When", "Then", "And", "But", "*")
    escapes = {
        "n": "\n",
        "t": "\t",
        '"': '"',
        "\\": "\\",
    }
    for line in lines[feature_index + 1 :]:
        stripped = line.lstrip()
        if not any(
            stripped.startswith(keyword)
            and (
                keyword == "*"
                or len(stripped) == len(keyword)
                or stripped[len(keyword)].isspace()
            )
            for keyword in keywords
        ):
            continue

        index = 0
        while index < len(line):
            if line[index] != '"':
                index += 1
                continue

            index += 1
            value = []
            closed = False
            while index < len(line):
                char = line[index]
                if char == '"':
                    closed = True
                    index += 1
                    break
                if char == "\\" and index + 1 < len(line):
                    next_char = line[index + 1]
                    if next_char in escapes:
                        value.append(escapes[next_char])
                    else:
                        value.extend(("\\", next_char))
                    index += 2
                    continue
                value.append(char)
                index += 1
            if closed:
                strings.append("".join(value))
    return strings


def _definitions(tree):
    """Every def and async def in the tree, nested ones included; a
    comparison belongs to its nearest enclosing def (_function_comparisons
    skips nested defs), and findings are deduplicated by name."""
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]


def _function_comparisons(function):
    """Yield comparisons in a function without entering nested functions."""
    def visit(node):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if isinstance(child, ast.Compare):
                yield child
            yield from visit(child)

    for statement in function.body:
        yield from visit(statement)


def _pinned_strings(function):
    """Return string literals used in exact equality comparisons."""
    pinned_strings = []
    for comparison in _function_comparisons(function):
        if (
            len(comparison.ops) != 1
            or not isinstance(comparison.ops[0], ast.Eq)
            or len(comparison.comparators) != 1
        ):
            continue
        for operand in (comparison.left, comparison.comparators[0]):
            if isinstance(operand, ast.Constant) and isinstance(operand.value, str):
                pinned_strings.append(operand.value)
    return pinned_strings


def _shared_line(pinned, spec_strings):
    """Return the first qualifying shared line, if one exists."""
    pinned_lines = [line.strip() for line in pinned.splitlines()]
    for line in pinned_lines:
        if len(line) < 30:
            continue
        for spec_string in spec_strings:
            if pinned == spec_string or pinned in spec_string or spec_string in pinned:
                continue
            if line in (part.strip() for part in spec_string.splitlines()):
                return line
    return None


def _imports_impl_module(tree, impl_module):
    """Return whether the tree imports the implementation module."""
    parent_module, _, module_leaf = impl_module.rpartition(".")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(
                alias.name == impl_module
                or alias.name.startswith(impl_module + ".")
                for alias in node.names
            ):
                return True
        elif isinstance(node, ast.ImportFrom):
            imported_module = node.module or ""
            if (
                imported_module == impl_module
                or imported_module.startswith(impl_module + ".")
                or (
                    imported_module == parent_module
                    and any(alias.name == module_leaf for alias in node.names)
                )
            ):
                return True
    return False


def pinned_text_findings(feature_text, test_files, impl_module):
    """Return sorted findings for test strings pinned against changed spec text."""
    spec_strings = _step_strings(feature_text)
    findings = []

    for path in sorted(test_files, key=str):
        source = test_files[path]
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue

        if not _imports_impl_module(tree, impl_module):
            continue

        reported_names = set()
        for function in _definitions(tree):
            if function.name in feature_text:
                continue

            for pinned in _pinned_strings(function):
                line = _shared_line(pinned, spec_strings)
                if line is not None:
                    if function.name not in reported_names:
                        findings.append(
                            (
                                str(path),
                                function.name,
                                f"{path}::{function.name} asserts an exact string that "
                                f"shares the line {line!r} with the spec but differs from it; "
                                f"update that test if this build changes the text, and name "
                                f"{function.name} in the spec",
                            )
                        )
                        reported_names.add(function.name)
                    break

    findings.sort(key=lambda finding: (finding[0], finding[1]))
    return [finding[2] for finding in findings]


def module_for_path(path: str) -> str | None:
    """Return the dotted module name for a project-relative Python path."""
    if not path.endswith(".py") or path.startswith("/"):
        return None

    module_parts = path[:-3].split("/")
    if any(not part.isidentifier() for part in module_parts):
        return None
    if module_parts[-1] == "__init__":
        module_parts.pop()
    if not module_parts:
        return None
    return ".".join(module_parts)


def pinned_text_refusal(findings: list[str], feature: str) -> str | None:
    """Return a refusal message when pinned-text findings exist."""
    if not findings:
        return None

    finding_lines = "\n".join(f"  {finding}" for finding in findings)
    return (
        f"{feature}: existing tests assert exact text this spec changes:\n"
        f"{finding_lines}\n"
        "Update them and name them in the spec, or build anyway with "
        "--allow-pinned-text."
    )
