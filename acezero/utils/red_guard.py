# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""RED guard: RED's rewritten test file must add exactly one new test and
leave every existing test as it was.

Spec: features/red_guard.feature. Pure and stdlib only; PythonLanguagePod's
run_red applies it before the pulse.
"""

import ast

TEST_PREFIX = "test_"
TEST_CLASS_PREFIX = "Test"


def _is_test(node):
    return isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith(
        TEST_PREFIX
    )


def _parsed_tests(source):
    """(qualified name, def node) for every test pytest would collect from
    source, in file order, one entry per definition. None when it does not
    parse."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    tests = []
    for node in tree.body:
        if _is_test(node):
            tests.append((node.name, node))
        elif isinstance(node, ast.ClassDef) and node.name.startswith(TEST_CLASS_PREFIX):
            tests.extend(
                (f"{node.name}.{member.name}", member) for member in node.body if _is_test(member)
            )
    return tests


def test_functions(source):
    """The tests pytest would collect from source, by qualified name, in file
    order; a name defined twice is listed twice. None when it does not parse."""
    tests = _parsed_tests(source)
    return None if tests is None else [name for name, _ in tests]


# The name starts with "test": without this, pytest collects the imported
# function as a test in every module that imports it.
test_functions.__test__ = False


def _last_definitions(tests):
    """name -> ast.dump of its last definition, the one Python keeps."""
    return {name: ast.dump(node, include_attributes=False) for name, node in tests}


def _unique(names):
    return list(dict.fromkeys(names))


def check_red(code, existing):
    """Compare RED's rewritten test file with the one on disk.

    errors lists every rule broken, in the spec's order; [] accepts the
    rewrite. When either file does not parse, nothing is reported: the pulse
    reports the syntax error.
    """
    code_tests = _parsed_tests(code)
    existing_tests = _parsed_tests(existing)
    if code_tests is None or existing_tests is None:
        return {"new": [], "dropped": [], "changed": [], "duplicates": [], "errors": []}

    code_defs = _last_definitions(code_tests)
    existing_defs = _last_definitions(existing_tests)
    existing_names = _unique(name for name, _ in existing_tests)

    seen = set()
    duplicates = []
    for name, _ in code_tests:
        if name in seen and name not in duplicates:
            duplicates.append(name)
        seen.add(name)
    dropped = [name for name in existing_names if name not in code_defs]
    changed = [
        name
        for name in existing_names
        if name in code_defs and code_defs[name] != existing_defs[name]
    ]
    new = _unique(name for name, _ in code_tests if name not in existing_defs)

    errors = []
    if duplicates:
        errors.append(f"duplicate tests: {', '.join(duplicates)}")
    if dropped:
        errors.append(f"dropped existing tests: {', '.join(dropped)}")
    if changed:
        errors.append(f"changed existing tests: {', '.join(changed)}")
    if not new:
        errors.append("no new test")
    elif len(new) > 1:
        errors.append(f"more than one new test: {', '.join(new)}")
    return {
        "new": new,
        "dropped": dropped,
        "changed": changed,
        "duplicates": duplicates,
        "errors": errors,
    }


def red_rejection(errors):
    """The RED_INVALID error TDDCycleRunner retries RED with."""
    return (
        f"RED_INVALID: {'; '.join(errors)} -- "
        "keep every existing test unchanged and append exactly one new test"
    )
