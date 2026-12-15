# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

import inspect
from unittest.mock import MagicMock

from acezero.agents.language_pod import PodSpec
from acezero.agents.worker_agent import WorkerAgent


def test_generate_patch_prompt_shows_unapplied_earlier_attempt_before_failure_output(tmp_path):
    client = MagicMock()
    client.generate.return_value = {
        "content": "patch",
        "tokens_used": 80,
        "latency_ms": 20,
        "model": "gpt-4o",
    }
    worker = WorkerAgent(client)
    spec = PodSpec(
        feature_requirement="Process an order",
        test_file=tmp_path / "test_order.py",
        implementation_file=tmp_path / "order.py",
        cycle_number=1,
    )
    earlier_attempt = (
        "--- a/order.py\n"
        "+++ b/order.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def foo():\n"
        "-    return 1\n"
        "+    return 2\n"
    )

    worker.generate_patch(
        spec,
        existing_code="def foo():\n    return 1\n",
        error_output="E   assert 90 == 89",
        previous_attempts=[earlier_attempt],
    )

    prompt = client.generate.call_args[0][0]
    assert (
        "\nYour earlier attempts in this cycle were NOT applied -- the module above is the version before them, and their + lines are not in it: base your change, and any SEARCH text, on the module above. Each was rejected; do not repeat one as it was:\n"
        "Attempt 1:\n"
        "```diff\n"
        "--- a/order.py\n"
        "+++ b/order.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def foo():\n"
        "-    return 1\n"
        "+    return 2\n"
        "```\n"
        "The failure output below is from your most recent attempt.\n"
        "\nTest failure output:\n"
        "E   assert 90 == 89"
    ) in prompt


def test_generate_patch_prompt_labels_repeated_attempt_without_repeating_diff(tmp_path):
    client = MagicMock()
    client.generate.return_value = {
        "content": "patch",
        "tokens_used": 80,
        "latency_ms": 20,
        "model": "gpt-4o",
    }
    worker = WorkerAgent(client)
    spec = PodSpec(
        feature_requirement="Process an order",
        test_file=tmp_path / "test_order.py",
        implementation_file=tmp_path / "order.py",
        cycle_number=1,
    )
    earlier_attempt = (
        "--- a/order.py\n"
        "+++ b/order.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def foo():\n"
        "-    return 1\n"
        "+    return 2\n"
    )

    worker.generate_patch(
        spec,
        existing_code="def foo():\n    return 1\n",
        error_output="E   assert 90 == 89",
        previous_attempts=[earlier_attempt, earlier_attempt],
    )

    prompt = client.generate.call_args[0][0]
    assert (
        "Attempt 2: the same change as attempt 1.\n"
        "The failure output below is from your most recent attempt."
    ) in prompt
    assert prompt.count("```diff") == 1


def test_generate_patch_prompt_says_earlier_attempt_changed_nothing(tmp_path):
    client = MagicMock()
    client.generate.return_value = {
        "content": "patch",
        "tokens_used": 80,
        "latency_ms": 20,
        "model": "gpt-4o",
    }
    worker = WorkerAgent(client)
    spec = PodSpec(
        feature_requirement="Process an order",
        test_file=tmp_path / "test_order.py",
        implementation_file=tmp_path / "order.py",
        cycle_number=1,
    )

    worker.generate_patch(
        spec,
        existing_code="def foo():\n    return 1\n",
        error_output="E   assert 90 == 89",
        previous_attempts=[""],
    )

    prompt = client.generate.call_args[0][0]
    assert (
        "Attempt 1: changed nothing.\n"
        "The failure output below is from your most recent attempt."
    ) in prompt


def test_generate_implementation_prompt_shows_earlier_attempt_before_failure_output(tmp_path):
    client = MagicMock()
    client.generate.return_value = {
        "content": "implementation",
        "tokens_used": 80,
        "latency_ms": 20,
        "model": "gpt-4o",
    }
    worker = WorkerAgent(client)
    spec = PodSpec(
        feature_requirement="Process an order",
        test_file=tmp_path / "test_order.py",
        implementation_file=tmp_path / "order.py",
        cycle_number=1,
    )
    earlier_attempt = (
        "--- a/order.py\n"
        "+++ b/order.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def foo():\n"
        "-    return 1\n"
        "+    return 2\n"
    )

    worker.generate_implementation(
        spec,
        existing_code="def foo():\n    return 1\n",
        error_output="E   assert 90 == 89",
        previous_attempts=[earlier_attempt],
    )

    prompt = client.generate.call_args[0][0]
    assert (
        "Attempt 1:\n"
        "```diff\n"
        "--- a/order.py\n"
        "+++ b/order.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def foo():\n"
        "-    return 1\n"
        "+    return 2\n"
        "```\n"
        "The failure output below is from your most recent attempt.\n"
        "\nTest failure output:\n"
        "E   assert 90 == 89"
    ) in prompt


def test_generate_patch_prompt_matches_when_previous_attempts_are_omitted_or_empty(tmp_path):
    clients = [MagicMock(), MagicMock()]
    for client in clients:
        client.generate.return_value = {
            "content": "patch",
            "tokens_used": 80,
            "latency_ms": 20,
            "model": "gpt-4o",
        }

    workers = [WorkerAgent(client) for client in clients]
    spec = PodSpec(
        feature_requirement="Process an order",
        test_file=tmp_path / "test_order.py",
        implementation_file=tmp_path / "order.py",
        cycle_number=1,
    )
    existing_code = "def foo():\n    return 1\n"
    error_output = "E   assert 90 == 89"

    workers[0].generate_patch(
        spec,
        existing_code=existing_code,
        error_output=error_output,
    )
    workers[1].generate_patch(
        spec,
        existing_code=existing_code,
        error_output=error_output,
        previous_attempts=[],
    )

    prompts = [client.generate.call_args[0][0] for client in clients]
    assert prompts[0] == prompts[1]
    assert all("Your earlier attempts" not in prompt for prompt in prompts)


def test_multi_file_patch_signature_excludes_previous_attempts():
    assert "previous_attempts" not in inspect.signature(
        WorkerAgent.generate_multi_file_patch
    ).parameters
