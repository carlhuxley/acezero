# Built via:
#   ace tdd --feature features/flow_diagram.feature \
#           --impl acezero/utils/flow_diagram.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# Renders the calls a build really makes, recorded from a run, as a mermaid
# sequence diagram and a component table. An architecture doc built from
# them shows the real flow instead of an LLM's account of it: accurate by
# construction, no LLM tokens, and the diagram changes only when the flow
# does. The run is one small build with ACE's real classes and a canned
# model and sandbox; the recorder notes which class calls which method on
# another class (sys.setprofile).
#
# 1. Pure functions (acezero/utils/flow_diagram.py, stdlib only)
#    An event is a dict {"caller": str, "callee": str, "method": str}: one
#    call, by class name, in the order it happened.
#    collapse_calls(events) -> list[dict]
#      events in order without: a call whose caller and callee are the same
#      class; a call to a dunder method (name starts and ends with "__");
#      and a call equal to the one kept just before it (a repeat, e.g. a
#      loop). The dicts kept are the ones given.
#    render_sequence(events) -> str
#      "" when events is []. Otherwise the lines, joined with "\n":
#        "sequenceDiagram"
#        "    participant <name>"   one per class, in order of first
#                                   appearance (an event's caller before its
#                                   callee)
#        "    <caller>->><callee>: <method>()"   one per event, in order
#    component_table(components) -> str
#      components is a list of {"name": str, "module": str, "doc": str |
#      None}. The lines, joined with "\n":
#        "| Component | Module | Role |"
#        "|-----------|--------|------|"
#        "| <name> | `<module>` | <role> |"   one per component, in order
#      where role is the first line of doc with surrounding spaces removed,
#      "" when doc is None or empty, and every "|" in it written "\|".
#
# Hand-written after the build (glue). The recorder uses sys, which ACE's
# import filter blocks, and the run needs the factory, the pod and the
# playbook manager, which ACE's sandbox cannot import.
#   - acezero/utils/flow_trace.py, CallRecorder: a context manager that sets
#     sys.setprofile and, on each "call" event, records {caller, callee,
#     method} when the called frame's self (or cls) is an instance of a
#     class defined in a src.* module, or of a stand-in named in its
#     `aliases` ({FakeLLM: "LLM", FakeSandbox: "Sandbox"}); caller is the
#     nearest calling frame whose self is such a class. It restores the
#     previous profile function on exit.
#   - Tests, by hand: the recorder on two toy classes.
#
# Not here:
# - Other entry points' flows (`ace project`, polyglot, MCP): the same
#   recorder can trace them later.
# - Sequence boxes (loop/alt) and phase notes: the calls themselves carry
#   the phase names (run_red, run_green, run_refactor).
#
# Testing strategy:
# - tests/test_flow_diagram.py holds every scenario here and imports only
#   acezero.utils.flow_diagram, with one plain from-import. It never imports
#   sys or the agents.
# - Call the functions with keyword arguments named exactly as above.
# - Assert exact strings and exact lists.
#
# Import as:
#   from acezero.utils.flow_diagram import collapse_calls, component_table, render_sequence

Feature: The architecture diagram is traced from a real run
  As ACE
  I want the build flow drawn from the calls a run actually makes
  So that the diagram is right without paying a model to guess it

  Scenario: Self-calls, dunder calls and repeats are dropped
    When collapse_calls is called with events=[{"caller": "TDDCycleRunner", "callee": "PythonLanguagePod", "method": "run_red"}, {"caller": "PythonLanguagePod", "callee": "PythonLanguagePod", "method": "_key"}, {"caller": "PythonLanguagePod", "callee": "WorkerAgent", "method": "__init__"}, {"caller": "PythonLanguagePod", "callee": "WorkerAgent", "method": "generate_test"}, {"caller": "PythonLanguagePod", "callee": "WorkerAgent", "method": "generate_test"}, {"caller": "TDDCycleRunner", "callee": "PythonLanguagePod", "method": "run_green"}]
    Then the result is [{"caller": "TDDCycleRunner", "callee": "PythonLanguagePod", "method": "run_red"}, {"caller": "PythonLanguagePod", "callee": "WorkerAgent", "method": "generate_test"}, {"caller": "TDDCycleRunner", "callee": "PythonLanguagePod", "method": "run_green"}]

  Scenario: Only a repeat of the call just before is dropped
    When collapse_calls is called with events=[{"caller": "A", "callee": "B", "method": "f"}, {"caller": "A", "callee": "C", "method": "g"}, {"caller": "A", "callee": "B", "method": "f"}]
    Then the result is the same three events

  Scenario: No events collapse to none
    When collapse_calls is called with events=[]
    Then the result is []

  Scenario: The sequence diagram lists participants by first appearance
    When render_sequence is called with events=[{"caller": "TDDCycleRunner", "callee": "PythonLanguagePod", "method": "run_red"}, {"caller": "PythonLanguagePod", "callee": "WorkerAgent", "method": "generate_test"}, {"caller": "WorkerAgent", "callee": "LLM", "method": "generate"}, {"caller": "PythonLanguagePod", "callee": "Sandbox", "method": "pulse"}]
    Then the result is "sequenceDiagram\n    participant TDDCycleRunner\n    participant PythonLanguagePod\n    participant WorkerAgent\n    participant LLM\n    participant Sandbox\n    TDDCycleRunner->>PythonLanguagePod: run_red()\n    PythonLanguagePod->>WorkerAgent: generate_test()\n    WorkerAgent->>LLM: generate()\n    PythonLanguagePod->>Sandbox: pulse()"

  Scenario: No events render no diagram
    When render_sequence is called with events=[]
    Then the result is ""

  Scenario: The component table gives each class's module and role
    When component_table is called with components=[{"name": "TDDCycleRunner", "module": "acezero/agents/tdd_cycle_runner.py", "doc": "Runs one RED -> GREEN -> REFACTOR cycle.\n\nMore detail."}, {"name": "LLM", "module": "(stand-in)", "doc": None}, {"name": "RedGuard", "module": "acezero/utils/red_guard.py", "doc": "  Checks RED's file | one new test  "}]
    Then the result is "| Component | Module | Role |\n|-----------|--------|------|\n| TDDCycleRunner | `acezero/agents/tdd_cycle_runner.py` | Runs one RED -> GREEN -> REFACTOR cycle. |\n| LLM | `(stand-in)` |  |\n| RedGuard | `acezero/utils/red_guard.py` | Checks RED's file \| one new test |"

  Scenario: An empty component list gives just the header
    When component_table is called with components=[]
    Then the result is "| Component | Module | Role |\n|-----------|--------|------|"
