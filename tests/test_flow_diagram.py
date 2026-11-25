# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

def test_collapse_calls_drops_self_dunder_and_consecutive_repeat_calls():
    from acezero.utils.flow_diagram import collapse_calls

    events = [
        {"caller": "TDDCycleRunner", "callee": "PythonLanguagePod", "method": "run_red"},
        {"caller": "PythonLanguagePod", "callee": "PythonLanguagePod", "method": "_key"},
        {"caller": "PythonLanguagePod", "callee": "WorkerAgent", "method": "__init__"},
        {"caller": "PythonLanguagePod", "callee": "WorkerAgent", "method": "generate_test"},
        {"caller": "PythonLanguagePod", "callee": "WorkerAgent", "method": "generate_test"},
        {"caller": "TDDCycleRunner", "callee": "PythonLanguagePod", "method": "run_green"},
    ]

    assert collapse_calls(events=events) == [
        {"caller": "TDDCycleRunner", "callee": "PythonLanguagePod", "method": "run_red"},
        {"caller": "PythonLanguagePod", "callee": "WorkerAgent", "method": "generate_test"},
        {"caller": "TDDCycleRunner", "callee": "PythonLanguagePod", "method": "run_green"},
    ]


def test_collapse_calls_keeps_a_repeat_after_a_different_call():
    from acezero.utils.flow_diagram import collapse_calls

    events = [
        {"caller": "A", "callee": "B", "method": "f"},
        {"caller": "A", "callee": "C", "method": "g"},
        {"caller": "A", "callee": "B", "method": "f"},
    ]

    assert collapse_calls(events=events) == events


def test_collapse_calls_returns_an_empty_list_for_no_events():
    from acezero.utils.flow_diagram import collapse_calls

    assert collapse_calls(events=[]) == []


def test_render_sequence_lists_participants_and_calls_in_first_appearance_order():
    from acezero.utils.flow_diagram import render_sequence

    events = [
        {"caller": "TDDCycleRunner", "callee": "PythonLanguagePod", "method": "run_red"},
        {"caller": "PythonLanguagePod", "callee": "WorkerAgent", "method": "generate_test"},
        {"caller": "WorkerAgent", "callee": "LLM", "method": "generate"},
        {"caller": "PythonLanguagePod", "callee": "Sandbox", "method": "pulse"},
    ]

    assert render_sequence(events=events) == (
        "sequenceDiagram\n"
        "    participant TDDCycleRunner\n"
        "    participant PythonLanguagePod\n"
        "    participant WorkerAgent\n"
        "    participant LLM\n"
        "    participant Sandbox\n"
        "    TDDCycleRunner->>PythonLanguagePod: run_red()\n"
        "    PythonLanguagePod->>WorkerAgent: generate_test()\n"
        "    WorkerAgent->>LLM: generate()\n"
        "    PythonLanguagePod->>Sandbox: pulse()"
    )


def test_render_sequence_returns_an_empty_string_when_there_are_no_events():
    from acezero.utils.flow_diagram import render_sequence

    assert render_sequence(events=[]) == ""


def test_component_table_gives_each_class_module_and_role():
    from acezero.utils.flow_diagram import component_table

    components = [
        {
            "name": "TDDCycleRunner",
            "module": "acezero/agents/tdd_cycle_runner.py",
            "doc": "Runs one RED -> GREEN -> REFACTOR cycle.\n\nMore detail.",
        },
        {"name": "LLM", "module": "(stand-in)", "doc": None},
        {
            "name": "RedGuard",
            "module": "acezero/utils/red_guard.py",
            "doc": "  Checks RED's file | one new test  ",
        },
    ]

    assert component_table(components=components) == (
        "| Component | Module | Role |\n"
        "|-----------|--------|------|\n"
        "| TDDCycleRunner | `acezero/agents/tdd_cycle_runner.py` | Runs one RED -> GREEN -> REFACTOR cycle. |\n"
        "| LLM | `(stand-in)` |  |\n"
        "| RedGuard | `acezero/utils/red_guard.py` | Checks RED's file \\| one new test |"
    )


def test_component_table_with_no_components_returns_only_the_header():
    from acezero.utils.flow_diagram import component_table

    assert component_table(components=[]) == "| Component | Module | Role |\n|-----------|--------|------|"


def test_component_table_role_is_empty_for_a_blank_doc():
    from acezero.utils.flow_diagram import component_table

    assert component_table(components=[{"name": "A", "module": "a.py", "doc": "   "}]) == (
        "| Component | Module | Role |\n|-----------|--------|------|\n| A | `a.py` |  |"
    )


def test_component_table_role_is_the_first_line_of_an_indented_docstring():
    from acezero.utils.flow_diagram import component_table

    doc = "\n    Records calls.\n\n    More.\n    "

    assert component_table(components=[{"name": "A", "module": "a.py", "doc": doc}]) == (
        "| Component | Module | Role |\n|-----------|--------|------|\n| A | `a.py` | Records calls. |"
    )


def test_render_sequence_draws_events_as_given_without_collapsing():
    from acezero.utils.flow_diagram import render_sequence

    events = [
        {"caller": "A", "callee": "B", "method": "f"},
        {"caller": "A", "callee": "B", "method": "f"},
        {"caller": "B", "callee": "B", "method": "__init__"},
    ]

    assert render_sequence(events=events) == (
        "sequenceDiagram\n"
        "    participant A\n"
        "    participant B\n"
        "    A->>B: f()\n"
        "    A->>B: f()\n"
        "    B->>B: __init__()"
    )
