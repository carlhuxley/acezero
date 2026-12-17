# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

from unittest.mock import MagicMock

from acezero.agents.language_pod import PodSpec
from acezero.agents.worker_agent import WorkerAgent


def test_rejected_search_patch_uses_patch_failure_heading(tmp_path):
    client = MagicMock()
    client.generate.return_value = {
        "content": "patch",
        "tokens_used": 1,
        "latency_ms": 1,
        "model": "m",
    }
    worker = WorkerAgent(client)
    spec = PodSpec(
        feature_requirement="Process an order",
        test_file=tmp_path / "test_order.py",
        implementation_file=tmp_path / "order.py",
        cycle_number=1,
    )
    error_output = (
        "PATCH_APPLY_FAILED: block 1/1: SEARCH text not found in the current file, "
        "even fuzzily (best match ratio 0.32 < 0.85). Copy the SEARCH text verbatim "
        "from the current file. SEARCH was:\ndef missing():\n    pass"
    )

    worker.generate_patch(
        spec,
        existing_code="def total():\n    return 1\n",
        error_output=error_output,
        test_code="def test_total():\n    assert total() == 2\n",
    )
    prompt = client.generate.call_args[0][0]

    assert (
        "Patch failure output (your SEARCH/REPLACE blocks were rejected, so nothing "
        "was changed and no test ran):\n"
        "PATCH_APPLY_FAILED: block 1/1: SEARCH text not found in the current file, "
        "even fuzzily (best match ratio 0.32 < 0.85). Copy the SEARCH text verbatim "
        "from the current file. SEARCH was:\ndef missing():\n    pass"
    ) in prompt
    assert "Test failure output:" not in prompt


def test_rejected_patch_heading_follows_test_file_block(tmp_path):
    client = MagicMock()
    client.generate.return_value = {
        "content": "patch",
        "tokens_used": 1,
        "latency_ms": 1,
        "model": "m",
    }
    worker = WorkerAgent(client)
    spec = PodSpec(
        feature_requirement="Process an order",
        test_file=tmp_path / "test_order.py",
        implementation_file=tmp_path / "order.py",
        cycle_number=1,
    )
    error_output = (
        "PATCH_APPLY_FAILED: block 1/1: SEARCH text not found in the current file, "
        "even fuzzily (best match ratio 0.32 < 0.85). Copy the SEARCH text verbatim "
        "from the current file. SEARCH was:\ndef missing():\n    pass"
    )
    test_code = "def test_total():\n    assert total() == 2\n"

    worker.generate_patch(
        spec,
        existing_code="def total():\n    return 1\n",
        error_output=error_output,
        test_code=test_code,
    )
    prompt = client.generate.call_args[0][0]

    assert (
        "Test file to satisfy:\n"
        "```python\n"
        "def test_total():\n"
        "    assert total() == 2\n"
        "\n"
        "```\n"
        "\n"
        "Patch failure output (your SEARCH/REPLACE blocks were rejected, so nothing "
        "was changed and no test ran):\n"
        "PATCH_APPLY_FAILED: block 1/1: SEARCH text not found in the current file, "
        "even fuzzily (best match ratio 0.32 < 0.85). Copy the SEARCH text verbatim "
        "from the current file. SEARCH was:\ndef missing():\n    pass"
    ) in prompt


def test_multi_file_rejected_search_uses_patch_failure_heading(tmp_path):
    client = MagicMock()
    client.generate.return_value = {
        "content": "patch",
        "tokens_used": 1,
        "latency_ms": 1,
        "model": "m",
    }
    worker = WorkerAgent(client)
    spec = PodSpec(
        feature_requirement="Process an order",
        test_file=tmp_path / "test_order.py",
        implementation_file=tmp_path / "order.py",
        cycle_number=1,
    )
    error_output = (
        "PATCH_APPLY_FAILED: order.py: block 1/1: SEARCH text not found in the "
        "current file, even fuzzily (best match ratio 0.32 < 0.85). Copy the SEARCH "
        "text verbatim from the current file. SEARCH was:\ndef missing():\n    pass"
    )

    worker.generate_multi_file_patch(
        spec,
        existing_by_file={
            "order.py": "def total():\n    return 1\n",
            "pricing.py": "RATE = 1\n",
        },
        error_output=error_output,
        test_code="def test_total():\n    assert total() == 2\n",
    )
    prompt = client.generate.call_args[0][0]

    assert (
        "Patch failure output (your SEARCH/REPLACE blocks were rejected, so nothing "
        "was changed and no test ran):\n"
        "PATCH_APPLY_FAILED: order.py: block 1/1: SEARCH text not found in the "
        "current file, even fuzzily (best match ratio 0.32 < 0.85). Copy the SEARCH "
        "text verbatim from the current file. SEARCH was:\ndef missing():\n    pass"
    ) in prompt
    assert "Test failure output:" not in prompt


def test_test_assertion_failure_keeps_test_failure_heading(tmp_path):
    client = MagicMock()
    client.generate.return_value = {
        "content": "patch",
        "tokens_used": 1,
        "latency_ms": 1,
        "model": "m",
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
        existing_code="def total():\n    return 1\n",
        error_output="E   assert 1 == 2",
        test_code="def test_total():\n    assert total() == 2\n",
    )
    prompt = client.generate.call_args[0][0]

    assert "\nTest failure output:\nE   assert 1 == 2" in prompt
    assert "Patch failure output" not in prompt


def test_first_order_patch_prompt_omits_failure_headings(tmp_path):
    client = MagicMock()
    client.generate.return_value = {
        "content": "patch",
        "tokens_used": 1,
        "latency_ms": 1,
        "model": "m",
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
        existing_code="def total():\n    return 1\n",
        error_output="",
        test_code="def test_total():\n    assert total() == 2\n",
    )
    prompt = client.generate.call_args[0][0]

    assert "Test failure output:" not in prompt
    assert "Patch failure output" not in prompt
