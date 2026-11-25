# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for WorkerAgent and PythonLanguagePod (acezero-eyd)."""
from dataclasses import replace
from unittest.mock import MagicMock

from acezero.agents.language_pod import LanguagePod, PhaseResult, PodSpec
from acezero.agents.worker_agent import WorkerAgent

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _llm(content="def test_foo(): pass", tokens=80):
    client = MagicMock()
    client.generate.return_value = {
        "content": content,
        "tokens_used": tokens,
        "latency_ms": 20,
        "model": "gpt-4o",
    }
    return client


def _spec(tmp_path, cycle=1):
    return PodSpec(
        feature_requirement="Process an order",
        test_file=tmp_path / "test_order.py",
        implementation_file=tmp_path / "order.py",
        cycle_number=cycle,
    )


def _captured_prompt(worker):
    """Return the prompt string passed to the last generate() call."""
    return worker.llm_client.generate.call_args[0][0]


# ---------------------------------------------------------------------------
# WorkerAgent — generate_test
# ---------------------------------------------------------------------------

class TestGenerateTest:
    def test_returns_string(self, tmp_path):
        w = WorkerAgent(_llm())
        assert isinstance(w.generate_test(_spec(tmp_path)), str)

    def test_calls_llm_once(self, tmp_path):
        client = _llm()
        w = WorkerAgent(client)
        w.generate_test(_spec(tmp_path))
        client.generate.assert_called_once()

    def test_prompt_includes_feature_requirement(self, tmp_path):
        w = WorkerAgent(_llm())
        w.generate_test(_spec(tmp_path))
        assert "Process an order" in _captured_prompt(w)

    def test_prompt_includes_existing_code_when_provided(self, tmp_path):
        w = WorkerAgent(_llm())
        w.generate_test(_spec(tmp_path), existing_code="def test_existing(): pass")
        assert "test_existing" in _captured_prompt(w)

    def test_prompt_excludes_existing_code_section_when_empty(self, tmp_path):
        w = WorkerAgent(_llm())
        w.generate_test(_spec(tmp_path), existing_code="")
        prompt = _captured_prompt(w)
        assert "Existing tests" not in prompt

    def test_strips_markdown_fences_from_response(self, tmp_path):
        w = WorkerAgent(_llm(content="```python\ndef test_foo(): pass\n```"))
        result = w.generate_test(_spec(tmp_path))
        assert result == "def test_foo(): pass"

    def test_prompt_warns_about_blocked_sandbox_imports(self, tmp_path):
        w = WorkerAgent(_llm())
        w.generate_test(_spec(tmp_path))
        prompt = _captured_prompt(w)
        assert "os" in prompt and "subprocess" in prompt and "pathlib.Path" in prompt

    def test_prompt_states_the_flat_import_convention_for_this_module(self, tmp_path):
        # Neither prompt builder used to state any import convention for
        # sibling modules at all, so the model guessed -- often a `src.`-
        # qualified path that doesn't exist in this project's flat layout,
        # failing every GREEN at pytest collection with no way to recover
        # since the same guess just repeats.
        w = WorkerAgent(_llm())
        w.generate_test(_spec(tmp_path))
        prompt = _captured_prompt(w)
        assert "from order import" in prompt
        assert "from src.order import" in prompt  # named as the wrong example
        assert "flat" in prompt.lower()

    def test_prompt_includes_dependency_context_when_set(self, tmp_path):
        # #76: the iterative path previously gave the model no
        # dependency-API information at all, not even top-level import
        # names -- ProjectBuilder now renders this once per module and
        # threads it through PodSpec.
        w = WorkerAgent(_llm())
        spec = replace(_spec(tmp_path), dependency_context="DiscoveryTree.attach(parent_id: str) -> DiscoveryTree")
        w.generate_test(spec)
        assert "DiscoveryTree.attach(parent_id: str) -> DiscoveryTree" in _captured_prompt(w)

    def test_prompt_excludes_dependency_context_section_when_unset(self, tmp_path):
        w = WorkerAgent(_llm())
        w.generate_test(_spec(tmp_path))
        assert "sibling modules" not in _captured_prompt(w)


# ---------------------------------------------------------------------------
# WorkerAgent — generate_implementation
# ---------------------------------------------------------------------------

class TestGenerateImplementation:
    def test_returns_string(self, tmp_path):
        w = WorkerAgent(_llm(content="def process(): pass"))
        assert isinstance(w.generate_implementation(_spec(tmp_path)), str)

    def test_prompt_includes_feature_requirement(self, tmp_path):
        w = WorkerAgent(_llm())
        w.generate_implementation(_spec(tmp_path))
        assert "Process an order" in _captured_prompt(w)

    def test_prompt_includes_error_output_when_provided(self, tmp_path):
        w = WorkerAgent(_llm())
        w.generate_implementation(_spec(tmp_path), error_output="AssertionError: expected 1 got 0")
        assert "AssertionError" in _captured_prompt(w)

    def test_prompt_excludes_error_section_when_empty(self, tmp_path):
        w = WorkerAgent(_llm())
        w.generate_implementation(_spec(tmp_path))
        assert "Test failure" not in _captured_prompt(w)

    def test_prompt_includes_module_context_when_provided(self, tmp_path):
        w = WorkerAgent(_llm())
        w.generate_implementation(_spec(tmp_path), module_context="def inventory_check() -> bool")
        assert "inventory_check" in _captured_prompt(w)

    def test_prompt_includes_dependency_context_when_set(self, tmp_path):
        # #76: the original #73 failure (hallucinating a method as a free
        # function) was in generated implementation code, not a test --
        # this must reach generate_implementation's prompt, not just RED's.
        w = WorkerAgent(_llm())
        spec = replace(_spec(tmp_path), dependency_context="DiscoveryTree.attach(parent_id: str) -> DiscoveryTree")
        w.generate_implementation(spec)
        assert "DiscoveryTree.attach(parent_id: str) -> DiscoveryTree" in _captured_prompt(w)

    def test_prompt_excludes_dependency_context_section_when_unset(self, tmp_path):
        w = WorkerAgent(_llm())
        w.generate_implementation(_spec(tmp_path))
        assert "sibling modules" not in _captured_prompt(w)

    def test_playbook_bullets_injected_when_manager_set(self, tmp_path):
        pm = MagicMock()
        pm.get_bullets_with_ids.return_value = [("b1", "always validate inputs at boundaries")]
        w = WorkerAgent(_llm(), playbook_manager=pm)
        w.generate_implementation(_spec(tmp_path))
        assert "always validate inputs at boundaries" in _captured_prompt(w)

    def test_no_bullets_section_when_no_playbook(self, tmp_path):
        w = WorkerAgent(_llm())
        w.generate_implementation(_spec(tmp_path))
        assert "Playbook" not in _captured_prompt(w)

    def test_records_last_retrieved_bullet_ids(self, tmp_path):
        pm = MagicMock()
        pm.get_bullets_with_ids.return_value = [("b1", "one"), ("b2", "two")]
        w = WorkerAgent(_llm(), playbook_manager=pm)
        w.generate_implementation(_spec(tmp_path))
        assert w.last_retrieved_bullet_ids == ["b1", "b2"]

    def test_last_retrieved_bullet_ids_empty_when_no_playbook(self, tmp_path):
        w = WorkerAgent(_llm())
        w.generate_implementation(_spec(tmp_path))
        assert w.last_retrieved_bullet_ids == []

    def test_retrieval_service_present_uses_its_apply_list_not_the_full_playbook(self, tmp_path):
        # acezero#66: a configured retrieval_service (CGR3) takes
        # priority over the unconditional get_bullets_with_ids() dump, even
        # when a playbook_manager is ALSO set.
        from acezero.retrieval.schemas import KnowledgeResponse, RankedBullet
        from acezero.storage.schemas import Bullet

        applied_bullet = Bullet(
            id="ctx-001", section="strategies_and_hard_rules", content="use pathlib",
            created_at="2026-01-01T00:00:00", tags=[],
        )
        response = KnowledgeResponse(
            apply=[RankedBullet(bullet=applied_bullet, semantic_score=0.9, context_score=0.8, combined_score=0.85)],
        )
        service = MagicMock()
        service.get_guidance_for_implementation.return_value = response
        pm = MagicMock()
        pm.get_bullets_with_ids.return_value = [("ctx-999", "irrelevant bullet from the full dump")]

        w = WorkerAgent(_llm(), playbook_manager=pm, retrieval_service=service)
        w.generate_implementation(_spec(tmp_path))

        assert w.last_retrieved_bullet_ids == ["ctx-001"]
        assert "use pathlib" in _captured_prompt(w)
        assert "irrelevant bullet from the full dump" not in _captured_prompt(w)
        pm.get_bullets_with_ids.assert_not_called()

    def test_retrieval_service_passes_the_feature_requirement_as_the_query(self, tmp_path):
        from acezero.retrieval.schemas import KnowledgeResponse

        service = MagicMock()
        service.get_guidance_for_implementation.return_value = KnowledgeResponse()
        w = WorkerAgent(_llm(), retrieval_service=service)
        w.generate_implementation(_spec(tmp_path))
        service.get_guidance_for_implementation.assert_called_once()
        args, kwargs = service.get_guidance_for_implementation.call_args
        assert args[0] == "Process an order"

    def test_retrieval_service_receives_a_populated_retrieval_context(self, tmp_path):
        # acezero#66 gap 2: context=None meant CGR3's team/tech_stack/
        # project scoring dimensions (acezero/retrieval/context_scorer.py) never
        # had anything real to score against.
        from acezero.retrieval.schemas import KnowledgeResponse, RetrievalContext

        service = MagicMock()
        service.get_guidance_for_implementation.return_value = KnowledgeResponse()
        w = WorkerAgent(
            _llm(), retrieval_service=service,
            team_id="payments", project_id="checkout-svc", project_path="/repo/checkout-svc",
        )
        w.generate_implementation(_spec(tmp_path))
        _, kwargs = service.get_guidance_for_implementation.call_args
        context = kwargs["context"]
        assert isinstance(context, RetrievalContext)
        assert context.team_id == "payments"
        assert context.project_id == "checkout-svc"
        assert context.project_path == "/repo/checkout-svc"
        assert context.tech_stack == {"language": "python", "testing": "pytest"}

    def test_retrieval_context_fields_default_to_none_when_not_configured(self, tmp_path):
        from acezero.retrieval.schemas import KnowledgeResponse

        service = MagicMock()
        service.get_guidance_for_implementation.return_value = KnowledgeResponse()
        w = WorkerAgent(_llm(), retrieval_service=service)
        w.generate_implementation(_spec(tmp_path))
        _, kwargs = service.get_guidance_for_implementation.call_args
        context = kwargs["context"]
        assert context.team_id is None
        assert context.project_id is None
        assert context.project_path is None

    def test_retrieval_service_empty_apply_is_a_real_answer_not_a_fallback_trigger(self, tmp_path):
        # CGR3 running and finding nothing applicable is meaningful --
        # must NOT silently fall back to dumping the whole playbook.
        from acezero.retrieval.schemas import KnowledgeResponse

        service = MagicMock()
        service.get_guidance_for_implementation.return_value = KnowledgeResponse(apply=[])
        pm = MagicMock()
        pm.get_bullets_with_ids.return_value = [("ctx-999", "should not be used")]

        w = WorkerAgent(_llm(), playbook_manager=pm, retrieval_service=service)
        w.generate_implementation(_spec(tmp_path))

        assert w.last_retrieved_bullet_ids == []
        assert "should not be used" not in _captured_prompt(w)
        pm.get_bullets_with_ids.assert_not_called()

    def test_retrieval_service_failure_falls_back_to_the_full_playbook_dump(self, tmp_path):
        service = MagicMock()
        service.get_guidance_for_implementation.side_effect = RuntimeError("embedding service down")
        pm = MagicMock()
        pm.get_bullets_with_ids.return_value = [("ctx-1", "fallback bullet")]

        w = WorkerAgent(_llm(), playbook_manager=pm, retrieval_service=service)
        w.generate_implementation(_spec(tmp_path))

        # Guidance is still given, but the dump isn't a CGR3 selection, so its
        # ids aren't recorded for per-bullet feedback (#95).
        assert w.last_retrieved_bullet_ids == []
        assert "fallback bullet" in _captured_prompt(w)

    def test_no_retrieval_service_configured_uses_the_full_playbook_dump_unchanged(self, tmp_path):
        # Backward compatibility: retrieval_service defaults to None, so
        # every existing caller that never sets it keeps today's behavior.
        pm = MagicMock()
        pm.get_bullets_with_ids.return_value = [("ctx-1", "the old behavior")]
        w = WorkerAgent(_llm(), playbook_manager=pm)
        w.generate_implementation(_spec(tmp_path))
        assert "the old behavior" in _captured_prompt(w)

    def test_prompt_warns_about_blocked_sandbox_imports(self, tmp_path):
        w = WorkerAgent(_llm())
        w.generate_implementation(_spec(tmp_path))
        assert "SANDBOX:" in _captured_prompt(w)

    def test_prompt_states_the_flat_import_convention_for_this_module(self, tmp_path):
        w = WorkerAgent(_llm())
        w.generate_implementation(_spec(tmp_path))
        prompt = _captured_prompt(w)
        assert "from order import" in prompt
        assert "from src.order import" in prompt  # named as the wrong example
        assert "flat" in prompt.lower()

    def test_no_existing_code_prompts_a_fresh_implementation(self, tmp_path):
        w = WorkerAgent(_llm())
        w.generate_implementation(_spec(tmp_path))
        prompt = _captured_prompt(w)
        assert "minimal implementation" in prompt
        assert "Existing module" not in prompt

    def test_existing_code_prompts_an_extension_not_a_rewrite(self, tmp_path):
        w = WorkerAgent(_llm())
        w.generate_implementation(
            _spec(tmp_path),
            existing_code="import json\n\ndef parse(s):\n    return json.loads(s)\n",
        )
        prompt = _captured_prompt(w)
        assert "Extend the EXISTING module" in prompt
        assert "do NOT rewrite it" in prompt
        assert "def parse(s):" in prompt  # the current code is shown

    def test_context_map_queried_with_failing_test_ids(self, tmp_path):
        cm = MagicMock()
        sig = MagicMock()
        sig.format_compact.return_value = "def process_order(cart: Cart) -> Order"
        cm.nodes_relevant_to.return_value = [sig]

        w = WorkerAgent(_llm(), context_map=cm)
        w.generate_implementation(
            _spec(tmp_path),
            failing_test_ids=["test_order.py::test_process_order"],
        )
        cm.nodes_relevant_to.assert_called_once_with(["test_order.py::test_process_order"])
        assert "process_order" in _captured_prompt(w)

    def test_context_map_skipped_when_no_failing_test_ids(self, tmp_path):
        cm = MagicMock()
        w = WorkerAgent(_llm(), context_map=cm)
        w.generate_implementation(_spec(tmp_path))
        cm.nodes_relevant_to.assert_not_called()


# ---------------------------------------------------------------------------
# WorkerAgent — generate_refactor
# ---------------------------------------------------------------------------

class TestGenerateRefactor:
    def test_returns_string(self, tmp_path):
        w = WorkerAgent(_llm(content="def process(): return True"))
        assert isinstance(w.generate_refactor(_spec(tmp_path)), str)

    def test_calls_llm_once(self, tmp_path):
        client = _llm()
        w = WorkerAgent(client)
        w.generate_refactor(_spec(tmp_path))
        client.generate.assert_called_once()

    def test_prompt_includes_current_code_when_provided(self, tmp_path):
        w = WorkerAgent(_llm())
        w.generate_refactor(_spec(tmp_path), current_code="def process(): return 1")
        assert "def process(): return 1" in _captured_prompt(w)

    def test_prompt_includes_feature_requirement(self, tmp_path):
        w = WorkerAgent(_llm())
        w.generate_refactor(_spec(tmp_path))
        assert "Process an order" in _captured_prompt(w)

    def test_prompt_states_the_flat_import_convention_for_this_module(self, tmp_path):
        w = WorkerAgent(_llm())
        w.generate_refactor(_spec(tmp_path))
        prompt = _captured_prompt(w)
        assert "from order import" in prompt
        assert "flat" in prompt.lower()


# ---------------------------------------------------------------------------
# WorkerAgent — generate_patch (#53 diff-based-editing follow-up)
# ---------------------------------------------------------------------------

_SR_BLOCK = "<<<<<<< SEARCH\nreturn 1\n=======\nreturn 2\n>>>>>>> REPLACE"


class TestGeneratePatch:
    def test_returns_raw_content_not_code_extracted(self, tmp_path):
        """Unlike generate_test/generate_implementation/generate_refactor,
        the payload is SEARCH/REPLACE markers, not a source file -- it must
        come back verbatim, not run through the ```python fence extractor."""
        w = WorkerAgent(_llm(content=_SR_BLOCK))
        result = w.generate_patch(_spec(tmp_path), existing_code="def foo():\n    return 1\n")
        assert result == _SR_BLOCK

    def test_calls_llm_once(self, tmp_path):
        client = _llm(content=_SR_BLOCK)
        w = WorkerAgent(client)
        w.generate_patch(_spec(tmp_path), existing_code="def foo():\n    return 1\n")
        client.generate.assert_called_once()

    def test_prompt_includes_existing_code(self, tmp_path):
        w = WorkerAgent(_llm(content=_SR_BLOCK))
        w.generate_patch(_spec(tmp_path), existing_code="def foo():\n    return 1\n")
        assert "def foo():\n    return 1" in _captured_prompt(w)

    def test_prompt_includes_error_output_when_provided(self, tmp_path):
        w = WorkerAgent(_llm(content=_SR_BLOCK))
        w.generate_patch(
            _spec(tmp_path), existing_code="x = 1", error_output="AssertionError: boom",
        )
        assert "AssertionError: boom" in _captured_prompt(w)

    def test_prompt_includes_test_code_when_provided(self, tmp_path):
        w = WorkerAgent(_llm(content=_SR_BLOCK))
        w.generate_patch(_spec(tmp_path), existing_code="x = 1", test_code="def test_x(): assert x == 1")
        assert "def test_x(): assert x == 1" in _captured_prompt(w)

    def test_prompt_instructs_search_replace_format_not_whole_file(self, tmp_path):
        w = WorkerAgent(_llm(content=_SR_BLOCK))
        w.generate_patch(_spec(tmp_path), existing_code="x = 1")
        prompt = _captured_prompt(w)
        assert "SEARCH/REPLACE" in prompt
        assert "do NOT output the whole file" in prompt

    def test_prompt_includes_dependency_context_when_set(self, tmp_path):
        w = WorkerAgent(_llm(content=_SR_BLOCK))
        spec = replace(_spec(tmp_path), dependency_context="DiscoveryTree.attach(parent_id: str) -> DiscoveryTree")
        w.generate_patch(spec, existing_code="x = 1")
        assert "DiscoveryTree.attach(parent_id: str) -> DiscoveryTree" in _captured_prompt(w)

    def test_prompt_excludes_dependency_context_section_when_unset(self, tmp_path):
        w = WorkerAgent(_llm(content=_SR_BLOCK))
        w.generate_patch(_spec(tmp_path), existing_code="x = 1")
        assert "sibling modules" not in _captured_prompt(w)

    def test_prompt_states_the_flat_import_convention_for_this_module(self, tmp_path):
        w = WorkerAgent(_llm(content=_SR_BLOCK))
        w.generate_patch(_spec(tmp_path), existing_code="x = 1")
        prompt = _captured_prompt(w)
        assert "from order import" in prompt
        assert "flat" in prompt.lower()

    def test_prompt_includes_playbook_bullets(self, tmp_path):
        pm = MagicMock()
        pm.get_bullets_with_ids.return_value = [("b1", "always validate input")]
        w = WorkerAgent(_llm(content=_SR_BLOCK), playbook_manager=pm)
        w.generate_patch(_spec(tmp_path), existing_code="x = 1")
        assert "always validate input" in _captured_prompt(w)


# ---------------------------------------------------------------------------
# WorkerAgent — generate_multi_file_patch (acezero#64)
# ---------------------------------------------------------------------------

_MULTI_FILE_SR_BLOCK = (
    "### FILE: schemas.py\n"
    "<<<<<<< SEARCH\n"
    "    OLD = \"old\"\n"
    "=======\n"
    "    OLD = \"old\"\n"
    "    NEW = \"new\"\n"
    ">>>>>>> REPLACE"
)


class TestGenerateMultiFilePatch:
    def test_returns_raw_content_not_code_extracted(self, tmp_path):
        w = WorkerAgent(_llm(content=_MULTI_FILE_SR_BLOCK))
        result = w.generate_multi_file_patch(
            _spec(tmp_path), existing_by_file={"schemas.py": "class E:\n    OLD = \"old\"\n"},
        )
        assert result == _MULTI_FILE_SR_BLOCK

    def test_calls_llm_once(self, tmp_path):
        client = _llm(content=_MULTI_FILE_SR_BLOCK)
        w = WorkerAgent(client)
        w.generate_multi_file_patch(
            _spec(tmp_path), existing_by_file={"schemas.py": "class E:\n    OLD = \"old\"\n"},
        )
        client.generate.assert_called_once()

    def test_prompt_includes_every_files_existing_content(self, tmp_path):
        w = WorkerAgent(_llm(content=_MULTI_FILE_SR_BLOCK))
        w.generate_multi_file_patch(
            _spec(tmp_path),
            existing_by_file={
                "schemas.py": "class E:\n    OLD = \"old\"\n",
                "manager.py": "def use_it():\n    pass\n",
            },
        )
        prompt = _captured_prompt(w)
        assert "class E:" in prompt
        assert "def use_it():" in prompt
        assert "schemas.py" in prompt
        assert "manager.py" in prompt

    def test_prompt_includes_error_output_when_provided(self, tmp_path):
        w = WorkerAgent(_llm(content=_MULTI_FILE_SR_BLOCK))
        w.generate_multi_file_patch(
            _spec(tmp_path), existing_by_file={"a.py": "x = 1"}, error_output="AssertionError: boom",
        )
        assert "AssertionError: boom" in _captured_prompt(w)

    def test_prompt_includes_test_code_when_provided(self, tmp_path):
        w = WorkerAgent(_llm(content=_MULTI_FILE_SR_BLOCK))
        w.generate_multi_file_patch(
            _spec(tmp_path), existing_by_file={"a.py": "x = 1"}, test_code="def test_x(): assert x == 1",
        )
        assert "def test_x(): assert x == 1" in _captured_prompt(w)

    def test_prompt_instructs_file_marker_format(self, tmp_path):
        w = WorkerAgent(_llm(content=_MULTI_FILE_SR_BLOCK))
        w.generate_multi_file_patch(_spec(tmp_path), existing_by_file={"a.py": "x = 1"})
        prompt = _captured_prompt(w)
        assert "### FILE:" in prompt
        assert "SEARCH/REPLACE" in prompt
        assert "do NOT output whole files" in prompt

    def test_prompt_includes_playbook_bullets(self, tmp_path):
        pm = MagicMock()
        pm.get_bullets_with_ids.return_value = [("b1", "always validate input")]
        w = WorkerAgent(_llm(content=_MULTI_FILE_SR_BLOCK), playbook_manager=pm)
        w.generate_multi_file_patch(_spec(tmp_path), existing_by_file={"a.py": "x = 1"})
        assert "always validate input" in _captured_prompt(w)


# ---------------------------------------------------------------------------
# PythonLanguagePod (worker + orchestrator construction)
# ---------------------------------------------------------------------------

class TestPythonLanguagePodFromWorker:
    def _make_pod(self, tmp_path, content="def test_foo(): pass", green_passed=True):
        from acezero.agents.python_language_pod import PythonLanguagePod
        worker = WorkerAgent(_llm(content=content))
        orchestrator = MagicMock()
        # RED: pytest fails (correct TDD), no security error → test file committed
        # GREEN: pytest passes → impl file committed
        orchestrator.pulse.return_value = PhaseResult(
            passed=green_passed,
            output="1 passed" if green_passed else "FAILED",
            error=None,
        )
        return PythonLanguagePod(worker, project_root=tmp_path, orchestrator=orchestrator), worker

    def test_isinstance_language_pod(self, tmp_path):
        pod, _ = self._make_pod(tmp_path)
        assert isinstance(pod, LanguagePod)

    def test_run_red_returns_phase_result(self, tmp_path):
        pod, _ = self._make_pod(tmp_path, green_passed=False)
        result = pod.run_red(_spec(tmp_path))
        assert isinstance(result, PhaseResult)

    def test_run_red_writes_test_file(self, tmp_path):
        pod, _ = self._make_pod(tmp_path, green_passed=False)
        s = _spec(tmp_path)
        pod.run_red(s)
        assert s.test_file.exists()

    def test_run_green_returns_phase_result(self, tmp_path):
        pod, _ = self._make_pod(tmp_path, content="def process(): pass", green_passed=True)
        result = pod.run_green(_spec(tmp_path))
        assert isinstance(result, PhaseResult)

    def test_run_green_writes_implementation_file(self, tmp_path):
        pod, _ = self._make_pod(tmp_path, content="def process(): pass", green_passed=True)
        s = _spec(tmp_path)
        pod.run_green(s)
        assert s.implementation_file.exists()

    def _pod_with_captured_llm(self, tmp_path):
        """A pod whose LLM mock we can still inspect after the pod's
        UsageMeter wrapper reassigns llm_client.generate."""
        from acezero.agents.python_language_pod import PythonLanguagePod
        client = _llm(content="def process(): pass")
        original_generate = client.generate  # grab before the pod wraps it
        orch = MagicMock()
        orch.pulse.return_value = PhaseResult(passed=True, output="1 passed", error=None)
        pod = PythonLanguagePod(WorkerAgent(client), project_root=tmp_path, orchestrator=orch)
        return pod, original_generate

    def test_run_green_feeds_the_existing_impl_into_the_prompt(self, tmp_path):
        pod, generate = self._pod_with_captured_llm(tmp_path)
        s = _spec(tmp_path)
        s.implementation_file.write_text("import math\n\ndef area(r):\n    return math.pi * r * r\n")
        pod.run_green(s)
        prompt = generate.call_args[0][0]
        assert "def area(r):" in prompt
        assert "Extend the EXISTING module" in prompt

    def test_run_green_no_prior_impl_prompts_fresh(self, tmp_path):
        pod, generate = self._pod_with_captured_llm(tmp_path)
        pod.run_green(_spec(tmp_path))  # no impl file on disk yet
        prompt = generate.call_args[0][0]
        assert "Existing module" not in prompt

    def test_run_refactor_returns_phase_result(self, tmp_path):
        pod, _ = self._make_pod(tmp_path, green_passed=True)
        result = pod.run_refactor(_spec(tmp_path))
        assert isinstance(result, PhaseResult)

    def test_token_usage_tracks_llm_calls(self, tmp_path):
        from acezero.agents.language_pod import TokenUsage
        pod, _ = self._make_pod(tmp_path, green_passed=False)
        pod.run_red(_spec(tmp_path, cycle=1))
        usage = pod.token_usage()
        assert len(usage) == 1
        assert isinstance(usage[0], TokenUsage)
        assert usage[0].input_tokens == 80


# ---------------------------------------------------------------------------
# #97: prompts read only the run's own playbook
# ---------------------------------------------------------------------------

class TestPlaybookScoping:
    def _manager(self, tmp_path):
        from acezero.playbook.manager import PlaybookManager
        from acezero.storage.schemas import BulletCreate

        pm = PlaybookManager(storage_path=str(tmp_path / "playbooks"))
        for pb in ("mine", "other"):
            pm.get_or_create_playbook(pb)
            for section in ("strategies_and_hard_rules", "test_assertion_rules"):
                pm.add_bullet(pb, BulletCreate(section=section, content=f"{pb} {section} rule"))
        return pm

    def test_green_prompt_has_only_this_playbooks_strategies(self, tmp_path):
        w = WorkerAgent(_llm(), playbook_manager=self._manager(tmp_path), playbook_id="mine")
        w.generate_implementation(_spec(tmp_path))
        prompt = _captured_prompt(w)
        assert "mine strategies_and_hard_rules rule" in prompt
        assert "other strategies_and_hard_rules rule" not in prompt

    def test_red_prompt_has_only_this_playbooks_test_rules(self, tmp_path):
        w = WorkerAgent(_llm(), playbook_manager=self._manager(tmp_path), playbook_id="mine")
        w.generate_test(_spec(tmp_path))
        prompt = _captured_prompt(w)
        assert "mine test_assertion_rules rule" in prompt
        assert "other test_assertion_rules rule" not in prompt

    def test_without_playbook_id_every_playbook_is_still_read(self, tmp_path):
        w = WorkerAgent(_llm(), playbook_manager=self._manager(tmp_path))
        w.generate_implementation(_spec(tmp_path))
        prompt = _captured_prompt(w)
        assert "mine strategies_and_hard_rules rule" in prompt
        assert "other strategies_and_hard_rules rule" in prompt


def test_multi_file_patch_prompt_outlines_python_file_before_existing_text(tmp_path):
    client = MagicMock()
    client.generate.return_value = {"content": ""}
    worker = WorkerAgent(client)

    worker.generate_multi_file_patch(
        _spec(tmp_path),
        existing_by_file={
            "runner.py": "class Runner:\n    def run_a(self):\n        return 1\n",
            "notes.md": "# Notes\n",
        },
    )

    prompt = _captured_prompt(worker)
    outline = (
        "Outline of runner.py (each def and class, with its lines):\n"
        "class Runner  (lines 1-3)\n"
        "  def run_a  (lines 2-3)\n"
    )
    assert outline in prompt
    assert prompt.index(outline) < prompt.index("Existing file (runner.py):")
    assert "Outline of notes.md" not in prompt


def test_multi_file_patch_prompt_outlines_class_without_methods_but_not_constant_file(tmp_path):
    client = MagicMock()
    client.generate.return_value = {"content": ""}
    worker = WorkerAgent(client)

    worker.generate_multi_file_patch(
        _spec(tmp_path),
        existing_by_file={
            "runner.py": "class Runner:\n    pass\n",
            "settings.py": "X = 1\n",
        },
    )

    prompt = _captured_prompt(worker)
    assert "Outline of runner.py" in prompt
    assert "Outline of settings.py" not in prompt
    assert "Existing file (settings.py):" in prompt


def test_multi_file_patch_prompt_places_scoped_search_rule_after_minimal_block_rule(tmp_path):
    client = MagicMock()
    client.generate.return_value = {"content": ""}
    worker = WorkerAgent(client)

    worker.generate_multi_file_patch(
        _spec(tmp_path),
        existing_by_file={"runner.py": "class Runner:\n    pass\n"},
    )

    prompt = _captured_prompt(worker)
    rule = "- If the lines you SEARCH for could appear in more than one def or class, put '### IN: <name>' on the line before '<<<<<<< SEARCH', with <name> from that file's outline (e.g. Runner.run_b); the SEARCH is then matched only inside it."
    assert rule in prompt
    assert prompt.index("- Keep each block minimal") < prompt.index(rule)


def test_multi_file_patch_prompt_marks_class_and_ran_method(tmp_path):
    client = MagicMock()
    client.generate.return_value = {"content": ""}
    worker = WorkerAgent(client)

    worker.generate_multi_file_patch(
        _spec(tmp_path),
        existing_by_file={
            "runner.py": "class Runner:\n    def run_a(self):\n        return 1\n    def run_b(self):\n        return 2\n"
        },
        ran_by_file={"runner.py": {"Runner.run_b"}},
    )

    prompt = _captured_prompt(worker)
    assert (
        "class Runner  (lines 1-5)  [ran by the failing test]\n"
        "  def run_a  (lines 2-3)\n"
        "  def run_b  (lines 4-5)  [ran by the failing test]\n"
    ) in prompt


def test_multi_file_patch_prompt_explains_ran_marker_only_when_present(tmp_path):
    client = MagicMock()
    client.generate.return_value = {"content": ""}
    worker = WorkerAgent(client)
    existing_by_file = {
        "runner.py": "class Runner:\n    def run_a(self):\n        return 1\n"
    }

    worker.generate_multi_file_patch(
        _spec(tmp_path),
        existing_by_file=existing_by_file,
        ran_by_file={"runner.py": {"Runner.run_a"}},
    )
    prompt = _captured_prompt(worker)
    rule = "- An outline line marked [ran by the failing test] is a def the failing test called before it failed, or a class holding one."
    assert rule in prompt
    assert prompt.index(
        "- If the lines you SEARCH for could appear in more than one def or class"
    ) < prompt.index(rule)

    worker.generate_multi_file_patch(
        _spec(tmp_path),
        existing_by_file=existing_by_file,
    )
    assert "[ran by the failing test]" not in _captured_prompt(worker)


def test_multi_file_patch_prompt_keeps_new_rules_on_separate_real_lines(tmp_path):
    client = MagicMock()
    client.generate.return_value = {"content": ""}
    worker = WorkerAgent(client)

    worker.generate_multi_file_patch(
        _spec(tmp_path),
        existing_by_file={
            "runner.py": "class Runner:\n    def run_a(self):\n        return 1\n"
        },
        ran_by_file={"runner.py": {"Runner.run_a"}},
    )

    prompt = _captured_prompt(worker)
    assert (
        "on the line before '<<<<<<< SEARCH', with <name> from that file's outline "
        "(e.g. Runner.run_b); the SEARCH is then matched only inside it.\n"
        "- An outline line marked [ran by the failing test] is a def the failing test "
        "called before it failed, or a class holding one.\n"
        "- " in prompt
    )
    assert "\\n" not in prompt


def test_multi_file_patch_prompt_marks_nested_ran_name_without_marking_enclosing_method(tmp_path):
    client = MagicMock()
    client.generate.return_value = {"content": ""}
    worker = WorkerAgent(client)

    worker.generate_multi_file_patch(
        _spec(tmp_path),
        existing_by_file={
            "runner.py": (
                "class Runner:\n"
                "    def _helper(self):\n"
                "        def inner():\n"
                "            return 1\n"
                "        return inner()\n"
            )
        },
        ran_by_file={"runner.py": {"Runner._helper.inner"}},
    )

    prompt = _captured_prompt(worker)
    assert (
        "class Runner  (lines 1-5)  [ran by the failing test]\n"
        "  def _helper  (lines 2-5)\n"
        "    def inner  (lines 3-4)  [ran by the failing test]\n"
    ) in prompt


def test_marked_multi_file_outline_preserves_prompt_and_file_text(tmp_path):
    client = MagicMock()
    client.generate.return_value = {"content": ""}
    worker = WorkerAgent(client)

    worker.generate_multi_file_patch(
        _spec(tmp_path),
        existing_by_file={
            "runner.py": (
                "class Runner:\n"
                "    def run_a(self):\n"
                "        return 1\n"
                "    def run_b(self):\n"
                "        return 2\n"
            )
        },
        ran_by_file={"runner.py": {"Runner.run_b"}},
    )

    prompt = _captured_prompt(worker)
    assert prompt.startswith("Modify the EXISTING files below")
    assert "Existing file (runner.py):" in prompt
    assert prompt.index("Outline of runner.py") < prompt.index("Existing file (runner.py):")


def test_multi_file_patch_prompt_does_not_mark_class_when_only_its_name_ran(tmp_path):
    client = MagicMock()
    client.generate.return_value = {"content": ""}
    worker = WorkerAgent(client)

    worker.generate_multi_file_patch(
        _spec(tmp_path),
        existing_by_file={
            "runner.py": "class Runner:\n    def run_a(self):\n        return 1\n"
        },
        ran_by_file={"runner.py": {"Runner"}},
    )

    prompt = _captured_prompt(worker)
    assert (
        "Outline of runner.py (each def and class, with its lines):\n"
        "class Runner  (lines 1-3)\n"
        "  def run_a  (lines 2-3)\n"
    ) in prompt
    assert "[ran by the failing test]" not in prompt
