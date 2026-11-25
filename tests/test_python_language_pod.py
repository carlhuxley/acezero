# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for PythonLanguagePod (acezero-h3r).

Rewritten for the worker + orchestrator architecture (acezero-vzp) —
the original PythonLanguagePod(agent) constructor and internal
_write_test/_write_minimal_code/_refactor_code/_run_tests delegation were
removed in an earlier commit in favour of WorkerAgent + PodmanOrchestrator.
"""
from unittest.mock import MagicMock

from acezero.agents.language_pod import LanguagePod, PhaseResult, PodSpec, TokenUsage
from acezero.agents.python_language_pod import PythonLanguagePod


def make_pod(tmp_path, pulse_result=None):
    """Build a PythonLanguagePod with a fully mocked worker + orchestrator.

    generate_test/generate_implementation call llm_client.generate via
    side_effect (not just return_value) so the pod's token interception —
    which wraps worker.llm_client.generate, not the worker's own methods —
    actually has something to intercept, matching how the real WorkerAgent
    calls self.llm_client.generate() internally.
    """
    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.llm_client.generate.return_value = {
        "content": "def test_foo(): pass",
        "prompt_tokens": 120,
        "completion_tokens": 0,
        "tokens_used": 120,
        "latency_ms": 50,
        "model": "gpt-4o",
    }

    def _generate_test(*args, **kwargs):
        worker.llm_client.generate("test prompt")
        return "def test_foo(): pass"

    def _generate_implementation(*args, **kwargs):
        worker.llm_client.generate("impl prompt")
        return "def foo(): pass"

    worker.generate_test.side_effect = _generate_test
    worker.generate_implementation.side_effect = _generate_implementation
    worker.generate_refactor.return_value = "def foo(): pass  # refactored"

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = pulse_result or PhaseResult(
        passed=True, output="1 passed", error=None
    )
    return PythonLanguagePod(worker, tmp_path, orchestrator)


def spec(tmp_path, cycle=1):
    return PodSpec(
        feature_requirement="Process an order and return confirmation",
        test_file=tmp_path / "tests" / "test_order.py",
        implementation_file=tmp_path / "src" / "order.py",
        cycle_number=cycle,
    )


# ---------------------------------------------------------------------------
# Protocol conformance
# ---------------------------------------------------------------------------

class TestProtocolConformance:
    def test_isinstance_language_pod(self, tmp_path):
        pod = make_pod(tmp_path)
        assert isinstance(pod, LanguagePod)

    def test_has_all_required_methods(self, tmp_path):
        pod = make_pod(tmp_path)
        assert callable(pod.run_red)
        assert callable(pod.run_green)
        assert callable(pod.run_refactor)
        assert callable(pod.token_usage)


# ---------------------------------------------------------------------------
# run_red
# ---------------------------------------------------------------------------

class TestRunRed:
    def test_returns_phase_result(self, tmp_path):
        pod = make_pod(tmp_path)
        result = pod.run_red(spec(tmp_path))
        assert isinstance(result, PhaseResult)

    def test_calls_generate_test(self, tmp_path):
        pod = make_pod(tmp_path)
        pod.run_red(spec(tmp_path))
        pod._worker.generate_test.assert_called_once()

    def test_calls_orchestrator_pulse(self, tmp_path):
        pod = make_pod(tmp_path)
        pod.run_red(spec(tmp_path))
        pod._orchestrator.pulse.assert_called_once()

    def test_passed_reflects_pulse_result(self, tmp_path):
        pod = make_pod(tmp_path, pulse_result=PhaseResult(passed=False, output="FAILED", error=None))
        result = pod.run_red(spec(tmp_path))
        assert not result.passed

    def test_passed_when_pulse_passes(self, tmp_path):
        pod = make_pod(tmp_path, pulse_result=PhaseResult(passed=True, output="1 passed", error=None))
        result = pod.run_red(spec(tmp_path))
        assert result.passed

    def test_generate_test_exception_returns_failed_result(self, tmp_path):
        pod = make_pod(tmp_path)
        pod._worker.generate_test.side_effect = RuntimeError("LLM failed")
        result = pod.run_red(spec(tmp_path))
        assert not result.passed
        assert result.error is not None

    def test_commits_test_file_to_disk(self, tmp_path):
        pod = make_pod(tmp_path)
        s = spec(tmp_path)
        pod.run_red(s)
        assert s.test_file.exists()

    def test_forbidden_import_blocks_before_container(self, tmp_path):
        pod = make_pod(tmp_path)
        pod._worker.generate_test.side_effect = lambda *a, **kw: "import os\ndef test_foo(): os.system('x')"
        result = pod.run_red(spec(tmp_path))
        assert result.error is not None and result.error.startswith("ForbiddenImport:")
        pod._orchestrator.pulse.assert_not_called()

    def test_prose_reply_is_rejected_with_a_reply_format_hint_not_a_test_fix(self, tmp_path):
        # #94: a model that answers in prose produced "RED aborted: invalid
        # character '’' (U+2019) (<unknown>, line 1)" -- the retry was told
        # to fix its *test*, and nobody could see what the reply was.
        pod = make_pod(tmp_path)
        pod._worker.generate_test.side_effect = (
            lambda *a, **kw: "I’ll add a test that checks the drained reasons."
        )
        s = spec(tmp_path)
        result = pod.run_red(s)
        assert not result.passed and result.output == ""
        assert result.error.startswith("RED_UNPARSEABLE:")
        assert "line 1" in result.error
        assert "```python" in result.error
        assert "I’ll add a test" in result.error
        pod._orchestrator.pulse.assert_not_called()
        assert not s.test_file.exists()
        assert len(pod.token_usage()) == 1


# ---------------------------------------------------------------------------
# Sibling module inclusion (#61) -- a module under `ace tdd` that legitimately
# imports another already-built project module used to fail every RED/GREEN/
# REFACTOR cycle at ModuleNotFoundError, since only the test and impl files
# were ever pulsed into the sandbox.
# ---------------------------------------------------------------------------

class TestSiblingModuleInclusion:
    def _write_sibling(self, tmp_path, name="sibling.py", content="X = 1\n"):
        src_dir = tmp_path / "src"
        src_dir.mkdir(parents=True, exist_ok=True)
        (src_dir / name).write_text(content)

    def test_run_red_pulses_already_built_sibling_module(self, tmp_path):
        self._write_sibling(tmp_path, "sibling.py", "X = 1\n")
        pod = make_pod(tmp_path)
        pod.run_red(spec(tmp_path))
        pulsed = pod._orchestrator.pulse.call_args.args[0]
        assert pulsed.get("sibling.py") == "X = 1\n"

    def test_run_green_pulses_already_built_sibling_module(self, tmp_path):
        self._write_sibling(tmp_path, "sibling.py", "X = 1\n")
        pod = make_pod(tmp_path)
        pod.run_green(spec(tmp_path))
        pulsed = pod._orchestrator.pulse.call_args.args[0]
        assert pulsed.get("sibling.py") == "X = 1\n"

    def test_run_refactor_pulses_already_built_sibling_module(self, tmp_path):
        self._write_sibling(tmp_path, "sibling.py", "X = 1\n")
        pod = make_pod(tmp_path)
        pod.run_refactor(spec(tmp_path))
        pulsed = pod._orchestrator.pulse.call_args.args[0]
        assert pulsed.get("sibling.py") == "X = 1\n"

    def test_fresh_generated_content_wins_over_stale_sibling_glob_hit(self, tmp_path):
        # The target module's OWN stale on-disk copy (from a prior cycle)
        # must not shadow the freshly generated content for this cycle.
        s = spec(tmp_path)
        s.implementation_file.parent.mkdir(parents=True, exist_ok=True)
        s.implementation_file.write_text("def foo(): return 'stale'\n")
        pod = make_pod(tmp_path, pulse_result=PhaseResult(passed=True, output="1 passed", error=None))
        pod.run_green(s)
        pulsed = pod._orchestrator.pulse.call_args.args[0]
        assert pulsed[s.implementation_file.name] == "def foo(): pass"

    def test_falls_back_to_project_root_when_no_src_or_lib_dir(self, tmp_path):
        (tmp_path / "sibling.py").write_text("X = 1\n")
        pod = make_pod(tmp_path)
        pod.run_red(spec(tmp_path))
        pulsed = pod._orchestrator.pulse.call_args.args[0]
        assert pulsed.get("sibling.py") == "X = 1\n"

    def test_no_sibling_files_present_pulses_only_test_and_impl(self, tmp_path):
        pod = make_pod(tmp_path)
        pod.run_red(spec(tmp_path))
        pulsed = pod._orchestrator.pulse.call_args.args[0]
        assert set(pulsed.keys()) == {"test_order.py"}


# ---------------------------------------------------------------------------
# run_green
# ---------------------------------------------------------------------------

class TestRunGreen:
    def test_attaches_worker_last_retrieved_bullet_ids_to_result(self, tmp_path):
        pod = make_pod(tmp_path)
        pod._worker.last_retrieved_bullet_ids = ["b1", "b2"]
        result = pod.run_green(spec(tmp_path))
        assert result.retrieved_bullet_ids == ["b1", "b2"]

    def test_retrieved_bullet_ids_empty_when_worker_tracked_none(self, tmp_path):
        pod = make_pod(tmp_path)
        result = pod.run_green(spec(tmp_path))
        assert result.retrieved_bullet_ids == []

    def test_returns_phase_result(self, tmp_path):
        pod = make_pod(tmp_path)
        result = pod.run_green(spec(tmp_path))
        assert isinstance(result, PhaseResult)

    def test_calls_generate_implementation(self, tmp_path):
        pod = make_pod(tmp_path)
        pod.run_green(spec(tmp_path))
        pod._worker.generate_implementation.assert_called_once()

    def test_passed_reflects_pulse_result(self, tmp_path):
        pod = make_pod(tmp_path, pulse_result=PhaseResult(passed=True, output="1 passed", error=None))
        result = pod.run_green(spec(tmp_path))
        assert result.passed

    def test_failed_when_pulse_fails(self, tmp_path):
        pod = make_pod(tmp_path, pulse_result=PhaseResult(passed=False, output="FAILED", error=None))
        result = pod.run_green(spec(tmp_path))
        assert not result.passed

    def test_does_not_commit_impl_file_when_pulse_fails(self, tmp_path):
        pod = make_pod(tmp_path, pulse_result=PhaseResult(passed=False, output="FAILED", error=None))
        s = spec(tmp_path)
        pod.run_green(s)
        assert not s.implementation_file.exists()

    def test_commits_impl_file_when_pulse_passes(self, tmp_path):
        pod = make_pod(tmp_path, pulse_result=PhaseResult(passed=True, output="1 passed", error=None))
        s = spec(tmp_path)
        pod.run_green(s)
        assert s.implementation_file.exists()

    def test_forbidden_import_blocks_before_container(self, tmp_path):
        pod = make_pod(tmp_path)
        pod._worker.generate_implementation.side_effect = (
            lambda *a, **kw: "import subprocess\ndef foo(): subprocess.run(['x'])"
        )
        result = pod.run_green(spec(tmp_path))
        assert result.error is not None and result.error.startswith("ForbiddenImport:")
        pod._orchestrator.pulse.assert_not_called()


# ---------------------------------------------------------------------------
# run_green — patch mode (#53 diff-based-editing follow-up)
#
# Opt-in via use_patch_mode=True. Only engages when there's an existing
# implementation to patch against; a fresh file still goes through
# generate_implementation. A patch that fails to apply (bad SEARCH text,
# invalid resulting Python) is rejected deterministically, host-side,
# before the sandbox is ever touched, and counts toward an escalation
# threshold that falls back to whole-file generation.
# ---------------------------------------------------------------------------

_SR_BLOCK = "<<<<<<< SEARCH\nreturn 1\n=======\nreturn 2\n>>>>>>> REPLACE"


def make_patch_pod(
    tmp_path, *, pulse_result=None, patch_escalation_threshold=2, protected_shape=None,
    escalation_llm_client=None,
):
    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.llm_client.generate.return_value = {
        "content": "x", "prompt_tokens": 10, "completion_tokens": 0,
        "tokens_used": 10, "latency_ms": 5, "model": "gpt-4o",
    }

    def _generate_patch(*args, **kwargs):
        worker.llm_client.generate("patch prompt")
        return _SR_BLOCK

    def _generate_implementation(*args, **kwargs):
        worker.llm_client.generate("impl prompt")
        return "def foo():\n    return 99  # whole-file fallback\n"

    worker.generate_patch.side_effect = _generate_patch
    worker.generate_implementation.side_effect = _generate_implementation

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = pulse_result or PhaseResult(
        passed=True, output="1 passed", error=None
    )
    return PythonLanguagePod(
        worker, tmp_path, orchestrator,
        use_patch_mode=True, patch_escalation_threshold=patch_escalation_threshold,
        protected_shape=protected_shape,
        escalation_llm_client=escalation_llm_client,
    )


class TestRunGreenPatchMode:
    def test_first_green_with_no_existing_file_uses_whole_file_generation(self, tmp_path):
        """Nothing to patch against yet -- patch mode must not engage."""
        pod = make_patch_pod(tmp_path)
        pod.run_green(spec(tmp_path))
        pod._worker.generate_patch.assert_not_called()
        pod._worker.generate_implementation.assert_called_once()

    def test_existing_file_uses_patch_mode(self, tmp_path):
        s = spec(tmp_path)
        s.implementation_file.parent.mkdir(parents=True, exist_ok=True)
        s.implementation_file.write_text("def foo():\n    return 1\n")
        pod = make_patch_pod(tmp_path)
        pod.run_green(s)
        pod._worker.generate_patch.assert_called_once()
        pod._worker.generate_implementation.assert_not_called()

    def test_successful_patch_is_pulsed_and_committed(self, tmp_path):
        s = spec(tmp_path)
        s.implementation_file.parent.mkdir(parents=True, exist_ok=True)
        s.implementation_file.write_text("def foo():\n    return 1\n")
        pod = make_patch_pod(tmp_path, pulse_result=PhaseResult(passed=True, output="1 passed"))
        result = pod.run_green(s)
        assert result.passed
        assert "return 2" in s.implementation_file.read_text()

    def test_patch_that_fails_to_apply_never_reaches_the_sandbox(self, tmp_path):
        s = spec(tmp_path)
        s.implementation_file.parent.mkdir(parents=True, exist_ok=True)
        s.implementation_file.write_text("def foo():\n    return 1\n")
        pod = make_patch_pod(tmp_path)
        # SEARCH text that will never match this file, even fuzzily.
        pod._worker.generate_patch.side_effect = (
            lambda *a, **kw: "<<<<<<< SEARCH\nclass TotallyUnrelated:\n    pass\n    pass\n=======\nx\n>>>>>>> REPLACE"
        )
        result = pod.run_green(s)
        assert not result.passed
        assert result.error.startswith("PATCH_APPLY_FAILED:")
        pod._orchestrator.pulse.assert_not_called()

    def test_repeated_patch_failures_escalate_without_whole_file_generation(self, tmp_path):
        s = spec(tmp_path)
        s.implementation_file.parent.mkdir(parents=True, exist_ok=True)
        s.implementation_file.write_text("def foo():\n    return 1\n")
        pod = make_patch_pod(tmp_path, patch_escalation_threshold=2)
        pod._worker.generate_patch.side_effect = (
            lambda *a, **kw: "<<<<<<< SEARCH\nclass TotallyUnrelated:\n    pass\n    pass\n=======\nx\n>>>>>>> REPLACE"
        )

        result1 = pod.run_green(s)
        assert result1.error.startswith("PATCH_APPLY_FAILED:")
        result2 = pod.run_green(s)
        assert result2.error.startswith("PATCH_APPLY_FAILED:")
        assert pod._worker.generate_patch.call_count == 2

        # Threshold (2) now reached -- the next attempt escalates with no
        # model call; an existing file is never regenerated whole (#113 part 2).
        result3 = pod.run_green(s)
        assert result3.error.startswith("GREEN_PATCH_ESCALATED:")
        pod._worker.generate_implementation.assert_not_called()
        assert pod._worker.generate_patch.call_count == 2  # not called a 3rd time

    def test_success_resets_the_escalation_counter(self, tmp_path):
        s = spec(tmp_path)
        s.implementation_file.parent.mkdir(parents=True, exist_ok=True)
        s.implementation_file.write_text("def foo():\n    return 1\n")
        pod = make_patch_pod(tmp_path, patch_escalation_threshold=2)
        bad_patch = "<<<<<<< SEARCH\nclass TotallyUnrelated:\n    pass\n    pass\n=======\nx\n>>>>>>> REPLACE"

        pod._worker.generate_patch.side_effect = lambda *a, **kw: bad_patch
        pod.run_green(s)  # 1 failure
        pod._worker.generate_patch.side_effect = lambda *a, **kw: _SR_BLOCK
        pod.run_green(s)  # succeeds, resets counter
        pod._worker.generate_patch.side_effect = lambda *a, **kw: bad_patch
        result = pod.run_green(s)  # still under threshold again -- patch mode, not fallback
        pod._worker.generate_patch.assert_called()
        assert result.error.startswith("PATCH_APPLY_FAILED:")


class TestRunGreenProtectedShape:
    """#70: a scaffolded module's ProtectedShape locks its signatures against
    the patch path (apply_patch's own check). A real end-to-end run once
    found a signature change slipping through the whole-file escalation
    fallback; since #113 part 2 an existing file is never regenerated
    whole, so reaching the threshold escalates instead."""

    def _shape(self, source: str):
        from acezero.utils.ast_shape import extract_protected_shape

        return extract_protected_shape(source)

    def test_patch_path_rejects_a_protected_signature_change(self, tmp_path):
        s = spec(tmp_path)
        s.implementation_file.parent.mkdir(parents=True, exist_ok=True)
        original = "class Foo:\n    def run(self, x: int) -> int:\n        return 1\n"
        s.implementation_file.write_text(original)
        shape = self._shape(original)
        pod = make_patch_pod(tmp_path, protected_shape=shape)
        pod._worker.generate_patch.side_effect = lambda *a, **kw: (
            "<<<<<<< SEARCH\n    def run(self, x: int) -> int:\n=======\n"
            "    def run(self, x: str) -> int:\n>>>>>>> REPLACE"
        )
        result = pod.run_green(s)
        assert not result.passed
        assert "PROTECTED_SIGNATURE_CHANGED" in result.error
        pod._orchestrator.pulse.assert_not_called()

    def test_reaching_the_threshold_escalates_without_a_whole_file_rewrite(self, tmp_path):
        s = spec(tmp_path)
        s.implementation_file.parent.mkdir(parents=True, exist_ok=True)
        original = "class Foo:\n    def run(self, x: int) -> int:\n        return 1\n"
        s.implementation_file.write_text(original)
        shape = self._shape(original)
        pod = make_patch_pod(tmp_path, patch_escalation_threshold=1, protected_shape=shape)
        bad_patch = "<<<<<<< SEARCH\nclass TotallyUnrelated:\n    pass\n    pass\n=======\nx\n>>>>>>> REPLACE"
        pod._worker.generate_patch.side_effect = lambda *a, **kw: bad_patch
        pod.run_green(s)  # 1 patch failure reaches the threshold (1)

        result = pod.run_green(s)
        assert result.error.startswith("GREEN_PATCH_ESCALATED:")
        pod._worker.generate_implementation.assert_not_called()
        pod._orchestrator.pulse.assert_not_called()
        assert s.implementation_file.read_text() == original


class TestProtectedSymbols:
    """protected_symbols() is how TDDCycleRunner._learn() tells the
    Reflector a schema-driven module's types are contract-fixed, not
    ordinary negotiable code -- see the causal-invariant-hierarchy fix."""

    def _shape(self, source: str):
        from acezero.utils.ast_shape import extract_protected_shape

        return extract_protected_shape(source)

    def test_none_when_pod_is_not_schema_driven(self, tmp_path):
        pod = make_pod(tmp_path)
        assert pod.protected_symbols() is None

    def test_sorted_class_and_function_names_when_scaffolded(self, tmp_path):
        shape = self._shape(
            "def make_valid_node():\n    pass\n\n\nclass Node:\n    pass\n\n\nclass Alpha:\n    pass\n"
        )
        pod = make_patch_pod(tmp_path, protected_shape=shape)
        assert pod.protected_symbols() == ["Alpha", "Node", "make_valid_node"]


class TestRunGreenEscalation:
    """Repair-ceiling escalation (#40, extended to this path): run_green's
    escalate=True kwarg temporarily swaps in a stronger client for exactly
    one call, keeps token accounting working for it, and gives that call a
    clean patch-failure count instead of forcing it straight to whole-file."""

    def test_escalate_swaps_in_the_escalation_client_for_one_call(self, tmp_path):
        escalation_client = MagicMock()
        escalation_client.generate.return_value = {
            "content": "x", "prompt_tokens": 1, "completion_tokens": 1,
            "tokens_used": 1, "latency_ms": 1, "model": "stronger-model",
        }
        # the pod's UsageMeter overwrites .generate with a plain wrapper function
        # once run_green(escalate=True) swaps this client in -- capture the
        # underlying mock now so we can assert on it afterward.
        underlying_generate = escalation_client.generate
        s = spec(tmp_path)
        s.implementation_file.parent.mkdir(parents=True, exist_ok=True)
        s.implementation_file.write_text("def foo():\n    return 1\n")
        pod = make_patch_pod(tmp_path, escalation_llm_client=escalation_client)

        pod.run_green(s, escalate=True)

        underlying_generate.assert_called_once_with("patch prompt")

    def test_original_client_is_restored_after_an_escalated_call(self, tmp_path):
        # Built directly (not via make_patch_pod) so we retain a reference to
        # the ORIGINAL client's raw, unwrapped .generate mock -- __init__'s
        # own UsageMeter.wrap() call immediately replaces the instance's
        # .generate attribute with a plain wrapper function, so that
        # reference must be captured before construction.
        worker = MagicMock()
        worker.llm_client = MagicMock()
        original_raw_generate = worker.llm_client.generate
        original_raw_generate.return_value = {
            "content": "x", "prompt_tokens": 10, "completion_tokens": 0,
            "tokens_used": 10, "latency_ms": 5, "model": "gpt-4o",
            "actual_model": "original-actual",
        }

        def _generate_patch(*args, **kwargs):
            worker.llm_client.generate("patch prompt")
            return _SR_BLOCK

        worker.generate_patch.side_effect = _generate_patch

        escalation_client = MagicMock()
        escalation_client.generate.return_value = {
            "content": "x", "prompt_tokens": 1, "completion_tokens": 0,
            "tokens_used": 1, "latency_ms": 1, "model": "gpt-4o",
            "actual_model": "escalation-actual",
        }

        orchestrator = MagicMock()
        orchestrator.pulse.return_value = PhaseResult(passed=True, output="1 passed", error=None)
        pod = PythonLanguagePod(
            worker, tmp_path, orchestrator,
            use_patch_mode=True, escalation_llm_client=escalation_client,
        )
        original_client = worker.llm_client

        s = spec(tmp_path)
        s.implementation_file.parent.mkdir(parents=True, exist_ok=True)
        s.implementation_file.write_text("def foo():\n    return 1\n")

        pod.run_green(s, escalate=True)
        # The client attribute itself is restored...
        assert pod._worker.llm_client is original_client
        # ...and functionally: the escalation client's response was the one
        # actually used for that call (the cycle's recorded model is
        # whichever client's .generate last ran).
        assert pod.token_usage()[-1].actual_model == "escalation-actual"

        # A subsequent normal call must go through the original client again
        # -- write_text so the second patch has a matching SEARCH target
        # after the first call's REPLACE landed.
        s.implementation_file.write_text("def foo():\n    return 1\n")
        pod.run_green(s)
        assert pod.token_usage()[-1].actual_model == "original-actual"
        assert original_raw_generate.call_count == 1  # only this call -- not the escalated one

    def test_escalate_without_a_configured_client_behaves_like_a_normal_call(self, tmp_path):
        s = spec(tmp_path)
        s.implementation_file.parent.mkdir(parents=True, exist_ok=True)
        s.implementation_file.write_text("def foo():\n    return 1\n")
        pod = make_patch_pod(tmp_path)  # no escalation_llm_client
        original_client = pod._worker.llm_client

        result = pod.run_green(s, escalate=True)

        assert pod._worker.llm_client is original_client
        assert result.passed

    def test_escalated_call_still_tracks_tokens(self, tmp_path):
        escalation_client = MagicMock()
        escalation_client.generate.return_value = {
            "content": "x", "prompt_tokens": 777, "completion_tokens": 3,
            "tokens_used": 777, "latency_ms": 1, "model": "stronger-model",
        }
        s = spec(tmp_path)
        s.implementation_file.parent.mkdir(parents=True, exist_ok=True)
        s.implementation_file.write_text("def foo():\n    return 1\n")
        pod = make_patch_pod(tmp_path, escalation_llm_client=escalation_client)

        pod.run_green(s, escalate=True)

        usage = pod.token_usage()
        assert usage[-1].input_tokens == 777
        assert usage[-1].output_tokens == 3

    def test_escalate_resets_this_files_patch_failure_count(self, tmp_path):
        escalation_client = MagicMock()
        escalation_client.generate.return_value = {
            "content": "x", "prompt_tokens": 1, "completion_tokens": 0,
            "tokens_used": 1, "latency_ms": 1, "model": "stronger-model",
        }
        s = spec(tmp_path)
        s.implementation_file.parent.mkdir(parents=True, exist_ok=True)
        s.implementation_file.write_text("def foo():\n    return 1\n")
        pod = make_patch_pod(
            tmp_path, patch_escalation_threshold=1, escalation_llm_client=escalation_client,
        )
        bad_patch = "<<<<<<< SEARCH\nclass TotallyUnrelated:\n    pass\n    pass\n=======\nx\n>>>>>>> REPLACE"
        pod._worker.generate_patch.side_effect = lambda *a, **kw: bad_patch
        pod.run_green(s)  # 1 failure reaches the threshold (1)
        file_key = str(s.implementation_file)
        assert pod._patch_failure_counts[file_key] == 1

        # Without escalation, the next call would go whole-file (threshold
        # reached). escalate=True must reset the count so this call still
        # gets a real shot at a patch.
        pod._worker.generate_patch.side_effect = lambda *a, **kw: _SR_BLOCK
        pod.run_green(s, escalate=True)
        pod._worker.generate_implementation.assert_not_called()


# ---------------------------------------------------------------------------
# run_green — multi-file GREEN (acezero#64)
#
# spec.extra_target_files lets one GREEN cycle apply a coordinated patch
# across implementation_file + one or more already-existing sibling files
# (e.g. an enum added in one module and a method using it in another).
# Patch-mode only; every target file must already exist.
# ---------------------------------------------------------------------------

_MULTI_FILE_SR_BLOCK = (
    "### FILE: order.py\n"
    "<<<<<<< SEARCH\n"
    "    return 1\n"
    "=======\n"
    "    return 2\n"
    ">>>>>>> REPLACE\n\n"
    "### FILE: schemas.py\n"
    "<<<<<<< SEARCH\n"
    "    OLD = 1\n"
    "=======\n"
    "    OLD = 1\n"
    "    NEW = 2\n"
    ">>>>>>> REPLACE"
)


def make_multi_file_spec(tmp_path, cycle=1):
    s = spec(tmp_path, cycle=cycle)
    s.extra_target_files = [tmp_path / "src" / "schemas.py"]
    return s


def make_multi_file_pod(tmp_path, *, pulse_result=None, patch_escalation_threshold=2, use_patch_mode=True):
    worker = MagicMock()
    worker.llm_client = MagicMock()
    worker.llm_client.generate.return_value = {
        "content": "x", "prompt_tokens": 10, "completion_tokens": 0,
        "tokens_used": 10, "latency_ms": 5, "model": "gpt-4o",
    }

    def _generate_multi_file_patch(*args, **kwargs):
        worker.llm_client.generate("multi-file patch prompt")
        return _MULTI_FILE_SR_BLOCK

    worker.generate_multi_file_patch.side_effect = _generate_multi_file_patch
    worker.last_retrieved_bullet_ids = ["b1"]

    orchestrator = MagicMock()
    orchestrator.pulse.return_value = pulse_result or PhaseResult(
        passed=True, output="1 passed", error=None
    )
    return PythonLanguagePod(
        worker, tmp_path, orchestrator,
        use_patch_mode=use_patch_mode, patch_escalation_threshold=patch_escalation_threshold,
    )


def _write_multi_file_targets(s: PodSpec) -> None:
    s.implementation_file.parent.mkdir(parents=True, exist_ok=True)
    s.implementation_file.write_text("def foo():\n    return 1\n")
    for extra in s.extra_target_files:
        extra.parent.mkdir(parents=True, exist_ok=True)
        extra.write_text("class E:\n    OLD = 1\n")


class TestRunGreenMultiFile:
    def test_requires_patch_mode(self, tmp_path):
        s = make_multi_file_spec(tmp_path)
        _write_multi_file_targets(s)
        pod = make_multi_file_pod(tmp_path, use_patch_mode=False)
        result = pod.run_green(s)
        assert not result.passed
        assert result.error.startswith("MULTI_FILE_GREEN_REQUIRES_PATCH_MODE:")
        pod._orchestrator.pulse.assert_not_called()

    def test_all_target_files_must_already_exist(self, tmp_path):
        s = make_multi_file_spec(tmp_path)
        s.implementation_file.parent.mkdir(parents=True, exist_ok=True)
        s.implementation_file.write_text("def foo():\n    return 1\n")
        # extra_target_files[0] (schemas.py) never written.
        pod = make_multi_file_pod(tmp_path)
        result = pod.run_green(s)
        assert not result.passed
        assert result.error.startswith("MULTI_FILE_GREEN_MISSING_FILES:")
        assert "schemas.py" in result.error
        pod._worker.generate_multi_file_patch.assert_not_called()

    def test_uses_generate_multi_file_patch_not_the_single_file_methods(self, tmp_path):
        s = make_multi_file_spec(tmp_path)
        _write_multi_file_targets(s)
        pod = make_multi_file_pod(tmp_path)
        pod.run_green(s)
        pod._worker.generate_multi_file_patch.assert_called_once()
        pod._worker.generate_patch.assert_not_called()
        pod._worker.generate_implementation.assert_not_called()

    def test_successful_patch_is_pulsed_and_both_files_committed(self, tmp_path):
        s = make_multi_file_spec(tmp_path)
        _write_multi_file_targets(s)
        pod = make_multi_file_pod(tmp_path)
        result = pod.run_green(s)
        assert result.passed
        assert "return 2" in s.implementation_file.read_text()
        assert "NEW = 2" in s.extra_target_files[0].read_text()

    def test_pulse_receives_both_patched_files_not_stale_disk_content(self, tmp_path):
        s = make_multi_file_spec(tmp_path)
        _write_multi_file_targets(s)
        pod = make_multi_file_pod(tmp_path)
        pod.run_green(s)
        pulsed = pod._orchestrator.pulse.call_args[0][0]
        assert "return 2" in pulsed["order.py"]
        assert "NEW = 2" in pulsed["schemas.py"]

    def test_failed_pulse_commits_nothing(self, tmp_path):
        s = make_multi_file_spec(tmp_path)
        _write_multi_file_targets(s)
        pod = make_multi_file_pod(tmp_path, pulse_result=PhaseResult(passed=False, output="", error="boom"))
        result = pod.run_green(s)
        assert not result.passed
        assert "return 2" not in s.implementation_file.read_text()
        assert "NEW = 2" not in s.extra_target_files[0].read_text()

    def test_retrieved_bullet_ids_attached_to_result(self, tmp_path):
        s = make_multi_file_spec(tmp_path)
        _write_multi_file_targets(s)
        pod = make_multi_file_pod(tmp_path)
        result = pod.run_green(s)
        assert result.retrieved_bullet_ids == ["b1"]

    def test_patch_that_fails_to_apply_never_reaches_the_sandbox(self, tmp_path):
        s = make_multi_file_spec(tmp_path)
        _write_multi_file_targets(s)
        pod = make_multi_file_pod(tmp_path)
        pod._worker.generate_multi_file_patch.side_effect = (
            lambda *a, **kw: "### FILE: order.py\n<<<<<<< SEARCH\nclass TotallyUnrelated:\n    pass\n    pass\n=======\nx\n>>>>>>> REPLACE"
        )
        result = pod.run_green(s)
        assert not result.passed
        assert result.error.startswith("PATCH_APPLY_FAILED:")
        pod._orchestrator.pulse.assert_not_called()

    def test_repeated_failures_escalate_with_no_whole_file_fallback(self, tmp_path):
        s = make_multi_file_spec(tmp_path)
        _write_multi_file_targets(s)
        pod = make_multi_file_pod(tmp_path, patch_escalation_threshold=2)
        bad_patch = "### FILE: order.py\n<<<<<<< SEARCH\nclass TotallyUnrelated:\n    pass\n    pass\n=======\nx\n>>>>>>> REPLACE"
        pod._worker.generate_multi_file_patch.side_effect = lambda *a, **kw: bad_patch

        pod.run_green(s)
        pod.run_green(s)
        assert pod._worker.generate_multi_file_patch.call_count == 2

        result = pod.run_green(s)
        assert result.error.startswith("MULTI_FILE_GREEN_ESCALATED:")
        assert pod._worker.generate_multi_file_patch.call_count == 2  # not called a 3rd time
        pod._worker.generate_implementation.assert_not_called()

    def test_success_resets_the_escalation_counter(self, tmp_path):
        s = make_multi_file_spec(tmp_path)
        _write_multi_file_targets(s)
        pod = make_multi_file_pod(tmp_path, patch_escalation_threshold=2)
        bad_patch = "### FILE: order.py\n<<<<<<< SEARCH\nclass TotallyUnrelated:\n    pass\n    pass\n=======\nx\n>>>>>>> REPLACE"

        pod._worker.generate_multi_file_patch.side_effect = lambda *a, **kw: bad_patch
        pod.run_green(s)  # 1 failure
        pod._worker.generate_multi_file_patch.side_effect = lambda *a, **kw: _MULTI_FILE_SR_BLOCK
        pod.run_green(s)  # succeeds, resets counter
        pod._worker.generate_multi_file_patch.side_effect = lambda *a, **kw: bad_patch
        result = pod.run_green(s)  # still under threshold again -- patch attempt, not escalated
        assert result.error.startswith("PATCH_APPLY_FAILED:")

    def test_unmarked_patch_applies_to_the_primary_module(self, tmp_path):
        # #81: haiku often omits every "### FILE:" marker; a correct edit to
        # the primary module must not be thrown away for that.
        s = make_multi_file_spec(tmp_path)
        _write_multi_file_targets(s)
        pod = make_multi_file_pod(tmp_path)
        pod._worker.generate_multi_file_patch.side_effect = (
            lambda *a, **kw: "<<<<<<< SEARCH\n    return 1\n=======\n    return 2\n>>>>>>> REPLACE"
        )
        result = pod.run_green(s)
        assert result.passed
        assert "return 2" in s.implementation_file.read_text()
        assert "OLD = 1" in s.extra_target_files[0].read_text()

    def test_escalation_error_carries_the_last_patch_failure_reason(self, tmp_path):
        # Found via a real `ace tdd --edit` run: the final GREEN error was a
        # bare MULTI_FILE_GREEN_ESCALATED, so the Reflector never saw WHY the
        # patches failed to apply and could only guess.
        s = make_multi_file_spec(tmp_path)
        _write_multi_file_targets(s)
        pod = make_multi_file_pod(tmp_path, patch_escalation_threshold=2)
        bad_patch = "### FILE: order.py\n<<<<<<< SEARCH\nclass TotallyUnrelated:\n    pass\n    pass\n=======\nx\n>>>>>>> REPLACE"
        pod._worker.generate_multi_file_patch.side_effect = lambda *a, **kw: bad_patch

        last_failure = None
        for _ in range(2):
            last_failure = pod.run_green(s).error
        result = pod.run_green(s)

        assert result.error.startswith("MULTI_FILE_GREEN_ESCALATED:")
        assert last_failure.removeprefix("PATCH_APPLY_FAILED: ") in result.error

    def test_a_new_cycle_gets_a_fresh_escalation_budget(self, tmp_path):
        # Found via a real `ace tdd --edit` run: one cycle exhausting its
        # patch budget left the pod-level counter at the threshold, so every
        # LATER cycle escalated immediately without a single patch attempt.
        s1 = make_multi_file_spec(tmp_path, cycle=2)
        _write_multi_file_targets(s1)
        pod = make_multi_file_pod(tmp_path, patch_escalation_threshold=2)
        bad_patch = "### FILE: order.py\n<<<<<<< SEARCH\nclass TotallyUnrelated:\n    pass\n    pass\n=======\nx\n>>>>>>> REPLACE"
        pod._worker.generate_multi_file_patch.side_effect = lambda *a, **kw: bad_patch
        for _ in range(3):
            pod.run_green(s1)
        assert pod._worker.generate_multi_file_patch.call_count == 2

        s2 = make_multi_file_spec(tmp_path, cycle=3)
        pod._worker.generate_multi_file_patch.side_effect = lambda *a, **kw: _MULTI_FILE_SR_BLOCK
        result = pod.run_green(s2)

        assert pod._worker.generate_multi_file_patch.call_count == 3
        assert result.passed


# ---------------------------------------------------------------------------
# run_refactor
#
# Calls worker.generate_refactor(spec, current_code=...) to produce a
# refactored implementation, then pulses test+refactored-impl through the
# orchestrator. Only commits the refactor to disk if the pulse still passes —
# a failed refactor must not clobber a working implementation on disk
# (acezero-3dg; previously this was a no-op verification step that
# never called generate_refactor at all).
# ---------------------------------------------------------------------------

class TestRunRefactor:
    def test_returns_phase_result(self, tmp_path):
        pod = make_pod(tmp_path)
        result = pod.run_refactor(spec(tmp_path))
        assert isinstance(result, PhaseResult)

    def test_calls_generate_refactor(self, tmp_path):
        pod = make_pod(tmp_path)
        pod.run_refactor(spec(tmp_path))
        pod._worker.generate_refactor.assert_called_once()

    def test_passes_current_code_to_generate_refactor(self, tmp_path):
        pod = make_pod(tmp_path)
        s = spec(tmp_path)
        s.implementation_file.parent.mkdir(parents=True, exist_ok=True)
        s.implementation_file.write_text("def foo(): pass  # original")

        pod.run_refactor(s)

        _, kwargs = pod._worker.generate_refactor.call_args
        assert kwargs["current_code"] == "def foo(): pass  # original"

    def test_pulses_test_and_refactored_impl(self, tmp_path):
        pod = make_pod(tmp_path)
        pod._worker.generate_refactor.return_value = "def foo(): pass  # refactored"
        s = spec(tmp_path)
        s.test_file.parent.mkdir(parents=True, exist_ok=True)
        s.test_file.write_text("def test_foo(): pass")

        pod.run_refactor(s)

        files = pod._orchestrator.pulse.call_args.args[0]
        assert files[s.test_file.name] == "def test_foo(): pass"
        assert files[s.implementation_file.name] == "def foo(): pass  # refactored"

    def test_passed_reflects_pulse_result(self, tmp_path):
        pod = make_pod(tmp_path, pulse_result=PhaseResult(passed=True, output="1 passed", error=None))
        result = pod.run_refactor(spec(tmp_path))
        assert result.passed

    def test_commits_refactored_code_when_pulse_passes(self, tmp_path):
        pod = make_pod(tmp_path, pulse_result=PhaseResult(passed=True, output="1 passed", error=None))
        pod._worker.generate_refactor.return_value = "def foo(): pass  # refactored"
        s = spec(tmp_path)

        pod.run_refactor(s)

        # commit_to_disk ends the file with a newline (ruff W292).
        assert s.implementation_file.read_text() == "def foo(): pass  # refactored\n"

    def test_does_not_clobber_working_impl_when_refactor_fails(self, tmp_path):
        pod = make_pod(tmp_path, pulse_result=PhaseResult(passed=False, output="FAILED", error=None))
        pod._worker.generate_refactor.return_value = "def foo(): broken_refactor"
        s = spec(tmp_path)
        s.implementation_file.parent.mkdir(parents=True, exist_ok=True)
        s.implementation_file.write_text("def foo(): pass  # working original")

        result = pod.run_refactor(s)

        assert not result.passed
        assert s.implementation_file.read_text() == "def foo(): pass  # working original"

    def test_forbidden_import_blocks_before_container(self, tmp_path):
        pod = make_pod(tmp_path)
        pod._worker.generate_refactor.return_value = "import os\ndef foo(): os.system('x')"
        result = pod.run_refactor(spec(tmp_path))
        assert result.error is not None and result.error.startswith("ForbiddenImport:")
        pod._orchestrator.pulse.assert_not_called()


# ---------------------------------------------------------------------------
# token_usage
# ---------------------------------------------------------------------------

class TestTokenUsage:
    def test_returns_list(self, tmp_path):
        pod = make_pod(tmp_path)
        assert isinstance(pod.token_usage(), list)

    def test_empty_before_any_phase(self, tmp_path):
        pod = make_pod(tmp_path)
        assert pod.token_usage() == []

    def test_records_token_usage_after_red(self, tmp_path):
        pod = make_pod(tmp_path)
        pod.run_red(spec(tmp_path, cycle=1))
        usage = pod.token_usage()
        assert len(usage) == 1
        assert usage[0].cycle_number == 1
        assert usage[0].input_tokens == 120

    def test_accumulates_across_cycles(self, tmp_path):
        pod = make_pod(tmp_path)
        pod.run_red(spec(tmp_path, cycle=1))
        pod.run_red(spec(tmp_path, cycle=2))
        assert len(pod.token_usage()) == 2
        assert pod.token_usage()[0].cycle_number == 1
        assert pod.token_usage()[1].cycle_number == 2

    def test_token_usage_entries_are_token_usage_type(self, tmp_path):
        pod = make_pod(tmp_path)
        pod.run_red(spec(tmp_path, cycle=1))
        assert all(isinstance(u, TokenUsage) for u in pod.token_usage())


# ---------------------------------------------------------------------------
# Integration: full RED -> GREEN -> REFACTOR via the protocol interface
# ---------------------------------------------------------------------------

class TestProtocolIntegration:
    def test_full_cycle_via_protocol_interface(self, tmp_path):
        pod = make_pod(tmp_path, pulse_result=PhaseResult(passed=True, output="1 passed", error=None))
        s = spec(tmp_path, cycle=1)

        red = pod.run_red(s)
        assert isinstance(red, PhaseResult)

        green = pod.run_green(s)
        assert isinstance(green, PhaseResult)

        refactor = pod.run_refactor(s)
        assert isinstance(refactor, PhaseResult)

        usage = pod.token_usage()
        assert len(usage) == 3
        assert all(isinstance(u, TokenUsage) for u in usage)


class TestPackageLayout:
    """sandbox_layout: package -- stage files under project-relative paths
    so a package-structured project (ACE's own src/) runs in the sandbox."""

    def _project(self, tmp_path):
        (tmp_path / "src" / "agents").mkdir(parents=True)
        (tmp_path / "src" / "core").mkdir(parents=True)
        (tmp_path / "tests").mkdir()
        (tmp_path / "src" / "__init__.py").write_text("")
        (tmp_path / "src" / "agents" / "__init__.py").write_text("")
        (tmp_path / "src" / "agents" / "module.py").write_text("A = 1\n")
        (tmp_path / "src" / "core" / "module.py").write_text("B = 2\n")
        (tmp_path / "src" / "agents" / "attempts").mkdir()
        (tmp_path / "src" / "agents" / "attempts" / "junk.py").write_text("")
        (tmp_path / "tests" / "conftest.py").write_text("")
        impl = tmp_path / "src" / "agents" / "runner.py"
        impl.write_text("def run():\n    return 1\n")
        return PodSpec(
            feature_requirement="r", test_file=tmp_path / "tests" / "test_runner.py",
            implementation_file=impl, cycle_number=1,
        )

    def _pod(self, tmp_path, package_layout=True):
        worker = MagicMock()
        worker.generate_test.return_value = "def test_x():\n    assert True\n"
        orchestrator = MagicMock()
        orchestrator.pulse.return_value = PhaseResult(passed=False, output="fails", error=None)
        return PythonLanguagePod(worker, tmp_path, orchestrator, package_layout=package_layout)

    def test_red_pulse_keys_are_project_relative_and_include_the_package_tree(self, tmp_path):
        s = self._project(tmp_path)
        pod = self._pod(tmp_path)
        pod.run_red(s)
        keys = set(pod._orchestrator.pulse.call_args[0][0])
        assert {"src/__init__.py", "src/agents/module.py", "src/core/module.py",
                "src/agents/runner.py", "tests/test_runner.py", "tests/conftest.py"} <= keys
        assert not any("attempts" in k for k in keys)

    def test_test_import_and_worker_spec_use_the_dotted_path(self, tmp_path):
        s = self._project(tmp_path)
        pod = self._pod(tmp_path)
        pod.run_red(s)
        worker_spec = pod._worker.generate_test.call_args[0][0]
        assert worker_spec.module_import_path == "src.agents.runner"
        pulsed_test = pod._orchestrator.pulse.call_args[0][0]["tests/test_runner.py"]
        assert pulsed_test.startswith("from src.agents.runner import *")

    def test_flat_layout_is_unchanged(self, tmp_path):
        s = self._project(tmp_path)
        pod = self._pod(tmp_path, package_layout=False)
        pod.run_red(s)
        keys = set(pod._orchestrator.pulse.call_args[0][0])
        assert "test_runner.py" in keys and "runner.py" in keys
        assert pod._worker.generate_test.call_args[0][0].module_import_path is None


class TestPackageLayoutSourceRoot:
    """Package layout follows the configured source root (`src_dir:` in
    .ace/config.yaml), not a hardcoded src/ -- e.g. ACE's own acezero/."""

    def _project(self, tmp_path):
        pkg = tmp_path / "pkg"
        (pkg / "agents").mkdir(parents=True)
        (tmp_path / "tests").mkdir()
        (pkg / "__init__.py").write_text("")
        (pkg / "agents" / "__init__.py").write_text("")
        (pkg / "agents" / "helper.py").write_text("from pkg.agents.runner import run\n")
        (tmp_path / "other").mkdir()
        (tmp_path / "other" / "stray.py").write_text("X = 1\n")
        impl = pkg / "agents" / "runner.py"
        impl.write_text("def run():\n    return 1\n")
        return PodSpec(
            feature_requirement="r", test_file=tmp_path / "tests" / "test_runner.py",
            implementation_file=impl, cycle_number=1,
        )

    def _pod(self, tmp_path, src_dir):
        worker = MagicMock()
        worker.generate_test.return_value = "def test_x():\n    assert True\n"
        orchestrator = MagicMock()
        orchestrator.pulse.return_value = PhaseResult(passed=False, output="fails", error=None)
        return PythonLanguagePod(
            worker, tmp_path, orchestrator, package_layout=True, src_dir=src_dir,
        )

    def test_pulse_stages_the_configured_package_tree(self, tmp_path):
        s = self._project(tmp_path)
        pod = self._pod(tmp_path, tmp_path / "pkg")
        pod.run_red(s)
        keys = set(pod._orchestrator.pulse.call_args[0][0])
        assert {"pkg/__init__.py", "pkg/agents/__init__.py", "pkg/agents/helper.py",
                "pkg/agents/runner.py", "tests/test_runner.py"} <= keys
        assert "other/stray.py" not in keys

    def test_import_path_is_dotted_from_the_project_root(self, tmp_path):
        s = self._project(tmp_path)
        pod = self._pod(tmp_path, tmp_path / "pkg")
        pod.run_red(s)
        assert pod._worker.generate_test.call_args[0][0].module_import_path == "pkg.agents.runner"
        pulsed_test = pod._orchestrator.pulse.call_args[0][0]["tests/test_runner.py"]
        assert pulsed_test.startswith("from pkg.agents.runner import *")

    def test_callers_are_scanned_from_the_configured_root(self, tmp_path):
        s = self._project(tmp_path)
        pod = self._pod(tmp_path, tmp_path / "pkg")
        callers = pod._callers_of([s.implementation_file])
        assert [c.relative_to(tmp_path).as_posix() for c in callers] == ["pkg/agents/helper.py"]

    def test_no_src_dir_still_means_src(self, tmp_path):
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "a.py").write_text("A = 1\n")
        (tmp_path / "pkg").mkdir()
        (tmp_path / "pkg" / "b.py").write_text("B = 1\n")
        pod = PythonLanguagePod(MagicMock(), tmp_path, MagicMock(), package_layout=True)
        assert set(pod._package_files(set())) == {"src/a.py"}


def test_ensure_test_import_dotted_requires_the_full_module_path():
    from acezero.agents.python_language_pod import _ensure_test_import

    other = "from src.storage.schemas import DeltaBullet\n"
    assert _ensure_test_import(other, "src.agents.runner").startswith("from src.agents.runner import *")
    own = "from src.agents.runner import run\n"
    assert _ensure_test_import(own, "src.agents.runner") == own


# ---------------------------------------------------------------------------
# Import filter baseline: imports already on disk are not re-judged
# (features/import_filter_baseline.feature follow-up). Before this, an
# --edit of src/cli/main.py, which has `import sys`, failed every GREEN.
# ---------------------------------------------------------------------------

class TestImportFilterBaseline:
    def test_red_keeps_a_blocked_import_the_test_file_already_has(self, tmp_path):
        pod = make_pod(tmp_path)
        s = spec(tmp_path)
        s.test_file.parent.mkdir(parents=True, exist_ok=True)
        s.test_file.write_text("import shutil\n\ndef test_old(): pass\n")
        pod._worker.generate_test.side_effect = (
            lambda *a, **kw: (
                "import shutil\n\ndef test_old(): pass\n\n"
                "def test_foo(): assert shutil.which('x') is None\n"
            )
        )
        pod.run_red(s)
        pod._orchestrator.pulse.assert_called()

    def test_green_keeps_a_blocked_import_the_module_already_has(self, tmp_path):
        pod = make_pod(tmp_path)
        s = spec(tmp_path)
        s.implementation_file.parent.mkdir(parents=True, exist_ok=True)
        s.implementation_file.write_text("import sys\n\ndef foo(): pass\n")
        pod._worker.generate_implementation.side_effect = (
            lambda *a, **kw: "import sys\n\ndef foo():\n    return sys.argv\n"
        )
        result = pod.run_green(s)
        assert result.passed

    def test_refactor_keeps_a_blocked_import_the_module_already_has(self, tmp_path):
        pod = make_pod(tmp_path)
        s = spec(tmp_path)
        s.implementation_file.parent.mkdir(parents=True, exist_ok=True)
        s.implementation_file.write_text("import sys\n\ndef foo(): pass\n")
        pod._worker.generate_refactor.return_value = "import sys\n\ndef foo():\n    return None\n"
        result = pod.run_refactor(s)
        assert result.passed

    def test_multi_file_green_judges_each_file_against_its_own_baseline(self, tmp_path):
        s = make_multi_file_spec(tmp_path)
        _write_multi_file_targets(s)
        s.extra_target_files[0].write_text("import sys\n\nclass E:\n    OLD = 1\n")
        pod = make_multi_file_pod(tmp_path)
        assert pod.run_green(s).passed

    def test_multi_file_green_still_rejects_a_newly_added_blocked_import(self, tmp_path):
        s = make_multi_file_spec(tmp_path)
        _write_multi_file_targets(s)
        pod = make_multi_file_pod(tmp_path)
        pod._worker.generate_multi_file_patch.side_effect = lambda *a, **kw: (
            "### FILE: schemas.py\n<<<<<<< SEARCH\nclass E:\n=======\nimport subprocess\n\nclass E:\n>>>>>>> REPLACE"
        )
        result = pod.run_green(s)
        assert not result.passed
        assert result.error.startswith("ForbiddenImport (")
        assert "subprocess" in result.error


class TestRefactorScope:
    """features/refactor_scope.feature: the cycle-start snapshot is taken on
    every GREEN path, multi-file included (ACE's build only recorded it on
    the single-file pass)."""

    def test_multi_file_green_limits_the_following_refactor(self, tmp_path):
        s = make_multi_file_spec(tmp_path)
        _write_multi_file_targets(s)
        s.implementation_file.write_text("def foo():\n    return 1\n\ndef bar():\n    return 0\n")
        pod = make_multi_file_pod(tmp_path)
        assert pod.run_green(s).passed  # foo: return 1 -> return 2

        pod._worker.generate_refactor.return_value = (
            "def foo():\n    return 2\n\ndef bar():\n    zero = 0\n    return zero\n"
        )
        pod._use_patch_mode = False
        result = pod.run_refactor(s)

        assert result.passed
        assert "touched code outside this cycle's change: bar" in result.output
        assert "return 0" in s.implementation_file.read_text()
