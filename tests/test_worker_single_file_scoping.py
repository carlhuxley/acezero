# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from unittest.mock import MagicMock

from acezero.agents.language_pod import PodSpec
from acezero.agents.worker_agent import WorkerAgent


def test_single_file_green_prompt_includes_unmarked_outline_before_module(tmp_path):
    client = MagicMock()
    client.generate.return_value = {"content": ""}
    worker = WorkerAgent(client)
    spec = PodSpec(
        feature_requirement="Add a flag",
        test_file=tmp_path / "test_runner.py",
        implementation_file=tmp_path / "runner.py",
        cycle_number=1,
    )

    worker.generate_patch(
        spec,
        existing_code="class Runner:\n    def run_a(self):\n        return 1\n",
        error_output="",
        test_code="",
    )
    prompt = client.generate.call_args[0][0]

    outline = (
        "\nOutline of runner.py (each def and class, with its lines):\n"
        "class Runner  (lines 1-3)\n"
        "  def run_a  (lines 2-3)\n"
    )
    assert outline in prompt
    assert prompt.index(outline) < prompt.index("\nExisting module (runner.py):")
    assert prompt.startswith("Modify the EXISTING module below")
    assert "[ran by the failing test]" not in prompt


def test_single_file_refactor_prompt_includes_unmarked_outline_before_module(tmp_path):
    client = MagicMock()
    client.generate.return_value = {"content": ""}
    worker = WorkerAgent(client)
    spec = PodSpec(
        feature_requirement="Add a flag",
        test_file=tmp_path / "test_runner.py",
        implementation_file=tmp_path / "runner.py",
        cycle_number=1,
    )

    worker.generate_refactor_patch(
        spec,
        current_code="class Runner:\n    def run_a(self):\n        return 1\n",
    )
    prompt = client.generate.call_args[0][0]

    outline = (
        "\nOutline of runner.py (each def and class, with its lines):\n"
        "class Runner  (lines 1-3)\n"
        "  def run_a  (lines 2-3)\n"
    )
    assert outline in prompt
    assert prompt.index(outline) < prompt.index("\nExisting module (runner.py):")
    assert prompt.startswith("Refactor the EXISTING module below")


def test_single_file_prompts_omit_outlines_for_unoutlineable_modules(tmp_path):
    client = MagicMock()
    client.generate.return_value = {"content": ""}
    worker = WorkerAgent(client)
    spec = PodSpec(
        feature_requirement="Add a flag",
        test_file=tmp_path / "test_runner.py",
        implementation_file=tmp_path / "runner.py",
        cycle_number=1,
    )

    worker.generate_patch(
        spec,
        existing_code="X = 1\n",
        error_output="",
        test_code="",
    )
    green_prompt = client.generate.call_args[0][0]
    assert "Outline of" not in green_prompt
    assert "\nExisting module (runner.py):\n```python\nX = 1\n\n```" in green_prompt

    worker.generate_refactor_patch(spec, current_code="def broken(:\n")
    refactor_prompt = client.generate.call_args[0][0]
    assert "Outline of" not in refactor_prompt
    assert "\nExisting module (runner.py):" in refactor_prompt


def test_green_prompts_scope_search_blocks_to_the_correct_outline(tmp_path):
    client = MagicMock()
    client.generate.return_value = {"content": ""}
    worker = WorkerAgent(client)
    spec = PodSpec(
        feature_requirement="Add a flag",
        test_file=tmp_path / "test_runner.py",
        implementation_file=tmp_path / "runner.py",
        cycle_number=1,
    )

    worker.generate_patch(
        spec,
        existing_code="class Runner:\n    def run_a(self):\n        return 1\n",
        error_output="",
        test_code="",
    )
    single_file_prompt = client.generate.call_args[0][0]

    assert (
        "(it must match exactly once).\n"
        "- If the lines you SEARCH for could appear in more than one def or class, put "
        "'### IN: <name>' on the line before '<<<<<<< SEARCH', with <name> from the "
        "module's outline (e.g. Runner.run_b); the SEARCH is then matched only inside it.\n"
        "- If every match of the SEARCH text should change the same way, put '### ALL' "
        "on the line before '<<<<<<< SEARCH' instead.\n"
        "- Output multiple SEARCH/REPLACE blocks for multiple separate edits."
    ) in single_file_prompt
    assert "\\n" not in single_file_prompt

    worker.generate_multi_file_patch(
        spec,
        existing_by_file={"runner.py": "class Runner:\n    pass\n"},
    )
    multi_file_prompt = client.generate.call_args[0][0]

    assert "with <name> from that file's outline (e.g. Runner.run_b)" in multi_file_prompt
    assert "### ALL" not in multi_file_prompt
    assert "from the module's outline" not in multi_file_prompt


def test_single_file_refactor_prompt_ends_with_scoping_rules_and_no_changes_instruction(tmp_path):
    client = MagicMock()
    client.generate.return_value = {"content": ""}
    worker = WorkerAgent(client)
    spec = PodSpec(
        feature_requirement="Add a flag",
        test_file=tmp_path / "test_runner.py",
        implementation_file=tmp_path / "runner.py",
        cycle_number=1,
    )

    worker.generate_refactor_patch(
        spec,
        current_code="class Runner:\n    def run_a(self):\n        return 1\n",
    )
    prompt = client.generate.call_args[0][0]

    expected_suffix = (
        "The SEARCH text must match the module EXACTLY (same whitespace) and only once. "
        "Keep each block minimal.\n"
        "- If the lines you SEARCH for could appear in more than one def or class, put "
        "'### IN: <name>' on the line before '<<<<<<< SEARCH', with <name> from the "
        "module's outline (e.g. Runner.run_b); the SEARCH is then matched only inside it.\n"
        "- If every match of the SEARCH text should change the same way, put '### ALL' "
        "on the line before '<<<<<<< SEARCH' instead.\n"
        "If the code needs no refactoring, output exactly NO_CHANGES and nothing else."
    )
    assert prompt.endswith(expected_suffix) and "\\n" not in prompt
