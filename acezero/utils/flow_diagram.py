# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Flow diagram: the calls a traced build made, drawn as a mermaid sequence
diagram, and the participating classes as a markdown table.

Spec: features/flow_diagram.feature. Pure and stdlib only; CallRecorder
(acezero/utils/flow_trace.py) records the events and generate_flow_doc.py
writes the architecture doc.
"""


def collapse_calls(events):
    """The events in order without self-calls, dunder calls, and a call
    equal to the one kept just before it."""
    visible_calls = []
    for call in events:
        method_name = call["method"]
        if call["caller"] == call["callee"]:
            continue
        if method_name.startswith("__") and method_name.endswith("__"):
            continue
        if not visible_calls or call != visible_calls[-1]:
            visible_calls.append(call)
    return visible_calls


def render_sequence(events):
    """A mermaid sequenceDiagram of the events as given ("" for none):
    participants by first appearance, then one arrow per event."""
    if not events:
        return ""

    participants = []
    for call in events:
        for name in (call["caller"], call["callee"]):
            if name not in participants:
                participants.append(name)

    lines = ["sequenceDiagram"]
    lines.extend(f"    participant {name}" for name in participants)
    lines.extend(
        f"    {call['caller']}->>{call['callee']}: {call['method']}()"
        for call in events
    )
    return "\n".join(lines)


def component_table(components):
    """A markdown table of each component's name, module and role (its
    doc's first line, with "|" escaped)."""
    lines = [
        "| Component | Module | Role |",
        "|-----------|--------|------|",
    ]
    for component in components:
        doc_lines = (component["doc"] or "").strip().splitlines()
        role = doc_lines[0].strip() if doc_lines else ""
        role = role.replace("|", "\\|")
        lines.append(f"| {component['name']} | `{component['module']}` | {role} |")
    return "\n".join(lines)
