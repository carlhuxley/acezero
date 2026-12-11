# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Signature-only summaries of project modules, for the build's prompts.

RED has no tools to look a collaborator up, so the CLI
(acezero/cli/factory.py) shows it the public classes, functions and
fields of the modules a build touches, with bodies elided as `...` and
required dataclass and pydantic fields marked, so the fixtures it writes
construct them with the real signatures.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator

_INDENT = "    "
_PLACEHOLDER = "..."
_REQUIRED_MARKER = "  # required"
# Dataclass fields keep their verbatim source line; the required note is a
# comment line placed directly above it so whole-line matches still succeed.
_REQUIRED_COMMENT = "# required: "
_PYDANTIC_BASE = "BaseModel"
_PYDANTIC_FIELD = "Field"
_DATACLASS_DECORATOR = "dataclass"
_INIT_NAME = "__init__"
_NO_INIT_NOTE = "# no custom __init__"
_DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
_FIELDS = (ast.AnnAssign, ast.Assign)
_PROJECT_PREFIX = "src."


def _parse(source: str) -> ast.Module | None:
    try:
        return ast.parse(source)
    except SyntaxError:
        return None


def _body_start(node: ast.AST) -> int:
    first = node.body[0]
    decorator_linenos = [dec.lineno for dec in getattr(first, "decorator_list", [])]
    return min([first.lineno, *decorator_linenos])


def _base_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _is_pydantic_model(node: ast.ClassDef) -> bool:
    return any(_base_name(base) == _PYDANTIC_BASE for base in node.bases)


def _is_true(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and node.value is True


def _is_dataclass(node: ast.ClassDef) -> bool:
    """A class decorated with ``@dataclass`` in bare, called, or dotted form."""
    for dec in node.decorator_list:
        target = dec.func if isinstance(dec, ast.Call) else dec
        if _base_name(target) == _DATACLASS_DECORATOR:
            return True
    return False


def _is_frozen_dataclass(node: ast.ClassDef) -> bool:
    """A class decorated with ``@dataclass(frozen=True)`` (or dotted equivalent)."""
    return any(
        isinstance(dec, ast.Call)
        and _base_name(dec.func) == _DATACLASS_DECORATOR
        and any(kw.arg == "frozen" and _is_true(kw.value) for kw in dec.keywords)
        for dec in node.decorator_list
    )


def _defines_init(node: ast.ClassDef) -> bool:
    return any(
        isinstance(child, ast.FunctionDef) and child.name == _INIT_NAME
        for child in node.body
    )


def _is_public_definition(node: ast.AST) -> bool:
    """Class/function definitions whose names are public or dunder."""
    if not isinstance(node, _DEFINITIONS):
        return False
    name = node.name
    return not name.startswith("_") or (name.startswith("__") and name.endswith("__"))


def _is_ellipsis(node: ast.AST | None) -> bool:
    return isinstance(node, ast.Constant) and node.value is Ellipsis


def _is_field_call(node: ast.AST | None) -> bool:
    return isinstance(node, ast.Call) and _base_name(node.func) == _PYDANTIC_FIELD


def _field_call_is_required(call: ast.Call) -> bool:
    """A ``Field(...)`` call is required when its default is ``...`` or absent."""
    kwargs = {kw.arg: kw.value for kw in call.keywords}
    default = call.args[0] if call.args else kwargs.get("default")
    if default is None:
        return "default_factory" not in kwargs
    return _is_ellipsis(default)


def _is_required_field(child: ast.AST, is_model: bool, is_dataclass: bool) -> bool:
    """Whether an annotated class-body line is a required field.

    Pydantic models: a bare annotation, ``= Field(...)``, ``= Field(default=...)``,
    and ``= Field(...)`` calls that supply no default and no default_factory.

    Dataclasses (frozen or not, bare or module-qualified): a bare annotation
    with no default value.

    All other classes have no required fields.
    """
    if not isinstance(child, ast.AnnAssign):
        return False
    value = child.value
    if is_model:
        return value is None or (_is_field_call(value) and _field_call_is_required(value))
    return is_dataclass and value is None


class _Renderer:
    def __init__(self, source: str) -> None:
        self._source = source
        self._lines = source.splitlines()

    def module(self, tree: ast.Module) -> str:
        blocks = [
            "\n".join(self.definition(node, ""))
            for node in tree.body
            if _is_public_definition(node)
        ]
        return "\n\n".join(blocks) + "\n"

    def definition(self, node: ast.AST, indent: str) -> list[str]:
        out = self._decorators(node, indent) + self._header(node, indent)
        if isinstance(node, ast.ClassDef):
            out.extend(self._class_members(node, indent + _INDENT))
        else:
            out.append(indent + _INDENT + _PLACEHOLDER)
        return out

    def _lines_at(self, start: int, end: int, indent: str) -> list[str]:
        """Right-stripped source lines ``[start, end)`` with the first re-indented."""
        lines = [line.rstrip() for line in self._lines[start:end]]
        return [indent + lines[0].strip(), *lines[1:]]

    def _decorators(self, node: ast.AST, indent: str) -> list[str]:
        return [
            f"{indent}@{ast.get_source_segment(self._source, dec)}"
            for dec in node.decorator_list
        ]

    def _header(self, node: ast.AST, indent: str) -> list[str]:
        start = node.lineno - 1
        end = max(_body_start(node) - 1, start + 1)
        return self._lines_at(start, end, indent)

    def _field(self, node: ast.AST, indent: str, required: bool, is_model: bool) -> list[str]:
        lines = self._lines_at(node.lineno - 1, node.end_lineno, indent)
        if not required:
            return lines
        if is_model:
            lines[-1] += _REQUIRED_MARKER
            return lines
        return [f"{indent}{_REQUIRED_COMMENT}{lines[0].strip()}", *lines]

    def _class_members(self, node: ast.ClassDef, indent: str) -> list[str]:
        is_model = _is_pydantic_model(node)
        is_dataclass = _is_dataclass(node)
        members = [] if _defines_init(node) else [indent + _NO_INIT_NOTE]

        for child in node.body:
            if _is_public_definition(child):
                members.extend(self.definition(child, indent))
            elif isinstance(child, _FIELDS):
                required = _is_required_field(child, is_model, is_dataclass)
                members.extend(self._field(child, indent, required, is_model))

        return members or [indent + _PLACEHOLDER]


def summarize_module(source: str) -> str:
    """The public outline of one module's source; "" when it doesn't parse."""
    tree = _parse(source)
    if tree is None:
        return ""
    return _Renderer(source).module(tree)


def summarize_collaborators(sources: dict[str, str]) -> str:
    """Each module's summary under a `# from <module> import ...` header,
    in the dict's order, separated by blank lines. A module with an empty
    summary is left out; "" when every one is."""
    blocks = [
        f"# from {module_name} import ...\n{summary}"
        for module_name, source in sources.items()
        if (summary := summarize_module(source).rstrip())
    ]
    return "\n\n".join(blocks) + "\n" if blocks else ""


def _imported_names(tree: ast.AST) -> Iterator[str]:
    """Absolute module names imported anywhere in a parsed tree."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module


def _modules_in(snippet: str, prefix: str) -> set[str]:
    """Absolute module names in ``snippet`` starting with ``prefix``.

    Unparseable snippets yield nothing. Relative imports are always excluded.
    """
    tree = _parse(snippet)
    if tree is None:
        return set()
    return {name for name in _imported_names(tree) if name.startswith(prefix)}


def _python_snippets(sources: list[str], feature_text: str) -> Iterator[str]:
    """Source strings, followed by Python text written inside ``#`` feature comments."""
    yield from sources
    for line in feature_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            yield stripped.lstrip("#").strip()


def collaborator_modules(
    sources: list[str], feature_text: str, prefix: str = _PROJECT_PREFIX
) -> list[str]:
    """Sorted, de-duplicated modules imported by the given sources.

    Only imports whose module name starts with ``prefix`` are kept. The default
    prefix is the project package prefix, so third-party and stdlib imports are
    excluded; an empty prefix keeps all absolute imports. Relative imports are
    always excluded. Imports written as Python statements inside ``#`` comment
    lines of ``feature_text`` are included alongside the source imports.
    """
    found = {
        name
        for snippet in _python_snippets(sources, feature_text)
        for name in _modules_in(snippet, prefix)
    }
    return sorted(found)
