# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Utilities for identifying names defined in Python source."""

import ast
import builtins
import symtable


def defined_names(source):
    """Return names defined by top-level functions, classes, and assignments."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return frozenset()
    names = set()

    def add_target(target):
        if isinstance(target, ast.Name):
            names.add(target.id)
            return

        if isinstance(target, ast.Starred):
            add_target(target.value)
            return

        if isinstance(target, (ast.Tuple, ast.List)):
            for element in target.elts:
                add_target(element)

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                add_target(target)
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
            add_target(node.target)

    return frozenset(names)


def _insert_imports_after_leading_statements(test_source, tree, imports):
    """Insert imports after a module docstring and any leading imports."""
    leading_statements = []
    for statement in tree.body:
        is_docstring = (
            isinstance(statement, ast.Expr)
            and isinstance(statement.value, ast.Constant)
            and isinstance(statement.value.value, str)
        )
        if is_docstring and not leading_statements:
            leading_statements.append(statement)
        elif isinstance(statement, (ast.Import, ast.ImportFrom)):
            leading_statements.append(statement)
        else:
            break

    if leading_statements:
        end_line = leading_statements[-1].end_lineno
        lines = test_source.splitlines(keepends=True)
        insertion = sum(len(line) for line in lines[:end_line])
    else:
        insertion = 0

    generated = "\n".join(imports) + "\n"
    prefix = test_source[:insertion]
    suffix = test_source[insertion:]
    if prefix and not prefix.endswith(("\n", "\r")):
        generated = "\n" + generated
    return prefix + generated + suffix


def add_missing_imports(
    test_source,
    module_name,
    module_source,
    siblings,
    stdlib,
):
    """Return test source prefixed with imports for its unresolved names."""
    try:
        tree = ast.parse(test_source)
    except SyntaxError:
        return test_source

    has_star_import = any(
        isinstance(node, ast.ImportFrom)
        and any(alias.name == "*" for alias in node.names)
        for node in ast.walk(tree)
    )
    if has_star_import:
        return test_source

    def is_requested_module_import(node):
        if isinstance(node, ast.ImportFrom):
            return node.level == 0 and node.module == module_name
        if isinstance(node, ast.Import):
            return any(alias.name == module_name for alias in node.names)
        return False

    imports_requested_module = any(
        is_requested_module_import(node) for node in ast.walk(tree)
    )

    if hasattr(siblings, "items"):
        sibling_items = siblings.items()
    else:
        sibling_items = siblings

    siblings = []
    for item in sibling_items:
        try:
            sibling_module, sibling_source = item
        except (TypeError, ValueError):
            continue
        if isinstance(sibling_module, str) and isinstance(sibling_source, str):
            siblings.append((sibling_module, sibling_source))

    if isinstance(stdlib, str):
        recognized_modules = {stdlib}
    else:
        recognized_modules = {
            name for name in stdlib if isinstance(name, str)
        }
    recognized_roots = {name.split(".", 1)[0] for name in recognized_modules}

    dotted_roots = set()
    dotted_attribute_roots = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            root = node
            while isinstance(root, ast.Attribute):
                root = root.value
            if isinstance(root, ast.Name):
                dotted_attribute_roots.add(root.id)
                if root.id in recognized_roots:
                    dotted_roots.add(root.id)

    symbol_table = symtable.symtable(test_source, "<test>", "exec")
    module_bound_names = {
        symbol.get_name()
        for symbol in symbol_table.get_symbols()
        if symbol.is_assigned() or symbol.is_imported()
    }
    referenced_names = set()

    def add_global_references(table, include_module_scope=False):
        for symbol in table.get_symbols():
            if not symbol.is_referenced():
                continue
            if not include_module_scope and not symbol.is_global():
                continue
            if symbol.get_name() in module_bound_names:
                continue
            referenced_names.add(symbol.get_name())
        for child in table.get_children():
            add_global_references(child)

    add_global_references(symbol_table, include_module_scope=True)
    builtin_names = set(dir(builtins))
    unresolved_names = {
        name
        for name in referenced_names
        if name not in builtin_names
        and not (name.startswith("__") and name.endswith("__"))
    }

    implementation_names = defined_names(module_source)
    try:
        implementation_tree = ast.parse(module_source)
    except SyntaxError:
        implementation_tree = None
    implementation_has_imports = implementation_tree is not None and any(
        isinstance(node, (ast.Import, ast.ImportFrom))
        for node in ast.walk(implementation_tree)
    )
    class_pattern_subjects = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Match) or not isinstance(node.subject, ast.Name):
            continue
        has_implementation_class_pattern = any(
            isinstance(pattern, ast.MatchClass)
            and isinstance(pattern.cls, ast.Name)
            and pattern.cls.id in implementation_names
            for case in node.cases
            for pattern in ast.walk(case.pattern)
        )
        if has_implementation_class_pattern:
            class_pattern_subjects.add(node.subject.id)
    unresolved_names.difference_update(class_pattern_subjects)
    sibling_names = [
        (sibling_module, defined_names(sibling_source))
        for sibling_module, sibling_source in siblings
    ]
    module_sibling_names = {
        name
        for sibling_module, names in sibling_names
        if sibling_module == module_name
        for name in names
    }

    def matching_sibling_modules(name):
        return [
            sibling_module
            for sibling_module, names in sibling_names
            if sibling_module != module_name and name in names
        ]

    def is_redundant_module_sibling_name(name):
        return name in module_sibling_names and any(
            other_name != name
            and len(matching_sibling_modules(other_name)) == 1
            for other_name in unresolved_names
        )

    def source_module_for(name, matching_modules):
        if name in implementation_names:
            return module_name

        if len(matching_modules) == 1:
            return matching_modules[0]
        return module_name

    def should_skip_import(name, matching_modules):
        if (
            len(matching_modules) > 1
            and name not in implementation_names
            and name not in recognized_roots
        ):
            return True

        if (
            implementation_has_imports
            and not implementation_names
            and not any(names for _, names in sibling_names)
            and not matching_modules
            and name not in recognized_roots
        ):
            return True

        is_unresolved_dotted_attribute = (
            name in dotted_attribute_roots
            and name not in recognized_roots
            and name not in implementation_names
            and not matching_modules
        )
        is_unknown_name = (
            name not in implementation_names
            and name not in recognized_roots
            and not matching_modules
        )
        return is_unresolved_dotted_attribute or is_unknown_name

    imports_by_module = {}
    plain_imports = set()
    for name in unresolved_names:
        if name == "string" and name not in recognized_roots:
            continue
        if is_redundant_module_sibling_name(name):
            continue

        matching_modules = matching_sibling_modules(name)
        if should_skip_import(name, matching_modules):
            continue

        needs_plain_import = (
            (name in dotted_roots or name in recognized_roots)
            and name not in implementation_names
            and len(matching_modules) != 1
        )
        if needs_plain_import:
            plain_imports.add(name)
            continue

        should_skip_requested_module_name = (
            imports_requested_module
            and name not in implementation_names
            and len(matching_modules) != 1
        )
        if should_skip_requested_module_name:
            continue

        imports_by_module.setdefault(
            source_module_for(name, matching_modules), set()
        ).add(name)

    for name in plain_imports:
        imports_by_module.pop(name, None)

    import_lines = [f"import {name}" for name in sorted(plain_imports)]
    for source_module, names in sorted(imports_by_module.items()):
        imported_names = ", ".join(sorted(names))
        import_lines.append(f"from {source_module} import {imported_names}")

    if not import_lines:
        return test_source

    return _insert_imports_after_leading_statements(
        test_source, tree, import_lines
    )


def spec_imports(feature_text: str) -> tuple[str, ...]:
    """Return valid absolute imports written in feature comment lines."""
    try:
        lines = feature_text.splitlines()
    except Exception:
        return ()

    comments = [
        line.lstrip()[1:].strip() if line.lstrip().startswith("#") else None
        for line in lines
    ]
    def is_valid_import(statement):
        return isinstance(statement, ast.Import) or (
            isinstance(statement, ast.ImportFrom)
            and statement.level == 0
            and all(alias.name != "*" for alias in statement.names)
        )

    imports = []
    index = 0

    while index < len(comments):
        text = comments[index]
        if text is None or not text.startswith(("import ", "from ")):
            index += 1
            continue

        candidate = text
        next_index = index + 1
        try:
            parsed = ast.parse(candidate)
        except SyntaxError as error:
            if "never closed" not in error.msg:
                index += 1
                continue
            while next_index < len(comments) and comments[next_index] is not None:
                candidate += "\n" + comments[next_index]
                next_index += 1
                try:
                    parsed = ast.parse(candidate)
                    break
                except SyntaxError as continuation_error:
                    if "never closed" not in continuation_error.msg:
                        parsed = None
                        break
            else:
                parsed = None
            if parsed is None:
                index = max(index + 1, next_index)
                continue

        if len(parsed.body) == 1 and is_valid_import(parsed.body[0]):
            try:
                imports.append(ast.unparse(parsed.body[0]))
            except Exception:
                pass
        index = max(index + 1, next_index)

    return tuple(imports)


def add_spec_imports(test_source: str, spec_imports: tuple[str, ...]) -> str:
    """Return test source prefixed with spec imports that bind missing names."""
    try:
        tree = ast.parse(test_source)
    except SyntaxError:
        return test_source

    if any(
        isinstance(node, ast.ImportFrom)
        and any(alias.name == "*" for alias in node.names)
        for node in ast.walk(tree)
    ):
        return test_source

    symbol_table = symtable.symtable(test_source, "<test>", "exec")
    module_bound_names = {
        symbol.get_name()
        for symbol in symbol_table.get_symbols()
        if symbol.is_assigned() or symbol.is_imported()
    }
    referenced_names = set()

    def add_global_references(table, include_module_scope=False):
        for symbol in table.get_symbols():
            if not symbol.is_referenced():
                continue
            if not include_module_scope and not symbol.is_global():
                continue
            if symbol.get_name() not in module_bound_names:
                referenced_names.add(symbol.get_name())
        for child in table.get_children():
            add_global_references(child)

    add_global_references(symbol_table, include_module_scope=True)
    builtin_names = set(dir(builtins))
    missing_names = {
        name
        for name in referenced_names
        if name not in builtin_names
        and not (name.startswith("__") and name.endswith("__"))
    }

    entry_bindings = []
    binding_counts = {}
    for entry in spec_imports:
        try:
            parsed = ast.parse(entry)
        except (SyntaxError, TypeError):
            continue
        if len(parsed.body) != 1:
            continue

        statement = parsed.body[0]
        bound_names = set()
        if isinstance(statement, ast.Import):
            for alias in statement.names:
                bound_names.add(alias.asname or alias.name.split(".", 1)[0])
        elif isinstance(statement, ast.ImportFrom):
            for alias in statement.names:
                if alias.name != "*":
                    bound_names.add(alias.asname or alias.name)
        else:
            continue

        entry_bindings.append((entry, bound_names))
        for name in bound_names:
            binding_counts[name] = binding_counts.get(name, 0) + 1

    imports = [
        entry
        for entry, bound_names in entry_bindings
        if any(
            name in missing_names and binding_counts[name] == 1
            for name in bound_names
        )
    ]
    if not imports:
        return test_source

    return _insert_imports_after_leading_statements(test_source, tree, imports)
