# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""The integration-repair loop in ModuleTDDBuilder.build_module.

Functions are built in isolation from the integration tests, so build_module
runs the tests then repairs the whole module against any failures. The LLM,
the per-function build, and the sandbox run are all faked here.
"""
from types import SimpleNamespace
from unittest.mock import patch

from acezero.audit.schemas import AuditEventType
from acezero.contracts.module_architect import FunctionSpec, IntegrationTest, ModuleContract
from acezero.contracts.module_tdd_builder import (
    FunctionBuildResult,
    ModuleTDDBuilder,
    _redeclared_upstream,
    _upstream_symbols,
    dep_import_lines,
    upstream_method_cheat_sheet,
)


def _contract() -> ModuleContract:
    return ModuleContract(
        id="m1", name="counter", description="d", shared_state="_n = 0",
        functions=[FunctionSpec("bump", "() -> int", "increment")],
        integration_tests=[IntegrationTest("bumps", "_n = 0", ["bump()"], "_n == 1")],
        complexity=1,
    )


def _builder(**kw):
    b = ModuleTDDBuilder(llm_client=SimpleNamespace(model="x"), **kw)
    # every function "builds" fine
    b._build_function = lambda **_: FunctionBuildResult(
        function_name="bump", code="def bump():\n    global _n\n    _n += 1\n    return _n\n",
        tdd_cycles=1, success=True,
    )
    return b


def test_no_repair_when_integration_tests_pass_first_time():
    b = _builder()
    with patch.object(b, "_run_integration_tests", return_value=({"bumps": True}, [])) as run, \
         patch.object(b, "_repair_module") as repair:
        result = b.build_module(_contract())
    assert result.success is True
    assert run.call_count == 1
    repair.assert_not_called()


def test_repair_loop_fixes_a_failing_module():
    b = _builder(max_repair_attempts=2)
    runs = [
        ({"bumps": False}, ["bumps: assertion failed"]),   # first run: fail
        ({"bumps": True}, []),                              # after repair: pass
    ]
    with patch.object(b, "_run_integration_tests", side_effect=runs), \
         patch.object(b, "_repair_module", return_value="def bump():\n    return 1\n") as repair:
        result = b.build_module(_contract())
    assert result.success is True
    repair.assert_called_once()
    assert "assertion failed" in repair.call_args[0][2][0]


def test_repair_loop_gives_up_after_max_attempts():
    b = _builder(max_repair_attempts=2)
    with patch.object(b, "_run_integration_tests",
                      return_value=({"bumps": False}, ["still broken"])), \
         patch.object(b, "_repair_module", side_effect=["v2\n", "v3\n"]) as repair:
        result = b.build_module(_contract())
    assert result.success is False
    assert repair.call_count == 2   # bounded


def test_validate_function_accepts_exception_classes():
    b = ModuleTDDBuilder(llm_client=SimpleNamespace(model="x"))
    spec = FunctionSpec("CircularDependencyError", "(Exception)", "raised on a cycle")
    assert b._validate_function("class CircularDependencyError(Exception):\n    pass\n", spec) is None
    assert b._validate_function("def register(): pass\n", spec) is not None  # neither def nor class of that name


# Issue #58: a dotted func.name (e.g. "Observation.is_success") names a
# METHOD of an already-defined class. `def Observation.is_success(...):` is
# not valid Python and can never appear in real code, so the old
# `f"def {func.name}" not in code` check was guaranteed to fail forever. The
# valid form is a plain `def is_success(...)` attached with
# `Observation.is_success = is_success`.

def test_validate_function_accepts_dotted_method_spec_with_monkeypatch():
    b = ModuleTDDBuilder(llm_client=SimpleNamespace(model="x"))
    spec = FunctionSpec("Observation.is_success", "(self) -> bool", "true iff evaluated cleanly")
    code = (
        "def is_success(self) -> bool:\n"
        "    return self.error is None and self.fail_class == 'ok'\n"
        "\n"
        "Observation.is_success = is_success\n"
    )
    assert b._validate_function(code, spec) is None


def test_validate_function_rejects_dotted_method_spec_missing_attachment():
    b = ModuleTDDBuilder(llm_client=SimpleNamespace(model="x"))
    spec = FunctionSpec("Observation.is_success", "(self) -> bool", "true iff evaluated cleanly")
    code = "def is_success(self) -> bool:\n    return True\n"  # never attached to Observation
    error = b._validate_function(code, spec)
    assert error is not None and "Observation.is_success" in error


def test_validate_function_rejects_the_literal_impossible_dotted_def():
    # The exact failure mode from issue #58: an LLM that (wrongly) tried to
    # write `def Observation.is_success(...)` literally can't even compile.
    b = ModuleTDDBuilder(llm_client=SimpleNamespace(model="x"))
    spec = FunctionSpec("Observation.is_success", "(self) -> bool", "d")
    code = "def Observation.is_success(self) -> bool:\n    return True\n"
    error = b._validate_function(code, spec)
    assert error is not None and "Syntax error" in error


def test_extract_function_code_finds_dotted_method_via_fallback_line_walk():
    b = ModuleTDDBuilder(llm_client=SimpleNamespace(model="x"))
    # No code fences, so _extract_function_code falls back to line-walking.
    response = (
        "Here you go:\n"
        "def is_success(self) -> bool:\n"
        "    return self.error is None and self.fail_class == 'ok'\n"
        "\n"
        "Observation.is_success = is_success\n"
    )
    code = b._extract_function_code(response, "Observation.is_success")
    assert "def is_success" in code
    assert "Observation.is_success = is_success" in code


def test_build_function_prompt_for_dotted_spec_never_shows_invalid_syntax():
    calls = []

    class FakeLLM:
        model = "fake"

        def generate(self, prompt):
            calls.append(prompt)
            return {
                "content": (
                    "def is_success(self) -> bool:\n"
                    "    return self.error is None and self.fail_class == 'ok'\n"
                    "\n"
                    "Observation.is_success = is_success\n"
                ),
                "actual_model": "fake",
                "provider": "fake",
            }

    b = ModuleTDDBuilder(llm_client=FakeLLM())
    spec = FunctionSpec("Observation.is_success", "(self) -> bool", "true iff evaluated cleanly")
    result = b._build_function(
        spec, shared_state="", hints=[], existing_code="class Observation:\n    pass\n"
    )

    assert result.success is True
    assert "Observation.is_success = is_success" in result.code
    # The rules text may warn against the invalid form by name, but the
    # rendered code template must never show it as something to emit.
    assert "def Observation.is_success(self) -> bool:" not in calls[0]
    assert "def is_success(self) -> bool:" in calls[0]


def test_dep_import_lines_lists_public_symbols_grouped_by_module():
    deps = {
        "dag_graph": "def add_edge(a, b): pass\ndef _private(): pass\nclass Node: pass\n",
        "manifest_io": "def load(): pass\n",
    }
    assert dep_import_lines(deps) == [
        "from dag_graph import Node, add_edge",
        "from manifest_io import load",
    ]


def test_upstream_method_cheat_sheet_lists_methods_with_real_signatures():
    # The exact real-world failure from #73: a dependent module imported
    # `attach`/`children_of` as free functions -- they're real methods on
    # DiscoveryTree, not top-level symbols at all.
    deps = {
        "discovery_tree": (
            "class DiscoveryTree:\n"
            "    def attach(self, parent_id: str, node) -> DiscoveryTree:\n"
            "        pass\n"
            "    def children_of(self, node_id: str) -> list:\n"
            "        pass\n"
        ),
    }
    assert upstream_method_cheat_sheet(deps) == [
        "DiscoveryTree.attach(parent_id: str, node) -> DiscoveryTree",
        "DiscoveryTree.children_of(node_id: str) -> list",
    ]


def test_upstream_method_cheat_sheet_formats_properties_without_parens():
    deps = {"discovery_tree": "class Node:\n    @property\n    def is_root(self) -> bool:\n        pass\n"}
    assert upstream_method_cheat_sheet(deps) == [
        "Node.is_root -> bool (property, access without parens)",
    ]


def test_upstream_method_cheat_sheet_strips_self_with_no_other_args():
    deps = {"m": "class Widget:\n    def reset(self) -> None:\n        pass\n"}
    assert upstream_method_cheat_sheet(deps) == ["Widget.reset() -> None"]


def test_upstream_method_cheat_sheet_excludes_private_and_dunder_methods():
    deps = {
        "m": (
            "class Widget:\n"
            "    def __init__(self, x: int) -> None:\n"
            "        pass\n"
            "    def _helper(self) -> None:\n"
            "        pass\n"
            "    def public(self) -> None:\n"
            "        pass\n"
        ),
    }
    assert upstream_method_cheat_sheet(deps) == ["Widget.public() -> None"]


def test_upstream_method_cheat_sheet_covers_multiple_classes_and_modules():
    deps = {
        "a_mod": "class A:\n    def foo(self) -> None:\n        pass\n",
        "b_mod": "class B:\n    def bar(self) -> None:\n        pass\n",
    }
    assert upstream_method_cheat_sheet(deps) == [
        "A.foo() -> None",
        "B.bar() -> None",
    ]


def test_upstream_method_cheat_sheet_empty_for_class_with_no_public_methods():
    deps = {"m": "class Empty:\n    def _private(self) -> None:\n        pass\n"}
    assert upstream_method_cheat_sheet(deps) == []


def test_upstream_method_cheat_sheet_empty_for_no_deps():
    assert upstream_method_cheat_sheet(None) == []
    assert upstream_method_cheat_sheet({}) == []


def test_build_function_prompt_includes_dependency_method_cheat_sheet():
    calls = []

    class FakeLLM:
        model = "fake"

        def generate(self, prompt):
            calls.append(prompt)
            return {"content": "def bump():\n    return 1\n", "actual_model": "fake", "provider": "fake"}

    b = ModuleTDDBuilder(llm_client=FakeLLM())
    spec = FunctionSpec("bump", "() -> int", "increment")
    b._build_function(
        spec, shared_state="", hints=[], existing_code="",
        dep_import_lines=["from discovery_tree import DiscoveryTree"],
        dep_method_lines=["DiscoveryTree.attach(parent_id: str, node) -> DiscoveryTree"],
    )
    assert "DiscoveryTree.attach(parent_id: str, node) -> DiscoveryTree" in calls[0]
    assert "never import a method name as if it were a free function" in calls[0]


def test_build_function_prompt_omits_method_cheat_sheet_when_dependency_has_no_methods():
    calls = []

    class FakeLLM:
        model = "fake"

        def generate(self, prompt):
            calls.append(prompt)
            return {"content": "def bump():\n    return 1\n", "actual_model": "fake", "provider": "fake"}

    b = ModuleTDDBuilder(llm_client=FakeLLM())
    spec = FunctionSpec("bump", "() -> int", "increment")
    b._build_function(
        spec, shared_state="", hints=[], existing_code="",
        dep_import_lines=["from manifest_io import load"],
        dep_method_lines=[],
    )
    assert "own methods" not in calls[0]


def test_redeclared_upstream_flags_a_local_shadow_of_a_dependency_symbol():
    upstream = _upstream_symbols({"dag_graph": "def add_edge(a, b): pass\n"})
    msgs = _redeclared_upstream("def add_edge(a, b):\n    return 1\n", upstream)
    assert len(msgs) == 1
    assert "add_edge" in msgs[0] and "dag_graph" in msgs[0]


def test_redeclared_upstream_clean_when_the_module_imports_instead():
    upstream = _upstream_symbols({"dag_graph": "def add_edge(a, b): pass\n"})
    code = "from dag_graph import add_edge\n\ndef register(x):\n    add_edge(x, x)\n"
    assert _redeclared_upstream(code, upstream) == []


def test_redeclared_upstream_catches_a_def_guarded_by_try_except():
    # the exact shape Haiku produced: a "fallback" duplicate under ImportError
    upstream = _upstream_symbols({"dag_graph": "def add_edge(a, b): pass\n"})
    code = (
        "try:\n"
        "    from graph import add_edge\n"
        "except ImportError:\n"
        "    def add_edge(a, b):\n"
        "        pass\n"
    )
    msgs = _redeclared_upstream(code, upstream)
    assert len(msgs) == 1 and "dag_graph" in msgs[0]


def test_redeclared_upstream_ignores_a_method_named_like_an_upstream_symbol():
    upstream = _upstream_symbols({"dag_graph": "def add_edge(a, b): pass\n"})
    code = "class Graph:\n    def add_edge(self, a, b):\n        pass\n"
    assert _redeclared_upstream(code, upstream) == []


def test_locally_redefined_dependency_triggers_a_repair_pass():
    b = _builder(max_repair_attempts=1)
    # the isolated per-function build hands back code that reimplements an
    # upstream symbol (add_edge) — exactly the Haiku failure mode from #28.
    b._build_function = lambda **_: FunctionBuildResult(
        function_name="bump",
        code="def add_edge(a, b):\n    return None\n\ndef bump():\n    return 1\n",
        tdd_cycles=1, success=True,
    )
    dep = {"dag_graph": "def add_edge(a, b):\n    pass\n"}
    fixed = "from dag_graph import add_edge\n\ndef bump():\n    return 1\n"
    with patch("acezero.contracts.module_tdd_builder.validate_module", return_value=(True, [])), \
         patch.object(b, "_repair_module", return_value=fixed) as repair:
        result = b.build_module(_contract(), dep_modules=dep)
    repair.assert_called_once()
    # the repair prompt was told which symbol was wrongly duplicated
    assert any("add_edge" in f for f in repair.call_args[0][2])
    assert result.success is True


def test_repair_loop_stops_if_repair_returns_unchanged_code():
    b = _builder(max_repair_attempts=3)
    with patch.object(b, "_run_integration_tests",
                      return_value=({"bumps": False}, ["broken"])), \
         patch.object(b, "_repair_module",
                      side_effect=lambda contract, code, failures, **kw: code) as repair:
        result = b.build_module(_contract())
    assert result.success is False
    # repair returned the same module -> loop breaks, no 2nd call
    assert repair.call_count == 1


# ---------------------------------------------------------------------------
# Repair-ceiling escalation (#40)
# ---------------------------------------------------------------------------

class _FakeAudit:
    def __init__(self):
        self.events = []

    def emit_simple(self, **kw):
        self.events.append(kw)


def test_escalation_configured_and_succeeds_reruns_once_more_and_reports_success():
    escalation_llm = SimpleNamespace(model="strong")
    audit = _FakeAudit()
    b = _builder(
        max_repair_attempts=2, escalation_llm_client=escalation_llm,
        escalation_model_id="strong-model", audit_client=audit,
    )
    runs = [
        ({"bumps": False}, ["still broken"]),
        ({"bumps": False}, ["still broken"]),
        ({"bumps": False}, ["still broken"]),
        ({"bumps": True}, []),
    ]
    with patch.object(b, "_run_integration_tests", side_effect=runs), \
         patch.object(b, "_repair_module", side_effect=["v2\n", "v3\n", "v4-fixed\n"]) as repair:
        result = b.build_module(_contract())
    assert repair.call_count == 3   # 2 normal repairs (ceiling) + 1 escalation
    assert repair.call_args_list[2].kwargs["llm_client"] is escalation_llm
    assert result.success is True
    escalation_events = [e for e in audit.events if e["event_type"] == AuditEventType.ESCALATION_TRIGGERED]
    assert len(escalation_events) == 1
    assert escalation_events[0]["actor_id"] == "strong-model"
    assert escalation_events[0]["payload"]["success"] is True


def test_escalation_configured_and_still_fails_reports_failure():
    escalation_llm = SimpleNamespace(model="strong")
    audit = _FakeAudit()
    b = _builder(
        max_repair_attempts=1, escalation_llm_client=escalation_llm,
        escalation_model_id="strong-model", audit_client=audit,
    )
    runs = [
        ({"bumps": False}, ["still broken"]),
        ({"bumps": False}, ["still broken"]),
        ({"bumps": False}, ["still broken"]),
    ]
    with patch.object(b, "_run_integration_tests", side_effect=runs), \
         patch.object(b, "_repair_module", side_effect=["v2\n", "v3-escalated\n"]) as repair:
        result = b.build_module(_contract())
    assert repair.call_count == 2
    assert result.success is False
    escalation_events = [e for e in audit.events if e["event_type"] == AuditEventType.ESCALATION_TRIGGERED]
    assert len(escalation_events) == 1
    assert escalation_events[0]["payload"]["success"] is False


def test_no_escalation_client_means_no_escalation_attempt_or_event():
    audit = _FakeAudit()
    b = _builder(max_repair_attempts=2, audit_client=audit)  # no escalation_llm_client
    with patch.object(b, "_run_integration_tests",
                      return_value=({"bumps": False}, ["still broken"])), \
         patch.object(b, "_repair_module", side_effect=["v2\n", "v3\n"]) as repair:
        result = b.build_module(_contract())
    assert repair.call_count == 2   # unchanged from today's behavior
    assert result.success is False
    assert not any(e["event_type"] == AuditEventType.ESCALATION_TRIGGERED for e in audit.events)


def test_max_repair_attempts_zero_escalation_fires_as_sole_attempt():
    escalation_llm = SimpleNamespace(model="strong")
    audit = _FakeAudit()
    b = _builder(
        max_repair_attempts=0, escalation_llm_client=escalation_llm,
        escalation_model_id="strong-model", audit_client=audit,
    )
    runs = [
        ({"bumps": False}, ["still broken"]),
        ({"bumps": True}, []),
    ]
    with patch.object(b, "_run_integration_tests", side_effect=runs), \
         patch.object(b, "_repair_module", return_value="fixed\n") as repair:
        result = b.build_module(_contract())
    repair.assert_called_once()
    assert repair.call_args.kwargs["llm_client"] is escalation_llm
    assert result.success is True


def test_repair_llm_client_is_used_by_the_real_repair_module_body_not_main_llm():
    def _fail_llm(*_a, **_k):
        raise AssertionError("main llm_client must not be used for repair")

    main_llm = SimpleNamespace(model="main", generate=_fail_llm)
    repair_llm = SimpleNamespace(
        model="repair",
        generate=lambda p, **k: {
            "content": "def bump():\n    global _n\n    _n = 1\n    return _n\n"
        },
    )
    b = ModuleTDDBuilder(llm_client=main_llm, repair_llm_client=repair_llm, max_repair_attempts=1)
    b._build_function = lambda **_: FunctionBuildResult(
        function_name="bump",
        code="def bump():\n    global _n\n    _n += 1\n    return _n\n",
        tdd_cycles=1, success=True,
    )
    with patch.object(b, "_run_integration_tests",
                       side_effect=[
                           ({"bumps": False}, ["bumps: assertion failed"]),
                           ({"bumps": True}, []),
                       ]):
        result = b.build_module(_contract())
    assert result.success is True


# ---------------------------------------------------------------------------
# LEARN pass (#33)
# ---------------------------------------------------------------------------

class _FakeReflector:
    def reflect(self, task, gen, env):
        self.task, self.gen, self.env = task, gen, env
        return "reflection"


class _FakeCurator:
    def __init__(self):
        self.applied = []

    def curate(self, reflector_output, playbook_id, task_context=None):
        self.task_context = task_context
        return SimpleNamespace(
            delta_bullets=[SimpleNamespace(section="strategies_and_hard_rules")]
        )

    def apply_updates(self, playbook_id, output):
        self.applied.append((playbook_id, output))


def _learning_builder(**kw):
    b = _builder(**kw)
    b._reflector, b._curator = _FakeReflector(), _FakeCurator()
    b._playbook_id = "proj_pb"
    return b


def test_learn_pass_writes_bullets_and_populates_the_result():
    b = _learning_builder()
    with patch.object(b, "_run_integration_tests", return_value=({"bumps": True}, [])):
        result = b.build_module(_contract())
    assert len(result.learned_bullets) == 1
    assert b._curator.applied and b._curator.applied[0][0] == "proj_pb"
    assert b._reflector.env.result == "SUCCESS"


def test_learn_pass_carries_the_failure_signal():
    b = _learning_builder(max_repair_attempts=0)
    with patch.object(b, "_run_integration_tests",
                      return_value=({"bumps": False}, ["bumps: boom"])):
        b.build_module(_contract())
    assert b._reflector.env.result == "FAILED"
    assert "boom" in b._reflector.env.actual


def test_no_learn_pass_without_reflector_or_playbook():
    b = _builder()  # no reflector / curator / playbook_id
    with patch.object(b, "_run_integration_tests", return_value=({"bumps": True}, [])):
        result = b.build_module(_contract())
    assert result.learned_bullets == []


def test_learn_pass_never_fails_the_build():
    b = _learning_builder()
    b._reflector.reflect = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("reflect boom"))
    with patch.object(b, "_run_integration_tests", return_value=({"bumps": True}, [])):
        result = b.build_module(_contract())
    assert result.success is True
    assert result.learned_bullets == []


class _FakeLearnGate:
    """LearnGate double: rejects every proposal (curator_mode "dream")."""

    def __init__(self):
        self.calls = []

    def apply(self, curator_output):
        self.calls.append(curator_output)
        return SimpleNamespace(applied_ids=(), accepted=[], rejection_reasons=("breaks t::x",))


def test_learn_pass_routes_through_learn_gate_when_set():
    b = _learning_builder()
    b._learn_gate = _FakeLearnGate()
    with patch.object(b, "_run_integration_tests", return_value=({"bumps": True}, [])):
        result = b.build_module(_contract())
    assert len(b._learn_gate.calls) == 1
    assert b._curator.applied == []  # apply_updates bypassed
    assert result.learned_bullets == []  # only gate-accepted bullets are reported


def test_prior_lessons_reach_the_function_build_prompt():
    prompts: list[str] = []
    llm = SimpleNamespace(
        model="x",
        generate=lambda p, **k: prompts.append(p)
        or {"content": "def bump():\n    return 1\n", "actual_model": "x", "provider": "y"},
    )
    b = ModuleTDDBuilder(
        llm_client=llm,
        playbook_manager=SimpleNamespace(
            get_section_bullets=lambda pid, s: [
                SimpleNamespace(content="always foo the bar first")
            ]
        ),
        playbook_id="proj_pb",
    )
    assert b._prior_lessons() == ["always foo the bar first"]
    b._build_function(
        FunctionSpec("bump", "() -> int", "d"), "_n = 0", [], "",
        prior_lessons=["always foo the bar first"],
    )
    assert any("always foo the bar first" in p for p in prompts)


def test_undefined_argparse_name_triggers_repair_with_module_check_finding():
    b = _builder(max_repair_attempts=1)
    b._build_function = lambda **_: FunctionBuildResult(
        function_name="bump",
        code="def bump():\n    return argparse.Namespace()\n",
        tdd_cycles=1,
        success=True,
    )
    repaired = "import argparse\n\n\ndef bump():\n    return argparse.Namespace()\n"

    with patch(
        "acezero.contracts.module_tdd_builder.validate_module",
        return_value=(True, []),
    ), patch.object(b, "_repair_module", return_value=repaired) as repair:
        result = b.build_module(_contract())

    repair.assert_called_once()
    assert any(
        "undefined name 'argparse'" in failure
        for failure in repair.call_args[0][2]
    )
    assert result.success is True


def test_entry_module_without_main_block_is_repaired_but_non_entry_is_not():
    code = "def bump():\n    return 1\n"
    repaired = (
        "def bump():\n"
        "    return 1\n"
        "\n"
        "\n"
        "if __name__ == \"__main__\":\n"
        "    raise SystemExit(bump())"
    )

    entry_builder = _builder(max_repair_attempts=1)
    entry_builder._build_function = lambda **_: FunctionBuildResult(
        function_name="bump", code=code, tdd_cycles=1, success=True,
    )
    with patch(
        "acezero.contracts.module_tdd_builder.validate_module",
        return_value=(True, []),
    ), patch.object(entry_builder, "_repair_module", return_value=repaired) as repair:
        entry_result = entry_builder.build_module(_contract(), entry=True)

    repair.assert_called_once()
    assert any(
        'no if __name__ == "__main__": block' in failure
        for failure in repair.call_args[0][2]
    )
    assert entry_result.success is True

    non_entry_builder = _builder(max_repair_attempts=1)
    non_entry_builder._build_function = lambda **_: FunctionBuildResult(
        function_name="bump", code=code, tdd_cycles=1, success=True,
    )
    with patch(
        "acezero.contracts.module_tdd_builder.validate_module",
        return_value=(True, []),
    ), patch.object(non_entry_builder, "_repair_module") as non_entry_repair:
        non_entry_result = non_entry_builder.build_module(_contract())

    non_entry_repair.assert_not_called()
    assert non_entry_result.success is True


def test_clean_default_bump_build_succeeds_without_repair():
    b = _builder(max_repair_attempts=1)
    with patch(
        "acezero.contracts.module_tdd_builder.validate_module",
        return_value=(True, []),
    ), patch.object(b, "_repair_module") as repair:
        result = b.build_module(_contract())

    repair.assert_not_called()
    assert result.success is True
