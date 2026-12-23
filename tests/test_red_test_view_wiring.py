# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""features/red_test_view.feature, glue: the config key reaches the worker,
and with it on RED's prompt shows the folded test file."""

from unittest.mock import MagicMock

import pytest

from acezero.agents.language_pod import PodSpec
from acezero.agents.worker_agent import WorkerAgent
from acezero.cli.config import ProjectConfig
from acezero.cli.factory import build_agent

_EXISTING = "".join(
    f"def test_{n}():\n    value = {n}\n    assert value == {n}\n\n\n" for n in range(3)
)


def _project(tmp_path, text):
    (tmp_path / ".ace").mkdir()
    (tmp_path / ".ace" / "config.yaml").write_text(text)
    return tmp_path


@pytest.mark.parametrize(("text", "expected"), [("playbook_id: x\n", True), ("red_test_view: false\n", False)])
def test_the_config_key_defaults_to_on_and_is_read(tmp_path, text, expected):
    assert ProjectConfig.load(_project(tmp_path, text)).red_test_view is expected


@pytest.mark.parametrize("enabled", [False, True])
def test_build_agent_passes_the_key_to_the_worker(tmp_path, enabled):
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    config = ProjectConfig(
        project_root=tmp_path, test_dir=tmp_path / "tests", src_dir=tmp_path / "src",
        playbook_id="test-project", max_iterations=5, red_test_view=enabled,
    )
    assert build_agent(config).runner._pod._worker.red_test_view is enabled


def _red_prompt(tmp_path, **kwargs):
    worker = WorkerAgent(MagicMock(), **kwargs)
    spec = PodSpec(
        feature_requirement="calc", test_file=tmp_path / "test_calc.py",
        implementation_file=tmp_path / "calc.py", cycle_number=1,
    )
    return worker._test_prompt(spec, _EXISTING)


def test_with_the_view_on_red_sees_the_first_test_folded(tmp_path):
    prompt = _red_prompt(tmp_path, red_test_view=True)

    assert "the other bodies are folded):\ndef test_0():\n    ...  # lines 2-3 not shown\n" in prompt
    assert "def test_2():\n    value = 2\n    assert value == 2\n" in prompt
    assert "Output ONLY what to append to this file" in prompt


def test_a_worker_built_without_the_key_shows_the_whole_file(tmp_path):
    prompt = _red_prompt(tmp_path)

    assert f"Existing tests (already in the file):\n{_EXISTING}" in prompt
    assert "not shown" not in prompt


def test_the_folded_file_is_still_counted_as_the_existing_tests_section(tmp_path):
    from acezero.agents.prompt_sections import prompt_sections

    names = [section["name"] for section in prompt_sections(_red_prompt(tmp_path, red_test_view=True))]

    assert "Existing tests" in names
