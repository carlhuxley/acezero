# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from unittest.mock import MagicMock

from acezero.agents.language_pod import PodSpec
from acezero.agents.prompt_sections import prompt_sections
from acezero.agents.worker_agent import WorkerAgent


def test_prompt_context_reports_sections_for_each_model_call(tmp_path):
    llm_client = MagicMock()
    llm_client.generate.return_value = {"content": "x = 1"}
    events = []
    worker = WorkerAgent(llm_client)
    worker.event_sink = lambda kind, data: events.append((kind, data))
    spec = PodSpec(
        feature_requirement="Add a flag",
        test_file=tmp_path / "test_add.py",
        implementation_file=tmp_path / "add.py",
        cycle_number=1,
    )

    worker.generate_patch(
        spec,
        existing_code="def add(a, b):\n    return 0\n",
        error_output="E assert 0 == 3",
        test_code="def test_add():\n    assert add(1, 2) == 3\n",
    )
    prompt = llm_client.generate.call_args[0][0]
    assert len(events) == 1
    kind, data = events[0]
    assert kind == "prompt_context"
    assert data == {
        "method": "generate_patch",
        "chars": len(prompt),
        "approx_tokens": (len(prompt) + 3) // 4,
        "sections": prompt_sections(prompt),
        "bullet_ids": [],
        "curated_ids": [],
    }
    section_names = [section["name"] for section in data["sections"]]
    assert (
        section_names.index("Existing module")
        < section_names.index("Test file")
        < section_names.index("Test failure output")
    )

    calls = [
        ("generate_test", lambda: worker.generate_test(spec)),
        ("generate_implementation", lambda: worker.generate_implementation(spec)),
        ("generate_refactor", lambda: worker.generate_refactor(spec)),
        (
            "generate_refactor_patch",
            lambda: worker.generate_refactor_patch(spec, current_code="x = 1\n"),
        ),
        (
            "generate_multi_file_patch",
            lambda: worker.generate_multi_file_patch(
                spec, existing_by_file={"add.py": "x = 1\n"}
            ),
        ),
    ]
    for method_name, call in calls:
        previous_count = len(events)
        call()
        assert len(events) == previous_count + 1
        prompt = llm_client.generate.call_args[0][0]
        kind, data = events[-1]
        assert kind == "prompt_context"
        assert data["method"] == method_name
        assert data["chars"] == len(prompt)


def test_generate_patch_is_unchanged_when_event_sink_is_absent_or_raises(tmp_path):
    spec = PodSpec(
        feature_requirement="Add a flag",
        test_file=tmp_path / "test_runner.py",
        implementation_file=tmp_path / "runner.py",
        cycle_number=1,
    )
    first_client = MagicMock()
    first_client.generate.return_value = {"content": "x = 1"}
    second_client = MagicMock()
    second_client.generate.return_value = {"content": "x = 1"}

    without_sink = WorkerAgent(first_client)
    with_raising_sink = WorkerAgent(second_client)
    assert without_sink.event_sink is None

    def sink_that_raises(kind, data):
        raise RuntimeError("sink down")

    with_raising_sink.event_sink = sink_that_raises
    arguments = {
        "existing_code": "def add(a, b):\n    return 0\n",
        "error_output": "E assert 0 == 3",
        "test_code": "def test_add():\n    assert add(1, 2) == 3\n",
    }

    first_result = without_sink.generate_patch(spec, **arguments)
    second_result = with_raising_sink.generate_patch(spec, **arguments)

    assert first_result == "x = 1"
    assert second_result == "x = 1"
    assert first_client.generate.call_args[0][0] == second_client.generate.call_args[0][0]
