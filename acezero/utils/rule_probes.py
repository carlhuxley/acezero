# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""features/rule_probes.feature: after a build, probe each spec rule with
inputs the examples don't use, and report the rules that may not hold."""

import ast
import re

from acezero.utils.code_extraction import extract_code


def example_inputs(feature_text: str) -> list[str]:
    """Return distinct scenario example values in feature-file order."""
    feature_start = re.search(r"^\s*Feature\s*:", feature_text, re.MULTILINE)
    if feature_start is None:
        return []

    values = []
    seen = set()
    examples_pending = False
    examples_header_seen = False

    for line in feature_text[feature_start.end() :].splitlines():
        if re.match(r"^\s*Examples\s*:", line):
            examples_pending = True
            examples_header_seen = False
            continue

        if examples_pending:
            if line.strip().startswith("|") and line.strip().endswith("|"):
                cells = [cell.strip() for cell in line.strip()[1:-1].split("|")]
                if examples_header_seen:
                    for value in cells:
                        if value and value not in seen:
                            seen.add(value)
                            values.append(value)
                else:
                    examples_header_seen = True
                continue
            if not line.strip():
                continue
            examples_pending = False

        if re.match(r"^\s*(?:Given|When|Then|And|But)\b", line):
            for match in re.finditer(r'"([^"]*)"', line):
                value = match.group(1)
                if value and not re.fullmatch(r"<[^<>]+>", value) and value not in seen:
                    seen.add(value)
                    values.append(value)

    return values


def probe_prompt(
    rules: list[dict[str, str]],
    module_path: str,
    module_source: str,
    examples: list[str],
    imports: str,
) -> str:
    """Return a prompt for writing rule probes against a module."""
    rule_lines = "\n".join(f"[{rule['id']}] {rule['text']}" for rule in rules)
    module_body = module_source if module_source.endswith("\n") else module_source + "\n"
    import_body = imports if imports.endswith("\n") else imports + "\n"

    sections = [
        (
            "Write one pytest test for each rule below. The module has passed tests "
            "built from examples of these rules; your tests check the rules with "
            "other inputs, to find where the module meets an example but not its rule."
        ),
        f"Rules:\n{rule_lines}",
        f"Module ({module_path}):\n```python\n{module_body}```",
    ]

    if examples:
        example_lines = "\n".join(repr(example) for example in examples)
        sections.append(
            "Inputs the spec's examples already use (use none of these):\n"
            f"{example_lines}"
        )

    sections.extend(
        [
            f"Import the module exactly as the existing tests do:\n"
            f"```python\n{import_body}```",
            (
                "Name each test test_<id in lower case>_<what it checks>, such as "
                "test_r6_plural_title. Assert what the rule says, not what the module "
                "does. Read no file and use no network. Reply with one ```python fence "
                "holding the whole test file, and nothing else."
            ),
        ]
    )
    return "\n\n".join(sections)


def parse_probes(reply: str, rule_ids) -> dict[str, object]:
    """Return extracted probe source and its matching test-to-rule mapping."""
    source = extract_code(reply)
    try:
        module = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return {"source": "", "tests": {}}

    allowed_rule_ids = set(rule_ids)
    tests = {}
    for node in module.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            match = re.fullmatch(r"test_r(\d+)_.+", node.name)
            if match:
                rule_id = f"R{match.group(1)}"
                if rule_id in allowed_rule_ids:
                    tests[node.name] = rule_id

    return {"source": source, "tests": tests}


def probe_outcomes(output: str, tests) -> list[dict[str, str]]:
    """Return pytest outcomes and reasons sorted by rule number and test name."""
    lines = output.splitlines()
    cases = {name: [] for name in tests}

    for line in lines:
        for name in tests:
            match = re.search(
                rf"::{re.escape(name)}(?:\[([^\]]*)\])?\s+(PASSED|FAILED|ERROR)\b",
                line,
            )
            if match:
                case_id, status = match.groups()
                cases[name].append(
                    {
                        "id": case_id,
                        "display": name + (f"[{case_id}]" if case_id is not None else ""),
                        "status": status.lower(),
                    }
                )

    outcomes = []
    for name in sorted(tests, key=lambda item: (int(tests[item][1:]), item)):
        test_cases = cases[name]
        failed_cases = [
            case for case in test_cases if case["status"] in {"failed", "error"}
        ]
        if any(case["status"] == "failed" for case in test_cases):
            outcome = "failed"
        elif any(case["status"] == "error" for case in test_cases):
            outcome = "error"
        elif test_cases:
            outcome = "passed"
        else:
            outcome = "not run"

        reason = ""
        if failed_cases:
            case = failed_cases[0]
            section_start = None
            for index, line in enumerate(lines):
                header = re.fullmatch(r"_+ (.+?) _+", line)
                if header and header.group(1) == case["display"]:
                    section_start = index + 1
                    break

            if section_start is not None:
                section_end = len(lines)
                for index in range(section_start, len(lines)):
                    if re.fullmatch(r"_+ .+ _+", lines[index]):
                        section_end = index
                        break
                for line in lines[section_start:section_end]:
                    if line.startswith("E "):
                        reason = line[1:].lstrip()
                        break

            if not reason:
                for line in lines:
                    summary = re.match(
                        rf"^(?:FAILED|ERROR)\s+.*::{re.escape(case['display'])}"
                        rf"(?:\s+-\s*(.*))?$",
                        line,
                    )
                    if summary:
                        reason = (summary.group(1) or "").strip()
                        break

            if case["id"] is not None:
                reason = f"[{case['id']}] " + reason

        outcomes.append(
            {
                "rule": tests[name],
                "test": name,
                "outcome": outcome,
                "reason": reason,
            }
        )

    return outcomes


def probe_report(outcomes: list[dict[str, str]]) -> list[str]:
    """Return messages for probe outcomes that did not pass."""
    return [
        f"rule {outcome['rule']} may not hold: "
        f"{outcome['test']} {outcome['outcome']}"
        + (f": {outcome['reason']}" if outcome["reason"] else "")
        for outcome in outcomes
        if outcome["outcome"] != "passed"
    ]
