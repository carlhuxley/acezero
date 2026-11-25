# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import ast

# Rejected unless the file's baseline already imports them. os is the
# exception: importing it is fine, and its uses are limited to SAFE_OS_ATTRS.
DEFAULT_BLOCKLIST = frozenset({
    "os", "subprocess", "socket", "sys", "shutil", "ctypes",
})

# Builtins that are dangerous as calls
DEFAULT_BLOCKED_BUILTINS = frozenset({"eval", "exec"})

# Attribute name that performs a dynamic import when called on the importlib
# module (importlib.import_module(...)).
_IMPORT_MODULE_ATTR = "import_module"

# What os offers beyond pathlib (already allowed) is mostly process control;
# these are the parts generated code legitimately needs.
SAFE_OS_ATTRS = frozenset(
    {"environ", "getenv", "path", "sep", "pathsep", "linesep", "fspath", "PathLike"}
)


def _module_root(name: str) -> str:
    """Return the top-level component of a dotted module name."""
    return name.split(".")[0]


def _call_name(func: ast.expr) -> str | None:
    """Return the name of a called function or attribute, if available."""
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _is_os_attribute(node: ast.AST, os_aliases: set[str]) -> bool:
    """Return whether a node accesses an attribute on an os-module alias."""
    return (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id in os_aliases
    )


def _collect_baseline_imports(baseline: str | None) -> set[str]:
    """Collect import targets already present in the baseline code."""
    imports = set()
    if baseline is None:
        return imports

    try:
        baseline_tree = ast.parse(baseline)
    except SyntaxError:
        return imports

    for node in ast.walk(baseline_tree):
        if isinstance(node, ast.Import):
            imports.update(_module_root(alias.name) for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(_module_root(node.module))
    return imports


class ForbiddenImportError(Exception):
    pass


class ImportFilter:
    def __init__(self, blocklist=None, blocked_builtins=None):
        self.blocklist = frozenset(blocklist) if blocklist is not None else DEFAULT_BLOCKLIST
        self.blocked_builtins = (
            frozenset(blocked_builtins) if blocked_builtins is not None else DEFAULT_BLOCKED_BUILTINS
        )

    def check(self, code: str, baseline: str | None = None) -> None:
        """Raise ForbiddenImportError if code contains forbidden imports or builtin calls.

        Raises SyntaxError (not ForbiddenImportError) when the code cannot be parsed,
        so callers can distinguish a policy violation from an LLM output failure.

        Static analysis only catches import targets passed as string literals — this
        is a best-effort advisory layer, not the security boundary. The container's
        network isolation and read-only workspace mount (see PodmanRunner) are what
        actually contain untrusted code; this filter narrows the blast radius before
        code even reaches the sandbox.
        """
        tree = ast.parse(code)  # propagates SyntaxError directly
        baseline_imports = _collect_baseline_imports(baseline)

        importlib_aliases, import_module_aliases = self._collect_dynamic_import_aliases(tree)
        module_aliases = self._collect_module_aliases(tree)
        restrict_os = "os" in self.blocklist and "os" not in baseline_imports

        if restrict_os:
            os_aliases = self._collect_os_aliases(tree)
            self._check_bare_os_references(tree, os_aliases)
            self._check_os_attributes(tree, os_aliases)

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if restrict_os and _module_root(alias.name) == "os":
                        continue  # its uses were checked above
                    self._check_import(
                        alias.name,
                        f"Forbidden import: {alias.name}",
                        baseline_imports,
                    )

            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    if restrict_os and node.module.split(".")[:2] == ["os", "path"]:
                        continue
                    if restrict_os and node.module == "os":
                        for alias in node.names:
                            if alias.name not in SAFE_OS_ATTRS:
                                raise ForbiddenImportError(
                                    f"Forbidden import: from os import {alias.name}"
                                )
                        continue
                    self._check_import(
                        node.module,
                        f"Forbidden import: from {node.module}",
                        baseline_imports,
                    )

            elif self._is_forbidden_module_access(node, baseline_imports, module_aliases):
                raise ForbiddenImportError(f"Forbidden module access: .{node.attr}")

            elif isinstance(node, ast.Call):
                name = _call_name(node.func)
                if name in self.blocked_builtins:
                    raise ForbiddenImportError(f"Forbidden builtin call: {name}()")

                self._check_dynamic_import_call(node, importlib_aliases, import_module_aliases)

    def _check_bare_os_references(self, tree: ast.AST, os_aliases: set[str]) -> None:
        """Reject os-module references unless they are attribute receivers."""
        parents = {
            child: parent
            for parent in ast.walk(tree)
            for child in ast.iter_child_nodes(parent)
        }
        for node in ast.walk(tree):
            if not isinstance(node, ast.Name) or node.id not in os_aliases:
                continue

            parent = parents.get(node)
            is_attribute_receiver = (
                isinstance(parent, ast.Attribute) and parent.value is node
            )
            if not is_attribute_receiver:
                raise ForbiddenImportError("Forbidden os usage: bare reference to os")

    def _check_os_attributes(self, tree: ast.AST, os_aliases: set[str]) -> None:
        """Reject os attributes outside SAFE_OS_ATTRS."""
        for node in ast.walk(tree):
            if _is_os_attribute(node, os_aliases) and node.attr not in SAFE_OS_ATTRS:
                raise ForbiddenImportError(f"Forbidden os attribute: os.{node.attr}")

    def _collect_os_aliases(self, tree: ast.AST) -> set[str]:
        """Return names bound to the os module itself. `import os.path as p`
        binds p to os.path, whose attributes are all allowed, so it is skipped."""
        aliases = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "os":
                        aliases.add(alias.asname or "os")
                    elif _module_root(alias.name) == "os" and alias.asname is None:
                        aliases.add("os")
        return aliases

    def _check_import(
        self, module: str, message: str, baseline_imports: set[str]
    ) -> None:
        """Reject blocked imports unless that top-level module is in the baseline."""
        root = _module_root(module)
        if root not in self.blocklist or root in baseline_imports:
            return
        raise ForbiddenImportError(message)

    def _is_forbidden_module_access(
        self, node: ast.AST, baseline_imports: set[str], module_aliases: set[str]
    ) -> bool:
        """Return whether a direct module attribute accesses a blocked module.

        Chained object attributes, such as pathlib.Path(...).parent.name, are not
        module accesses.
        """
        if not isinstance(node, ast.Attribute):
            return False
        if node.attr not in self.blocklist or node.attr in baseline_imports:
            return False
        return isinstance(node.value, ast.Name) and node.value.id in module_aliases

    def _collect_module_aliases(self, tree: ast.AST) -> set[str]:
        """Return imported module names and aliases, plus the pathlib name."""
        aliases = {"pathlib"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    aliases.add(alias.asname or _module_root(alias.name))
        return aliases

    def _collect_dynamic_import_aliases(self, tree: ast.AST) -> tuple[set[str], set[str]]:
        """Track names bound to the importlib module or to importlib.import_module
        directly, including `as` aliases, so renamed imports are still caught
        (e.g. `import importlib as il; il.import_module(...)`,
        `from importlib import import_module as loader; loader(...)`).
        "importlib" is included unconditionally so a bare `importlib.import_module(...)`
        is still caught even without a preceding `import importlib` in the same snippet.
        """
        importlib_aliases = {"importlib"}
        import_module_aliases: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "importlib":
                        importlib_aliases.add(alias.asname or alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.module == "importlib":
                    for alias in node.names:
                        if alias.name == _IMPORT_MODULE_ATTR:
                            import_module_aliases.add(alias.asname or alias.name)
        return importlib_aliases, import_module_aliases

    def _check_dynamic_import_call(
        self, node: ast.Call, importlib_aliases: set[str], import_module_aliases: set[str]
    ) -> None:
        func = node.func
        is_dunder_import = isinstance(func, ast.Name) and func.id == "__import__"
        is_import_module_attr = (
            isinstance(func, ast.Attribute)
            and func.attr == _IMPORT_MODULE_ATTR
            and isinstance(func.value, ast.Name)
            and func.value.id in importlib_aliases
        )
        is_import_module_name = isinstance(func, ast.Name) and func.id in import_module_aliases

        if not (is_dunder_import or is_import_module_attr or is_import_module_name):
            return
        if node.args:
            target = node.args[0]
        else:
            target = next(
                (keyword.value for keyword in node.keywords if keyword.arg == "name"),
                None,
            )
        if target is None:
            return
        if not isinstance(target, ast.Constant) or not isinstance(target.value, str):
            return

        if _module_root(target.value) in self.blocklist:
            raise ForbiddenImportError(f"Forbidden dynamic import: {target.value}")
