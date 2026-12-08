# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Lint feedback: ruff's findings parsed for REFACTOR's prompt, the
end-of-build replacement of the pod's star import with explicit names, and
the missing docstrings a build is responsible for (part 2).

Spec: features/lint_feedback.feature. Pure and stdlib only; run_ruff
(acezero/utils/ruff_runner.py), the pod and _build_feature apply it.
"""

import ast
import difflib
import re

DOCSTRING_CODES = ("D100", "D101", "D102", "D103", "D104", "D105", "D106", "D107")

_FINDING = re.compile(
    r"^(?P<path>[^:]+):(?P<line>\d+):(?P<col>\d+): (?P<code>[A-Z]+[0-9]+) (?P<message>.+)$"
)
_FIXABLE = "[*] "


def parse_ruff_concise(output):
    """One dict per finding line of `ruff check --output-format concise`;
    every other line is ignored."""
    findings = []
    for line in output.splitlines():
        match = _FINDING.match(line)
        if match is None:
            continue
        message = match["message"]
        fixable = message.startswith(_FIXABLE)
        findings.append({
            "path": match["path"],
            "line": int(match["line"]),
            "col": int(match["col"]),
            "code": match["code"],
            "message": message[len(_FIXABLE):] if fixable else message,
            "fixable": fixable,
        })
    return findings


def lint_prompt(findings, max_items=20):
    """REFACTOR's lint section: at most max_items findings, then a count of
    the rest; "" when there are none."""
    if not findings:
        return ""
    lines = ["Lint findings (ruff) in the module; fix each one without changing behaviour:"]
    lines += [f"- line {f['line']}: {f['code']} {f['message']}" for f in findings[:max_items]]
    if len(findings) > max_items:
        lines.append(f"- ... and {len(findings) - max_items} more")
    return "\n".join(lines)


def _alias_name(alias):
    return alias.asname or alias.name.split(".")[0]


def _defined_names(module_tree):
    """Names the module defines at its top level."""
    names = set()
    for node in module_tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update(_alias_name(a) for a in node.names if a.name != "*")
    return names


def _free_names(tree):
    """Names read somewhere in tree but bound nowhere in it (any scope)."""
    loaded, bound = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            (loaded if isinstance(node.ctx, ast.Load) else bound).add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(node.name)
        elif isinstance(node, ast.arg):
            bound.add(node.arg)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            bound.update(_alias_name(a) for a in node.names if a.name != "*")
        elif isinstance(node, ast.ExceptHandler) and node.name:
            bound.add(node.name)
        elif isinstance(node, (ast.MatchAs, ast.MatchStar)) and node.name:
            bound.add(node.name)
    return loaded - bound


def explicit_imports(test_code, module_name, module_source):
    """test_code with its first top-level `from <module_name> import *` line
    replaced by the names it uses that module_source defines, or removed
    when it uses none; unchanged without that line or when either source
    does not parse."""
    try:
        test_tree = ast.parse(test_code)
        module_tree = ast.parse(module_source)
    except SyntaxError:
        return test_code
    star = f"from {module_name} import *"
    lines = test_code.splitlines(keepends=True)
    for node in test_tree.body:
        if isinstance(node, ast.ImportFrom) and lines[node.lineno - 1].rstrip("\n") == star:
            names = sorted(_free_names(test_tree) & _defined_names(module_tree))
            lines[node.lineno - 1] = f"from {module_name} import {', '.join(names)}\n" if names else ""
            return "".join(lines)
    return test_code


def touched_lines(before, after):
    """The 1-based line numbers of after that differ from before: lines
    replaced or inserted, and the line just before lines removed (line 1
    when they were at the top), so a stripped docstring marks its def."""
    touched = set()
    matcher = difflib.SequenceMatcher(
        None, before.splitlines(), after.splitlines(), autojunk=False,
    )
    for operation, _, _, after_start, after_end in matcher.get_opcodes():
        if operation in ("replace", "insert"):
            touched.update(range(after_start + 1, after_end + 1))
        elif operation == "delete":
            touched.add(after_start if after_start > 0 else 1)
    return touched


def new_docstring_findings(findings, before, after):
    """The docstring findings (DOCSTRING_CODES) the build is responsible
    for: all of them when before is None (a file the build created),
    otherwise those on a line touched_lines(before, after) gives."""
    changed_lines = None if before is None else touched_lines(before, after)
    docstring_findings = []
    for finding in findings:
        if finding["code"] not in DOCSTRING_CODES:
            continue
        if changed_lines is not None and finding["line"] not in changed_lines:
            continue
        docstring_findings.append(finding)
    return docstring_findings
