# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Caller glue (features/cognitive_trace.feature part 3, "Hand-written
after the build"): the callers collaborator_context renders reach every
cycle's PodSpec; GREEN's trace must acknowledge them; REFACTOR sees the
callers block; and the guard runs the callers' tests.

Hand-written: ACE's sandbox cannot import the factory, WorkerAgent or the
pod. Scripted LLM client and fake sandboxes; no live LLM or podman.
"""
from pathlib import Path
from unittest.mock import MagicMock

from acezero.agents.iterative_tdd_runner import IterativeTDDRunner
from acezero.agents.language_pod import PhaseResult, PodSpec
from acezero.agents.python_language_pod import PythonLanguagePod
from acezero.agents.worker_agent import WorkerAgent
from acezero.cli.factory import TDDRunHandle

_EXISTING = "def charge(amount):\n    return 0\n"
_CODE = "def charge(amount):\n    return amount"
_FENCE = f"```python\n{_CODE}\n```\n"


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def _trace(callers=()):
    entries = "".join(f'    <caller module="{module}">calls charge(n); kept</caller>\n' for module in callers)
    section = f"  <callers>\n{entries}  </callers>\n" if callers else ""
    return (
        "<cognitive_trace>\n"
        "  <spec_requirements><requirement>charge returns the amount</requirement></spec_requirements>\n"
        "  <test_assertions><assertion>charge(5) == 5</assertion></test_assertions>\n"
        "  <gaps><gap>none: the test asserts every requirement</gap></gaps>\n"
        "  <playbook_rules>\n  </playbook_rules>\n"
        "  <shapes>\n"
        '    <input name="amount">an int</input>\n'
        "    <returns>an int</returns>\n"
        "    <edge_case>zero</edge_case>\n"
        "  </shapes>\n"
        f"{section}"
        "</cognitive_trace>"
    )


class ScriptedClient:
    """Replies with `replies` in turn and records every prompt."""

    def __init__(self, *replies):
        self._replies = list(replies)
        self.prompts: list[str] = []

    def generate(self, prompt, temperature=0.0):
        self.prompts.append(prompt)
        return {"content": self._replies.pop(0), "prompt_tokens": 1, "completion_tokens": 1}


# -- collaborator_context records the callers it rendered ----------------------


def _handle(root: Path) -> TDDRunHandle:
    return TDDRunHandle(
        runner=MagicMock(), orchestrator=MagicMock(), test_dir=root / "tests",
        src_dir=root / "src", project_root=root, package_layout=True,
    )


def test_collaborator_context_records_the_callers_it_rendered(tmp_path):
    _write(tmp_path, "acezero/__init__.py", "")
    svc = _write(tmp_path, "src/svc.py", _EXISTING)
    _write(tmp_path, "src/api.py", "from src.svc import charge\n\n\ndef pay(n):\n    return charge(n)\n")
    handle = _handle(tmp_path)

    handle.collaborator_context("", svc)

    assert handle.caller_modules == ["src/api.py"]


def test_a_caller_the_budget_left_out_is_not_recorded(tmp_path, monkeypatch):
    import acezero.cli.factory as factory

    _write(tmp_path, "acezero/__init__.py", "")
    svc = _write(tmp_path, "src/svc.py", _EXISTING)
    _write(tmp_path, "src/api.py", "from src.svc import charge\n\n\ndef pay(n):\n    return charge(n)\n")
    monkeypatch.setattr(factory, "_COLLABORATOR_CONTEXT_BUDGET", 1)
    handle = _handle(tmp_path)

    handle.collaborator_context("", svc)

    assert handle.caller_modules == []


def test_build_from_feature_passes_the_callers_to_the_runner(tmp_path):
    _write(tmp_path, "acezero/__init__.py", "")
    svc = _write(tmp_path, "src/svc.py", _EXISTING)
    _write(tmp_path, "src/api.py", "from src.svc import charge\n\n\ndef pay(n):\n    return charge(n)\n")
    feature = _write(tmp_path, "features/svc.feature", "Feature: Svc\n\n  Scenario: ok\n    Then 1\n")
    handle = _handle(tmp_path)
    handle.impl_file = svc

    handle.build_from_feature(feature)

    assert handle.runner.run.call_args.kwargs["caller_modules"] == ["src/api.py"]


# -- IterativeTDDRunner puts them on every cycle's PodSpec -----------------------


class _StubPod:
    def __init__(self):
        self.green_calls = []

    def run_red(self, spec):
        return PhaseResult(passed=False, output="fails as expected")

    def run_green(self, spec):
        self.green_calls.append(spec)
        return PhaseResult(passed=True, output="1 passed")

    def run_refactor(self, spec):
        return PhaseResult(passed=True, output="1 passed")

    def token_usage(self):
        return []


class _Increment:
    def __init__(self, test_file, impl_file):
        self.test_name = "test_charge"
        self.description = "charge returns the amount"
        self.test_file = test_file
        self.implementation_file = impl_file
        self.dependencies = []
        self.scenario_context = None


class _ScenarioPlanner:
    def __init__(self, increment):
        self._increment = increment

    def next_increment_for_scenario(self, **kwargs):
        return self._increment

    def record_test_written(self, **kwargs):
        pass


def test_every_cycle_spec_carries_the_callers(tmp_path):
    pod = _StubPod()
    increment = _Increment(tmp_path / "test_svc.py", tmp_path / "svc.py")
    runner = IterativeTDDRunner(pod, _ScenarioPlanner(increment))

    runner.run(
        requirement="svc", gherkin_context="Feature: svc", gherkin_scenarios=[{"name": "ok"}],
        test_file=increment.test_file, impl_file=increment.implementation_file,
        caller_modules=["src/api.py"],
    )

    assert pod.green_calls[0].caller_modules == ["src/api.py"]


# -- GREEN's trace must acknowledge them -------------------------------------------


def _spec(tmp_path, caller_modules):
    test_file = _write(tmp_path, "tests/test_svc.py", "from svc import charge\n\ndef test_charge():\n    assert charge(5) == 5\n")
    impl = _write(tmp_path, "src/svc.py", _EXISTING)
    return PodSpec(
        feature_requirement="charge returns the amount", test_file=test_file,
        implementation_file=impl, cycle_number=1, caller_modules=list(caller_modules),
        dependency_context="Modules that import src/svc.py (their uses must keep working):",
    )


def _green(tmp_path, reply, caller_modules):
    client = ScriptedClient(reply)
    worker = WorkerAgent(client, playbook_id="pb1", cognitive_trace=True)
    orchestrator = MagicMock()
    orchestrator.pulse.return_value = PhaseResult(passed=True, output="1 passed")
    pod = PythonLanguagePod(worker, tmp_path, orchestrator)
    return pod.run_green(_spec(tmp_path, caller_modules)), client, orchestrator


def test_green_is_asked_to_acknowledge_each_caller(tmp_path):
    _, client, _ = _green(tmp_path, _trace(["src/api.py"]) + "\n" + _FENCE, ["src/api.py"])

    prompt = client.prompts[0]
    assert "<callers>" in prompt
    assert "one <caller> each, by the path shown: src/api.py." in prompt


def test_without_callers_the_trace_format_has_no_callers_section(tmp_path):
    _, client, _ = _green(tmp_path, _trace() + "\n" + _FENCE, [])

    assert "<callers>" not in client.prompts[0]


def test_a_trace_that_skips_a_caller_is_rejected_before_anything_is_pulsed(tmp_path):
    result, _, orchestrator = _green(tmp_path, _trace() + "\n" + _FENCE, ["src/api.py"])

    assert result.passed is False
    assert result.error == "TRACE_INVALID: caller src/api.py not acknowledged"
    orchestrator.pulse.assert_not_called()


def test_a_trace_that_acknowledges_the_caller_is_accepted(tmp_path):
    result, _, _ = _green(tmp_path, _trace(["src/api.py"]) + "\n" + _FENCE, ["src/api.py"])

    assert result.passed is True


# -- REFACTOR sees the callers block ---------------------------------------------


def test_both_refactor_prompts_include_the_dependency_context(tmp_path):
    worker = WorkerAgent(ScriptedClient())
    spec = _spec(tmp_path, ["src/api.py"])

    for prompt in (worker._refactor_prompt(spec, _EXISTING), worker._refactor_patch_prompt(spec, _EXISTING)):
        assert "Modules that import src/svc.py (their uses must keep working):" in prompt


# -- the guard runs the callers' tests ---------------------------------------------


def test_the_guard_takes_test_files_that_import_a_caller(tmp_path):
    impl = _write(tmp_path, "src/svc.py", _EXISTING)
    _write(tmp_path, "src/api.py", "from svc import charge\n\n\ndef pay(n):\n    return charge(n)\n")
    own = _write(tmp_path, "tests/test_svc.py", "from svc import charge\n")
    _write(tmp_path, "tests/test_api.py", "from api import pay\n")
    _write(tmp_path, "tests/test_other.py", "import json\n")
    pod = PythonLanguagePod(MagicMock(), tmp_path, MagicMock())
    spec = PodSpec(feature_requirement="r", test_file=own, implementation_file=impl, cycle_number=1)

    assert list(pod._guard_candidates(spec, [impl])) == ["test_api.py"]
