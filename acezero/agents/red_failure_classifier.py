# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import ast
import re
from dataclasses import dataclass
from pathlib import PurePath
from typing import Final, NamedTuple


@dataclass(frozen=True)
class RedVerdict:
    valid: bool
    reason: str


_VALID: Final = RedVerdict(valid=True, reason="")
_SETUP_CLAUSE: Final = (
    "a setup defect in the test rather than a failure of the target behavior"
)
_SECTION_HEADER: Final = "_"
# End of one test's section: the next test's header or a "====" banner.
_SECTION_END: Final = re.compile(r"^(?:_{3,} |={3,} )")
# A --tb=short frame header: "tests/test_cart.py:9: in test_total".
_FRAME: Final = re.compile(r"^(?P<file>\S+\.py):(?P<line>\d+): in (?P<func>\S+)$", re.MULTILINE)
# The raised exception's type, from the first "E   " line only: a later
# line is assertion-diff detail, not the exception.
_FIRST_E_LINE: Final = re.compile(r"^E\s.*$", re.MULTILINE)
_RAISED: Final = re.compile(r"^E\s+(?:[\w.]+\.)?(?P<type>[A-Z]\w*)(?::(?P<message>.*))?$")
# Failures that are the test's assertion outcome itself, never setup:
# Failed is pytest.fail / pytest.raises' "DID NOT RAISE".
_OUTCOME_TYPES: Final = frozenset({"AssertionError", "Failed", "NotImplementedError"})


class _DefectRule(NamedTuple):
    pattern: re.Pattern[str]
    template: str


# Each rule must match at the start of a raised-exception line (pytest's
# "E   " prefix, or a bare traceback's final line) -- never inside the test's
# own source or an assertion message, where a test that merely *expects*
# e.g. "validation error for X" as a string would otherwise be rejected.
_EXCEPTION_LINE: Final = r"^(?:E\s+)?"


def _defect(pattern: str, body: str) -> _DefectRule:
    return _DefectRule(
        re.compile(_EXCEPTION_LINE + pattern, re.MULTILINE), f"{body}, {_SETUP_CLAUSE}"
    )


# A rule with a "model" group is treated as valid when the target defines
# that class, since the missing behavior then lives on the target itself.
_DEFECT_RULES: Final[tuple[_DefectRule, ...]] = (
    _defect(
        r"fixture '(?P<fixture>\w+)' not found",
        "fixture '{fixture}' is not available to {test}: the test requests a pytest "
        "fixture that is not defined",
    ),
    _defect(
        r"(?:[\w.]+\.)?ValidationError: \d+ validation errors? for (?P<model>\w+)",
        "{model} validation error in {test}: the test constructs {model} with missing "
        "required fields",
    ),
    _defect(
        r"TypeError: (?P<model>\w+)\.__init__\(\) missing \d+ required positional argument",
        "{model} constructor missing required argument in {test}: the test calls "
        "{model}(...) without a required positional argument",
    ),
    _defect(
        r"TypeError: (?P<model>\w+)\.__init__\(\) got an unexpected keyword argument "
        r"'(?P<kwarg>\w+)'",
        "{model} constructor rejects keyword argument '{kwarg}' in {test}: the test "
        "calls {model}(...) with a field the constructor does not accept",
    ),
)


def _invalid(template: str, **fields: str) -> RedVerdict:
    return RedVerdict(valid=False, reason=template.format(**fields))


def _class_defined(source: str, name: str) -> bool:
    pattern = rf"^\s*class\s+{re.escape(name)}\b"
    return re.search(pattern, source, re.MULTILINE) is not None


def _test_section(output: str, test_name: str) -> str | None:
    """The test's own section, up to the next test's header, so another
    test's traceback is never read as this one's."""
    marker = f" {test_name} "
    lines = output.splitlines(keepends=True)
    for index, line in enumerate(lines):
        if line.startswith(_SECTION_HEADER) and marker in line:
            for end in range(index + 1, len(lines)):
                if _SECTION_END.match(lines[end]):
                    return "".join(lines[index:end])
            return "".join(lines[index:])
    return None


def _target_names(target_file: str, target_source: str, test_source: str) -> set[str]:
    """Everything that refers to the target: its module name, its top-level
    definitions, and whatever the test imports from it."""
    stem = PurePath(target_file).stem
    names = {stem}
    names.update(_top_level_names(target_source))
    try:
        tree = ast.parse(test_source)
    except SyntaxError:
        return names
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[-1] == stem:
            names.update(alias.asname or alias.name for alias in node.names)
    return names


def _top_level_names(source: str) -> set[str]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    return {
        node.name for node in tree.body
        if isinstance(node, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
    }


def _mentions(text: str, names: set[str]) -> bool:
    return any(re.search(rf"\b{re.escape(name)}\b", text) for name in names)


def _first_target_line(test_source: str, test_name: str, names: set[str]) -> int | None:
    """Line of the test function's first reference to the target, if any."""
    try:
        tree = ast.parse(test_source)
    except SyntaxError:
        return None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == test_name:
            lines = [
                child.lineno for child in ast.walk(node)
                if isinstance(child, ast.Name) and child.id in names
            ]
            return min(lines, default=None)
    return None


def _test_bindings(
    tree: ast.Module, test_function: ast.FunctionDef | ast.AsyncFunctionDef,
) -> tuple[set[str], set[str]]:
    """Return names bound at module level and inside the test function."""
    module_bindings: set[str] = set()

    def add_assignment_targets(target: ast.AST) -> None:
        module_bindings.update(
            node.id for node in ast.walk(target)
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)
        )

    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                add_assignment_targets(target)
        elif isinstance(node, ast.AnnAssign | ast.AugAssign):
            add_assignment_targets(node.target)
        elif isinstance(node, ast.Import):
            module_bindings.update(
                alias.asname or alias.name.split(".")[0] for alias in node.names
            )
        elif isinstance(node, ast.ImportFrom):
            module_bindings.update(
                alias.asname or alias.name for alias in node.names
                if alias.name != "*"
            )
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            module_bindings.add(node.name)

    function_bindings = {
        node.id for node in ast.walk(test_function)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)
    }
    function_bindings.update(
        node.arg for node in ast.walk(test_function) if isinstance(node, ast.arg)
    )
    for node in ast.walk(test_function):
        if isinstance(node, ast.alias):
            function_bindings.add(node.asname or node.name.split(".")[0])
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            function_bindings.add(node.name)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            function_bindings.add(node.name)

    return module_bindings, function_bindings


def _undefined_test_name_verdict(
    section: str, test_name: str, test_file: str, test_source: str,
    target_file: str, target_source: str,
) -> RedVerdict | None:
    """Classify an unbound name read by the new test itself."""
    first = _FIRST_E_LINE.search(section)
    raised = _RAISED.match(first.group()) if first else None
    if raised is None or raised["type"] != "NameError":
        return None
    name_error = re.fullmatch(
        r"\s*name ['\"](?P<name>\w+)['\"] is not defined",
        raised["message"] or "",
    )
    if name_error is None:
        return None

    frames = list(_FRAME.finditer(section))
    if not frames or PurePath(frames[-1]["file"]).name != PurePath(test_file).name:
        return None

    try:
        tree = ast.parse(test_source)
    except SyntaxError:
        return None
    if any(
        isinstance(node, ast.ImportFrom)
        and any(alias.name == "*" for alias in node.names)
        for node in ast.walk(tree)
    ):
        return None

    test_function = next(
        (
            node for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
            and node.name == test_name
        ),
        None,
    )
    if test_function is None:
        return None

    name = name_error["name"]
    reads_name = any(
        isinstance(node, ast.Name)
        and node.id == name
        and isinstance(node.ctx, ast.Load)
        for node in ast.walk(test_function)
    )
    if not reads_name:
        return None

    module_bindings, function_bindings = _test_bindings(tree, test_function)
    if name in module_bindings or name in function_bindings:
        return None

    target_names = _target_names(target_file, target_source, test_source)
    if _first_target_line(test_source, test_name, target_names) is None:
        return None

    return _invalid(
        "NameError in {test}: the test reads {name}, which the test file never "
        "defines or imports, and no star import could supply it; define {name} "
        "in the test file or import it",
        test=test_name,
        name=name,
    )


def _frame_verdict(
    section: str, test_name: str, target_source: str,
    test_file: str, target_file: str, test_source: str,
) -> RedVerdict:
    """A failure the pattern rules don't know is a setup defect when its
    traceback never enters the target, its message doesn't name the target,
    and the test failed before its first use of the target. Anything this
    can't place is a valid RED."""
    first = _FIRST_E_LINE.search(section)
    raised = _RAISED.match(first.group()) if first else None
    if raised is None or raised["type"] in _OUTCOME_TYPES:
        return _VALID
    frames = list(_FRAME.finditer(section))
    if any(PurePath(f["file"]).name == target_file for f in frames):
        return _VALID
    names = _target_names(target_file, target_source, test_source)
    if _mentions(raised["message"] or "", names):
        return _VALID
    test_frames = [f for f in frames if PurePath(f["file"]).name == test_file]
    if not test_frames:
        return _VALID
    # The source line --tb=short prints under each test-file frame: a
    # fixture or helper that calls the target is not "before" it.
    for frame in test_frames:
        shown = section[frame.end():].lstrip("\n").split("\n", 1)[0]
        if _mentions(shown, names):
            return _VALID
    own = next((f for f in test_frames if f["func"] == test_name), None)
    if own is None:
        where = f"its fixture '{test_frames[0]['func']}'"
    else:
        first_use = _first_target_line(test_source, test_name, names)
        if first_use is None or int(own["line"]) >= first_use:
            return _VALID
        where = f"line {own['line']}, before its first use of the target"
    return _invalid(
        "{error} raised in {test}'s own setup ({where}), " + _SETUP_CLAUSE,
        error=raised["type"], test=test_name, where=where,
    )


def _defect_verdict(text: str, test_name: str, target_source: str) -> RedVerdict | None:
    for rule in _DEFECT_RULES:
        match = rule.pattern.search(text)
        if match is None:
            continue
        fields = match.groupdict()
        model = fields.get("model")
        if model is not None and _class_defined(target_source, model):
            return _VALID
        return _invalid(rule.template, test=test_name, **fields)
    return None


def classify_red_failure(
    output: str, test_name: str, target_source: str,
    *, test_file: str = "", target_file: str = "", test_source: str = "",
) -> RedVerdict:
    section = _test_section(output, test_name)
    # Without a pytest section header, classify the raw output so bare
    # tracebacks are still recognized as setup defects.
    text = output if section is None else section

    # A constructor error raised inside the target is a target behavior failure,
    # even when its exception shape also matches a setup-defect rule.
    if (
        section is not None
        and test_file
        and target_file
        and any(
            PurePath(frame["file"]).name == target_file
            for frame in _FRAME.finditer(section)
        )
    ):
        return _VALID

    if section is not None and test_file:
        undefined_name = _undefined_test_name_verdict(
            section, test_name, test_file, test_source, target_file, target_source,
        )
        if undefined_name is not None:
            return undefined_name

    defect = _defect_verdict(text, test_name, target_source)
    if defect is not None:
        return defect

    # Frames can only be placed with both file names, and only within the
    # test's own section.
    if section is not None and test_file and target_file:
        return _frame_verdict(
            section, test_name, target_source,
            test_file, target_file, test_source,
        )

    # Conservative by design: only a recognised construction error on
    # a collaborator is invalid. Anything else -- including a collection
    # error for a target module that doesn't exist yet, the normal first-
    # cycle RED -- is a valid missing-behavior failure.
    return _VALID
