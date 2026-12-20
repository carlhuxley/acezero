# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""features/refactor_size.feature, glue: the config key reaches the pod and
the worker, and with the check on both REFACTOR prompts state the rule."""

from unittest.mock import MagicMock

import pytest

from acezero.agents.language_pod import PodSpec
from acezero.agents.worker_agent import NO_REFACTOR_CHANGES, WorkerAgent
from acezero.cli.config import ProjectConfig
from acezero.cli.factory import build_agent

_RULE = "A refactor that makes the code bigger is dropped."


def _project(tmp_path, text):
    (tmp_path / ".ace").mkdir()
    (tmp_path / ".ace" / "config.yaml").write_text(text)
    return tmp_path


@pytest.mark.parametrize(("text", "expected"), [("playbook_id: x\n", True), ("refactor_size_check: false\n", False)])
def test_the_config_key_defaults_to_on_and_is_read(tmp_path, text, expected):
    assert ProjectConfig.load(_project(tmp_path, text)).refactor_size_check is expected


@pytest.mark.parametrize("enabled", [False, True])
def test_build_agent_passes_the_key_to_the_pod_and_the_worker(tmp_path, enabled):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    config = ProjectConfig(
        project_root=tmp_path, test_dir=tmp_path / "tests", src_dir=tmp_path / "src",
        playbook_id="test-project", max_iterations=5, refactor_size_check=enabled,
    )
    pod = build_agent(config).runner._pod

    assert (pod._refactor_size_check, pod._worker.refactor_size_check) == (enabled, enabled)


def _refactor_prompts(tmp_path, enabled):
    worker = WorkerAgent(MagicMock(), refactor_size_check=enabled)
    spec = PodSpec(
        feature_requirement="calc", test_file=tmp_path / "test_calc.py",
        implementation_file=tmp_path / "calc.py", cycle_number=1,
    )
    code = "def f(x):\n    return x\n"
    return worker._refactor_prompt(spec, code), worker._refactor_patch_prompt(spec, code)


def test_with_the_check_on_both_refactor_prompts_state_the_rule(tmp_path):
    whole_file, patch = _refactor_prompts(tmp_path, True)

    assert _RULE in whole_file
    assert whole_file.endswith("name a value used once.\nOutput only the refactored Python code.")
    assert patch.endswith(f"name a value used once. If nothing makes it smaller, output {NO_REFACTOR_CHANGES}.")


def test_with_the_check_off_the_refactor_prompts_are_unchanged(tmp_path):
    for prompt in _refactor_prompts(tmp_path, False):
        assert _RULE not in prompt
