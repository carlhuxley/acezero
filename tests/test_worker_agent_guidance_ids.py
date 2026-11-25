# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""GREEN prompts show each playbook rule with its id
(features/cognitive_trace.feature part 2). Hand-written: the cognitive
trace asks GREEN to acknowledge curated rules by id, and the prompts used to
list the rules without ids, so GREEN could only guess which rule an id named.
"""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from acezero.agents.language_pod import PodSpec
from acezero.agents.worker_agent import WorkerAgent

PAIRS = [("ctx-00001", "Keep a diff to what the spec asks for."), ("ctx-00002", "Copy spec identifiers literally.")]


def _spec():
    return PodSpec(
        feature_requirement="add two numbers",
        test_file=Path("tests/test_add.py"),
        implementation_file=Path("src/add.py"),
        cycle_number=1,
    )


def _dump_worker():
    manager = MagicMock()
    manager.get_bullets_with_ids.return_value = list(PAIRS)
    manager.get_playbook.return_value = None  # no curated rules to merge
    return WorkerAgent(MagicMock(), playbook_manager=manager, playbook_id="pb")


def _cgr3_worker():
    service = MagicMock()
    service.get_guidance_for_implementation.return_value = SimpleNamespace(apply=[
        SimpleNamespace(bullet=SimpleNamespace(id=i, content=c, tags=["curated"])) for i, c in PAIRS
    ])
    return WorkerAgent(MagicMock(), retrieval_service=service, playbook_id="pb")


def _prompts(worker):
    bullets = worker._get_bullets("add two numbers")
    return [
        worker._impl_prompt(_spec(), "", "", bullets),
        worker._patch_prompt(_spec(), "def add(a, b):\n    pass\n", "", "", bullets),
        worker._multi_file_patch_prompt(_spec(), {"add.py": "x = 1\n"}, "", "", bullets),
    ]


@pytest.mark.parametrize("make_worker", [_dump_worker, _cgr3_worker], ids=["dump", "cgr3"])
def test_every_green_prompt_shows_each_rule_with_its_id(make_worker):
    for prompt in _prompts(make_worker()):
        assert (
            "Playbook guidance:\n"
            "- [ctx-00001] Keep a diff to what the spec asks for.\n"
            "- [ctx-00002] Copy spec identifiers literally."
        ) in prompt


def test_the_cgr3_curated_ids_are_the_ids_shown():
    worker = _cgr3_worker()
    prompt = _prompts(worker)[0]

    assert worker.last_curated_ids == ["ctx-00001", "ctx-00002"]
    assert all(f"[{i}]" in prompt for i in worker.last_curated_ids)


def test_bullets_not_from_get_bullets_are_shown_without_ids():
    worker = WorkerAgent(MagicMock())

    prompt = worker._impl_prompt(_spec(), "", "", ["A rule from elsewhere."])

    assert "Playbook guidance:\n- A rule from elsewhere." in prompt


def test_no_playbook_means_no_ids_and_no_guidance():
    worker = WorkerAgent(MagicMock())

    assert worker._get_bullets("x") == []
    assert worker.last_bullet_ids == []
