# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Rule coverage: every rule a spec marks [Rn] has a scenario tagged
@rule-Rn, so RED writes a test for it.

Spec: features/rule_coverage.feature. Pure and stdlib only; `ace tdd`
(acezero/cli/main.py) refuses a spec with an uncovered rule.
"""

import re

_RULE_TAG_PATTERN = re.compile(r"@rule-(R\d+)(?![A-Za-z0-9_-])")
_FEATURE_PATTERN = re.compile(r"^feature:", re.IGNORECASE)
_SCENARIO_PATTERN = re.compile(
    r"^scenario(?:\s+outline|\s+template)?\s*:\s*(.*?)\s*$",
    re.IGNORECASE,
)


def parse_rules(feature_text):
    """The [Rn] rules in the comment lines before Feature:, in file order."""
    rules = []
    seen_rule_ids = set()
    current_rule = None

    current_indent = None

    for line in feature_text.splitlines():
        line_text = line.strip()
        if _FEATURE_PATTERN.match(line_text):
            break
        if not line_text.startswith("#"):
            current_rule = None
            current_indent = None
            continue

        comment_line = line_text[1:]
        indent = len(comment_line) - len(comment_line.lstrip())
        comment_text = comment_line.strip()
        if not comment_text:
            current_rule = None
            current_indent = None
            continue

        rule_match = re.match(r"^\[(?P<rule_id>R\d+)\]\s+(?P<rule_text>.+)$", comment_text)
        if rule_match:
            rule_id = rule_match.group("rule_id")
            if rule_id in seen_rule_ids:
                raise ValueError(f"rule {rule_id} is stated twice")
            current_rule = {
                "id": rule_id,
                "text": rule_match.group("rule_text").strip(),
            }
            current_indent = indent
            rules.append(current_rule)
            seen_rule_ids.add(rule_id)
        elif current_rule is not None and indent > current_indent:
            current_rule["text"] += " " + comment_text
        else:
            current_rule = None
            current_indent = None

    return rules


def scenario_rules(feature_text):
    """Each scenario's @rule- tag ids, in file order; doc strings skipped."""
    scenarios = []
    pending_rules = []
    doc_string_delimiter = None

    for line in feature_text.splitlines():
        line_text = line.strip()
        if doc_string_delimiter is not None:
            if line_text == doc_string_delimiter:
                doc_string_delimiter = None
            continue
        if line_text.startswith('"""') or line_text.startswith("```"):
            doc_string_delimiter = line_text[:3]
            pending_rules = []
            continue
        if not line_text:
            continue
        if line_text.startswith("#"):
            continue
        if line_text.startswith("@"):
            for rule_id in _RULE_TAG_PATTERN.findall(line_text):
                if rule_id not in pending_rules:
                    pending_rules.append(rule_id)
            continue

        scenario_match = _SCENARIO_PATTERN.match(line_text)
        if scenario_match:
            scenarios.append({
                "scenario": scenario_match.group(1),
                "rules": pending_rules,
            })
        pending_rules = []

    return scenarios


def scenario_spec_rules(feature_text, scenario_name):
    """The [Rn] rules the scenario named scenario_name is tagged with, as
    [{"id", "text"}] in tag order (features/cognitive_trace_spec_rules.feature
    part 2). [] when there is no feature text or name, no such scenario, or
    the rules cannot be read; tags naming no stated rule are skipped, as
    rule_coverage reports them. An outline row's name, "<name> [example N]",
    finds its outline's rules. Hand-written glue."""
    if not feature_text or not scenario_name:
        return []
    try:
        rules = {rule["id"]: rule["text"] for rule in parse_rules(feature_text)}
    except ValueError:
        return []
    tagged = {scenario["scenario"]: scenario["rules"] for scenario in reversed(scenario_rules(feature_text))}
    # An outline row is named "<outline name> [example N]" (gherkin_feature_bridge).
    rule_ids = tagged.get(scenario_name, tagged.get(re.sub(r" \[example \d+\]$", "", scenario_name), []))
    return [{"id": rule_id, "text": rules[rule_id]} for rule_id in rule_ids if rule_id in rules]


def rule_coverage(feature_text):
    """The rule count, rules no scenario tests, and tags naming no rule."""
    rules = parse_rules(feature_text)
    known_rule_ids = {rule["id"] for rule in rules}
    covered_rule_ids = set()
    unknown = []

    for scenario in scenario_rules(feature_text):
        for rule_id in scenario["rules"]:
            if rule_id in known_rule_ids:
                covered_rule_ids.add(rule_id)
            else:
                unknown.append({
                    "scenario": scenario["scenario"],
                    "rule": rule_id,
                })

    uncovered_rule_ids = [
        rule["id"] for rule in rules if rule["id"] not in covered_rule_ids
    ]
    return {
        "rules": len(rules),
        "uncovered": uncovered_rule_ids,
        "unknown": unknown,
    }


def coverage_refusal(coverage, feature):
    """Why `ace tdd` refuses to build feature, or None when nothing is missing."""
    lines = []
    uncovered = coverage["uncovered"]
    if uncovered:
        lines.append(
            f"{feature}: rules with no scenario: {', '.join(uncovered)}. "
            "Give each a scenario tagged @rule-<id> with one concrete example of it."
        )

    for item in coverage["unknown"]:
        lines.append(
            f"{feature}: scenario '{item['scenario']}' is tagged "
            f"@rule-{item['rule']}, but no [{item['rule']}] rule is stated."
        )

    if lines:
        lines.append("Build anyway with --allow-uncovered-rules.")
    return "\n".join(lines) if lines else None
