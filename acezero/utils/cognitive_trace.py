# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Cognitive trace: the block GREEN must write, ahead of its code, stating
the spec's requirements, the test's assertions, the gaps between them, the
curated rules it was given, the shapes it will produce and, when it was
shown any, how its change keeps each calling module working.

Spec: features/cognitive_trace.feature. Pure and stdlib only; the prompts,
the run_green check and the audit payload that use it live outside ACE's
sandbox. The parser checks structure and completeness, not truth.
"""

import re
import xml.etree.ElementTree as ET

TRACE_TAG = "cognitive_trace"
CODE_MARKERS = ("```", "<<<<<<< SEARCH")

# The sections in the format's order, each with the items it may hold.
SECTIONS = {
    "spec_requirements": ("requirement",),
    "test_assertions": ("assertion",),
    "gaps": ("gap",),
    "playbook_rules": ("rule",),
    "shapes": ("input", "returns", "edge_case"),
    "callers": ("caller",),
}
# Sections whose absence is not an error (part 3: callers).
_OPTIONAL = {"callers"}

# Items collected into a list, by tag, with the parse_trace key they go in.
_LIST_ITEMS = {
    "requirement": "spec_requirements",
    "assertion": "test_assertions",
    "gap": "gaps",
    "edge_case": "edge_cases",
}

FORBIDDEN_MARKUP_ERROR = "trace must not contain '<!'"
MALFORMED_PREFIX = "malformed trace: "

# The trace's own element names, never escaped as text (R10).
_TRACE_ELEMENTS = frozenset(
    {TRACE_TAG, *SECTIONS, *(item for items in SECTIONS.values() for item in items)}
)
_UNACKNOWLEDGED = re.compile(r"curated rule \S+ not acknowledged")
_OPEN_TAG = re.compile(rf"<{TRACE_TAG}(?=[\s>])[^>]*>")
_CLOSE_TAG = re.compile(rf"</{TRACE_TAG}\s*>")


def _empty_trace(errors):
    return {
        "spec_requirements": [],
        "requirement_rules": [],
        "test_assertions": [],
        "gaps": [],
        "playbook_rules": {},
        "inputs": {},
        "returns": None,
        "edge_cases": [],
        "callers": {},
        "errors": errors,
    }


def split_reply(reply):
    """Separate the trace block from the rest of the reply.

    On an error, trace is None and code_reply is the reply unchanged; only
    the first applicable error is reported, in the spec's order.
    """
    opening = _OPEN_TAG.search(reply)
    if opening is None:
        return _split_error(reply, "missing <cognitive_trace> block")
    closing = _CLOSE_TAG.search(reply, opening.end())
    if closing is None:
        return _split_error(reply, "unclosed <cognitive_trace> block")
    if _OPEN_TAG.search(reply, opening.end()):
        return _split_error(reply, "more than one <cognitive_trace> block")
    before = reply[: opening.start()]
    if any(marker in before for marker in CODE_MARKERS):
        return _split_error(reply, "code appears before <cognitive_trace>")
    return {
        "trace": reply[opening.start() : closing.end()],
        "code_reply": before + reply[closing.end() :],
        "errors": [],
    }


def _split_error(reply, error):
    return {"trace": None, "code_reply": reply, "errors": [error]}


def _text(element):
    return "".join(element.itertext()).strip()


def _escape_unpaired_tag(match, trace):
    """Preserve paired unknown tags; escape unknown tags without a counterpart."""
    closing, name = match.groups()
    if name in _TRACE_ELEMENTS:
        return match.group()
    if closing:
        counterpart = rf"<{re.escape(name)}(?=[\s/>])"
    else:
        counterpart = rf"</{re.escape(name)}(?=[\s>])"
    if re.search(counterpart, trace):
        return match.group()
    return "&lt;" + match.group()[1:]


def _escape_trace_text(trace):
    """Escape plain-text ampersands and less-than signs while preserving XML markup."""
    trace = re.sub(
        r"&(?![A-Za-z_:][A-Za-z0-9_.:-]*;|#[0-9]+;|#x[0-9A-Fa-f]+;)",
        "&amp;",
        trace,
    )
    trace = re.sub(
        r"<(/?)([A-Za-z][A-Za-z0-9_.:-]*)(?=[\s/>])[^>]*>",
        lambda match: _escape_unpaired_tag(match, trace),
        trace,
    )
    return re.sub(
        r"<(?!/?[A-Za-z][A-Za-z0-9_.:-]*(?=[\s/>]|$))",
        "&lt;",
        trace,
    )


def parse_trace(trace):
    """Parse a trace block into its fields and structural errors.

    Every key is always present. Structural errors come in document order,
    then "missing <section>" for each absent section in the format's order.
    A blank list item is an error and is not kept; a blank <returns> leaves
    returns None. A blank <rule> or <input> is an error but is kept under
    its id or name, which is what acknowledges it.
    """
    if "<!" in trace:
        return _empty_trace([FORBIDDEN_MARKUP_ERROR])
    trace = _escape_trace_text(trace)
    try:
        root = ET.fromstring(trace)
    except ET.ParseError as exc:
        return _empty_trace([f"{MALFORMED_PREFIX}{exc}"])

    parsed = _empty_trace([])
    errors = parsed["errors"]
    if root.tag != TRACE_TAG:
        errors.append(f"unexpected element <{root.tag}>")
        sections = []
    else:
        sections = list(root)

    order = list(SECTIONS)
    seen = set()
    latest = -1
    for section in sections:
        tag = section.tag
        if tag not in SECTIONS:
            errors.append(f"unexpected element <{tag}>")
            continue
        if tag in seen:
            errors.append(f"duplicate <{tag}>")
            continue
        seen.add(tag)
        position = order.index(tag)
        if position < latest:
            errors.append(f"<{tag}> out of order")
        latest = max(latest, position)
        _parse_section(section, parsed)

    errors.extend(f"missing <{tag}>" for tag in order if tag not in seen and tag not in _OPTIONAL)
    return parsed


def _parse_section(section, parsed):
    errors = parsed["errors"]
    allowed = SECTIONS[section.tag]
    returns_seen = False
    for item in section:
        tag = item.tag
        if tag not in allowed:
            errors.append(f"unexpected element <{tag}>")
            continue
        errors.extend(f"unexpected element <{child.tag}>" for child in item)
        text = _text(item)
        if not text:
            errors.append(f"empty <{tag}>")

        if tag in _LIST_ITEMS:
            if text:
                parsed[_LIST_ITEMS[tag]].append(text)
                if tag == "requirement":
                    _append_requirement_rule(item, parsed, errors)
        elif tag == "returns":
            if returns_seen:
                errors.append("duplicate <returns>")
            elif text:
                parsed["returns"] = text
            returns_seen = True
        elif tag == "rule":
            _keyed_item(item, "id", text, parsed["playbook_rules"], errors)
        elif tag == "caller":
            _keyed_item(item, "module", text, parsed["callers"], errors)
        else:
            _keyed_item(item, "name", text, parsed["inputs"], errors)


def _append_requirement_rule(item, parsed, errors):
    """Keep each nonblank requirement rule once, after trimming whitespace."""
    raw_rule_id = item.get("rule")
    if raw_rule_id is None:
        return
    rule_id = raw_rule_id.strip()
    if not rule_id:
        errors.append("<requirement> with empty rule")
        return
    if rule_id not in parsed["requirement_rules"]:
        parsed["requirement_rules"].append(rule_id)


def _keyed_item(item, attribute, text, kept, errors):
    """A <rule> by id, an <input> by name or a <caller> by module; the first
    of a duplicate is kept."""
    key = (item.get(attribute) or "").strip()
    if not key:
        errors.append(f"<{item.tag}> without {attribute}")
    elif key in kept:
        errors.append(f"duplicate {item.tag} {attribute} {key}")
    else:
        kept[key] = text


def _unparsed(parsed):
    """True when the trace was refused or did not parse, so it has no
    content whose completeness could be judged."""
    errors = parsed["errors"]
    return len(errors) == 1 and (
        errors[0] == FORBIDDEN_MARKUP_ERROR or errors[0].startswith(MALFORMED_PREFIX)
    )


def _append_spec_rule_errors(parsed, spec_rule_ids, errors):
    """Report missing spec rules in spec order and unknown rules in requirement order."""
    spec_rule_ids = tuple(spec_rule_ids)
    stated_rule_ids = set(parsed["requirement_rules"])

    for rule_id in spec_rule_ids:
        if rule_id not in stated_rule_ids:
            errors.append(f"spec rule {rule_id} not stated")

    known_spec_rule_ids = set(spec_rule_ids)
    for rule_id in parsed["requirement_rules"]:
        if rule_id not in known_spec_rule_ids:
            errors.append(f"unknown spec rule {rule_id}")


def validate_trace(parsed, *, curated_ids, callers=(), spec_rule_ids=()):
    """parsed's own errors, then the completeness rules in the spec's order.

    [] means the trace is accepted. A trace that was refused or did not
    parse gets only its parse error: completeness rules on an empty result
    would only repeat it.
    """
    errors = list(parsed["errors"])
    if _unparsed(parsed):
        return errors
    if not parsed["spec_requirements"]:
        errors.append("no spec requirements")
    if not parsed["test_assertions"]:
        errors.append("no test assertions")
    if not parsed["gaps"]:
        errors.append("no gaps stated")
    rules = parsed["playbook_rules"]
    errors.extend(
        f"curated rule {rule_id} not acknowledged"
        for rule_id in curated_ids
        if rule_id not in rules
    )
    curated = set(curated_ids)
    errors.extend(f"unknown rule {rule_id}" for rule_id in rules if rule_id not in curated)
    _append_spec_rule_errors(parsed, spec_rule_ids, errors)
    if parsed["returns"] is None:
        errors.append("no return shape")
    if not parsed["edge_cases"]:
        errors.append("no edge cases")
    acknowledged = parsed["callers"]
    errors.extend(f"caller {module} not acknowledged" for module in callers if module not in acknowledged)
    given = set(callers)  # the callers GREEN was shown
    errors.extend(f"unknown caller {module}" for module in acknowledged if module not in given)
    return errors


def check_reply(reply, *, curated_ids, callers=(), spec_rule_ids=()):
    """split_reply, then parse_trace and validate_trace when a trace was
    found. ok is True exactly when errors is []."""
    split = split_reply(reply)
    parsed = None if split["errors"] else parse_trace(split["trace"])
    found = split["errors"] or validate_trace(
        parsed, curated_ids=curated_ids, callers=callers, spec_rule_ids=spec_rule_ids,
    )
    # features/cognitive_trace.feature R11: an unacknowledged curated rule
    # is a warning, not a reason to reject the reply.
    warnings = [problem for problem in found if _UNACKNOWLEDGED.fullmatch(problem)]
    errors = [problem for problem in found if problem not in warnings]
    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "trace": parsed,
        "code_reply": split["code_reply"],
    }
