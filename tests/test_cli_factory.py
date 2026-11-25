# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for acezero/cli/factory.py -- the sandboxed engine behind `ace tdd`.

build_agent() used to wire AutonomousTDDAgent (host subprocess pytest, direct
writes to the project's real files). It now wires IterativeTDDRunner against
a PythonLanguagePod/PodmanOrchestrator, the same
synthesis loop every ace tdd build runs. These tests check the wiring itself; PodmanRunner/LLMClient
are never exercised for real (no podman/API calls needed to run this file).
"""
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from acezero.agents.iterative_tdd_runner import IterativeTDDRunner
from acezero.agents.podman_orchestrator import PodmanOrchestrator
from acezero.agents.podman_runner import PodmanRunner
from acezero.agents.python_language_pod import PythonLanguagePod
from acezero.cli.config import ProjectConfig
from acezero.cli.factory import TDDRunHandle, build_agent


@pytest.fixture
def config(tmp_path):
    src_dir = tmp_path / "src"
    test_dir = tmp_path / "tests"
    src_dir.mkdir()
    test_dir.mkdir()
    return ProjectConfig(
        project_root=tmp_path,
        test_dir=test_dir,
        src_dir=src_dir,
        playbook_id="test-project",
        max_iterations=5,
    )


class TestBuildAgentWiring:
    def test_returns_tdd_run_handle(self, config):
        handle = build_agent(config)
        assert isinstance(handle, TDDRunHandle)
        assert isinstance(handle.runner, IterativeTDDRunner)

    def test_runner_is_backed_by_a_sandboxed_python_pod(self, config):
        handle = build_agent(config)
        assert isinstance(handle.runner._pod, PythonLanguagePod)
        assert isinstance(handle.runner._pod._orchestrator, PodmanOrchestrator)
        assert isinstance(handle.runner._pod._orchestrator._runner, PodmanRunner)

    def test_handle_dirs_match_config(self, config):
        handle = build_agent(config)
        assert handle.test_dir == config.test_dir
        assert handle.src_dir == config.src_dir

    def test_diff_editing_off_by_default(self, config):
        handle = build_agent(config)
        assert handle.runner._pod._use_patch_mode is False

    def test_diff_editing_true_enables_patch_mode_on_the_pod(self, config):
        config.diff_editing = True
        handle = build_agent(config)
        assert handle.runner._pod._use_patch_mode is True

    def test_cgr3_retrieval_off_by_default(self, config):
        handle = build_agent(config)
        assert handle.runner._pod._worker._retrieval_service is None

    def test_cgr3_retrieval_true_wires_a_real_retrieval_service(self, config):
        from acezero.retrieval.service import InstitutionalKnowledgeService

        config.cgr3_retrieval = True
        handle = build_agent(config)
        service = handle.runner._pod._worker._retrieval_service
        assert isinstance(service, InstitutionalKnowledgeService)
        assert service.default_playbook_id == config.playbook_id

    def test_worker_receives_team_id_project_id_and_project_path(self, config):
        # acezero#66 gap 2: RetrievalContext was never populated with
        # real team_id/tech_stack/project_id -- these are the source fields.
        config.team_id = "payments"
        handle = build_agent(config)
        worker = handle.runner._pod._worker
        assert worker._team_id == "payments"
        assert worker._project_id == config.playbook_id
        assert worker._project_path == str(config.project_root)

    def test_worker_team_id_defaults_to_none(self, config):
        handle = build_agent(config)
        assert handle.runner._pod._worker._team_id is None

    def test_learn_enabled_by_default_wires_reflector_and_curator(self, config):
        handle = build_agent(config)
        kwargs = handle.runner._runner_kwargs
        assert kwargs["reflector"] is not None
        assert kwargs["curator"] is not None

    def test_skip_learn_omits_reflector_and_curator(self, config):
        handle = build_agent(config, skip_learn=True)
        kwargs = handle.runner._runner_kwargs
        assert kwargs["reflector"] is None
        assert kwargs["curator"] is None

    def test_max_iterations_forwarded(self, config):
        handle = build_agent(config)
        assert handle.runner._max_iterations == config.max_iterations

    def test_team_id_forwarded_from_config(self, config):
        config.team_id = "payments"
        handle = build_agent(config)
        assert handle.runner._runner_kwargs["team_id"] == "payments"

    def test_team_id_defaults_to_none(self, config):
        handle = build_agent(config)
        assert handle.runner._runner_kwargs["team_id"] is None

    def test_no_routing_without_candidate_models(self, config):
        handle = build_agent(config)
        assert handle.routing is None

    def test_model_ref_sets_the_runner_model_id(self, config):
        handle = build_agent(config, model_ref="openrouter/qwen/qwen3-coder")
        assert handle.runner._runner_kwargs["model_id"] == "openrouter/qwen/qwen3-coder"

    def test_model_ref_with_bad_provider_raises(self, config):
        with pytest.raises(ValueError, match="unknown provider"):
            build_agent(config, model_ref="qwen/qwen3-coder")

    def test_model_ref_claude_cli_uses_the_local_cli_backend(self, config):
        from acezero.utils.claude_cli_client import ClaudeCliClient
        handle = build_agent(config, model_ref="claude-cli")
        assert isinstance(handle.runner._pod._worker.llm_client, ClaudeCliClient)

    def test_model_ref_claude_cli_with_a_model_picks_it(self, config):
        handle = build_agent(config, model_ref="claude-cli/haiku")
        assert handle.runner._pod._worker.llm_client._model == "haiku"
        assert handle.runner._runner_kwargs["model_id"] == "claude-cli/claude-cli:haiku"

    def test_audit_client_wired(self, config):
        # Parity with AutonomousTDDAgent, which emitted audit events natively.
        from acezero.audit.local_client import LocalAuditClient
        handle = build_agent(config)
        assert isinstance(handle.runner._runner_kwargs["audit_client"], LocalAuditClient)

    def test_redundancy_checker_wired(self, config):
        from acezero.agents.redundancy_checker import RedundancyPreChecker
        handle = build_agent(config)
        assert isinstance(handle.runner._redundancy_checker, RedundancyPreChecker)

    def test_context_map_wired_into_worker(self, config):
        from acezero.utils.context_map import ContextMap
        handle = build_agent(config)
        assert isinstance(handle.runner._pod._worker._context_map, ContextMap)

    def test_context_map_includes_existing_src_files(self, config):
        (config.src_dir / "calculator.py").write_text(
            "def add(a: int, b: int) -> int:\n    return a + b\n"
        )
        handle = build_agent(config)
        cm = handle.runner._pod._worker._context_map
        names = [sig.name for sig in cm.all_signatures()]
        assert "add" in names

    def test_stop_stops_the_orchestrator(self, config):
        handle = build_agent(config)
        handle.orchestrator = MagicMock()
        handle.stop()
        handle.orchestrator.stop.assert_called_once()


class TestBuildFromFeature:
    def _handle_with_stub_runner(self, config):
        stub_runner = MagicMock()
        stub_runner.run.return_value = "fake-result"
        return TDDRunHandle(
            runner=stub_runner,
            orchestrator=MagicMock(),
            test_dir=config.test_dir,
            src_dir=config.src_dir,
        ), stub_runner

    def test_pins_file_paths_from_feature_stem(self, config):
        feature = config.project_root / "login.feature"
        feature.write_text("Feature: User login\n\n  Scenario: ok\n    Given a user\n")
        handle, stub_runner = self._handle_with_stub_runner(config)

        result = handle.build_from_feature(feature)

        assert result == "fake-result"
        _, kwargs = stub_runner.run.call_args
        assert kwargs["test_file"] == config.test_dir / "test_login.py"
        assert kwargs["impl_file"] == config.src_dir / "login.py"

    def test_default_requirement_derived_from_feature_file(self, config):
        feature = config.project_root / "login.feature"
        feature.write_text(
            "Feature: User login\n\n  Scenario: valid creds\n    Given a user\n"
        )
        handle, stub_runner = self._handle_with_stub_runner(config)

        handle.build_from_feature(feature)

        _, kwargs = stub_runner.run.call_args
        assert "User login" in kwargs["requirement"]

    def test_explicit_requirement_overrides_derived_one(self, config):
        feature = config.project_root / "login.feature"
        feature.write_text("Feature: User login\n\n  Scenario: ok\n    Given a user\n")
        handle, stub_runner = self._handle_with_stub_runner(config)

        handle.build_from_feature(feature, requirement="custom override text")

        _, kwargs = stub_runner.run.call_args
        assert kwargs["requirement"] == "custom override text"

    def test_file_paths_for_matches_build_from_feature_pinning(self, config):
        feature = config.project_root / "login.feature"
        handle, _ = self._handle_with_stub_runner(config)
        test_file, impl_file = handle.file_paths_for(feature)
        assert test_file == config.test_dir / "test_login.py"
        assert impl_file == config.src_dir / "login.py"


class TestWithoutTheModelRouter:
    """acezero.broker (the model router) is optional. Core imports it
    only when candidate_models needs routing, and works without it."""

    def test_importing_the_factory_does_not_load_the_broker(self):
        import subprocess
        import sys

        code = (
            "import sys, acezero.cli.factory; "
            "sys.exit(1 if any(m.startswith('acezero.broker') for m in sys.modules) else 0)"
        )
        assert subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).parents[1]).returncode == 0

    def test_one_candidate_is_used_as_is(self, config, monkeypatch):
        import sys

        monkeypatch.setitem(sys.modules, "acezero.broker.model_router", None)  # import raises ImportError
        config.candidate_models = ["openrouter/qwen/q1"]

        handle = build_agent(config)

        assert handle.routing is None
        assert handle.runner._runner_kwargs["model_id"] == "openrouter/qwen/q1"

    def test_two_candidates_are_refused_with_how_to_proceed(self, config, monkeypatch):
        import sys

        monkeypatch.setitem(sys.modules, "acezero.broker.model_router", None)
        config.candidate_models = ["openrouter/qwen/q1", "ollama/q2"]

        with pytest.raises(ValueError) as raised:
            build_agent(config)

        assert str(raised.value) == (
            "candidate_models lists 2 models; list one, name one with --model, or use "
            "model_ladder"
        )
