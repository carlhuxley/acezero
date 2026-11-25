# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Build setup context from existing tests for test_setup_context.py callers."""

import ast
import re
from typing import NamedTuple


class _Section(NamedTuple):
    module_scores: tuple
    file_name: str
    path: str
    source: str
    matching_modules: tuple
    cost: int


def test_setup_context(modules, test_files, feature_text, budget=16_000):
    """Return setup helpers and fixtures from tests importing touched modules."""
    touched = tuple(modules)
    feature_match = re.search(r"(?m)^[ \t]*Feature:", feature_text)
    feature_scope = (
        feature_text[feature_match.start() :] if feature_match else feature_text
    )
    sections = []

    def module_import_details(tree, module):
        """Return whether a module is imported and the names it introduces."""
        parent, _, last_part = module.rpartition(".")
        imported_names = set()
        matched = False

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == module or alias.name.startswith(module + "."):
                        matched = True
                        imported_names.add(last_part or module)
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                imported_from = node.module or ""
                if imported_from == module or imported_from.startswith(module + "."):
                    matched = True
                    imported_names.update(alias.name for alias in node.names)
                elif parent and imported_from == parent:
                    matching_names = {
                        alias.name for alias in node.names if alias.name == last_part
                    }
                    if matching_names:
                        matched = True
                        imported_names.update(matching_names)

        return matched, imported_names

    def imports_touched_module(tree):
        return any(module_import_details(tree, module)[0] for module in touched)

    for path, source in test_files.items():
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue

        if not imports_touched_module(tree):
            continue

        lines = source.splitlines()

        def source_lines(start, end, lines=lines):
            return "\n".join(lines[start - 1 : end])

        imports = [
            source_lines(node.lineno, node.end_lineno)
            for node in tree.body
            if isinstance(node, (ast.Import, ast.ImportFrom))
        ]
        def helper_source(node):
            """Return a helper function's source, including its decorators."""
            decorator_lines = (
                decorator.lineno for decorator in node.decorator_list
            )
            start_line = min(decorator_lines, default=node.lineno)
            return source_lines(start_line, node.end_lineno)

        helpers = [
            helper_source(node)
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and not node.name.startswith("test")
        ]

        if not helpers:
            continue

        section = "\n".join([f"# {path}", *imports]) + "\n"
        section += "".join("\n" + helper + "\n" for helper in helpers)

        matching_modules = []
        module_scores = []
        for module in touched:
            _, imported_names = module_import_details(tree, module)
            if imported_names:
                matching_modules.append(module)
                module_scores.append(
                    (
                        module,
                        sum(
                            bool(
                                re.search(
                                    r"\b" + re.escape(name) + r"\b", feature_scope
                                )
                            )
                            for name in imported_names
                        ),
                    )
                )

        section_cost = len(section)
        sections.append(
            _Section(
                tuple(module_scores),
                path.rsplit("/", 1)[-1],
                path,
                section,
                tuple(matching_modules),
                section_cost,
            )
        )

    if not sections:
        return ""

    ranked_by_module = []
    for module in touched:
        ranked_by_module.append(
            sorted(
                (item for item in sections if module in item.matching_modules),
                key=lambda item: (
                    -dict(item.module_scores)[module],
                    item.file_name != f"test_{module.rpartition('.')[2]}.py",
                    item.path,
                ),
            )
        )

    selected = []
    selected_paths = set()
    total_cost = 0
    turn = 0
    while any(turn < len(items) for items in ranked_by_module):
        for items in ranked_by_module:
            if turn >= len(items):
                continue
            item = items[turn]
            if item.path in selected_paths:
                continue
            if total_cost + item.cost > budget:
                continue
            selected.append(item.source)
            selected_paths.add(item.path)
            total_cost += item.cost
        turn += 1

    if not selected:
        return ""

    return (
        "Setup code from existing tests of the modules this build "
        "touches. Build objects and test doubles the way these helpers "
        "and fixtures do; don't invent other shapes for them:\n"
        "```python\n"
        + "\n".join(selected)
        + "```"
    )


test_setup_context.__test__ = False
