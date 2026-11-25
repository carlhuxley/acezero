# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Read a reply, its token use, cost and model from `claude --print` output.

ClaudeCliClient runs the CLI with `--output-format json`, which prints one
JSON object holding the reply ("result") alongside "usage",
"total_cost_usd" and "modelUsage". parse_cli_output turns that into the
dict LLMClient.generate returns, so claude-cli builds are priced like API
ones. Output that is not such an object is returned as plain text with no
usage, as before the CLI's JSON output was read.
See features/claude_cli_output.feature.
"""

from __future__ import annotations

import json
import math
from typing import Any


class ClaudeCliResultError(Exception):
    """The CLI exited normally but reported an error in its JSON result."""


def parse_cli_output(stdout: str, label: str) -> dict[str, Any]:
    """Return the reply and its usage from CLI stdout, LLMClient-shaped."""
    content = stdout.strip()
    try:
        parsed = json.loads(content)
    except (ValueError, RecursionError):
        parsed = None

    metadata: dict[str, Any] = parsed if type(parsed) is dict else {}
    result = metadata.get("result")
    if metadata.get("is_error") is True:
        if type(result) is str and result:
            raise ClaudeCliResultError(result)
        raise ClaudeCliResultError("claude CLI reported an error")
    if type(result) is str:
        content = result.strip()
    else:
        # Not a JSON result: plain text with no usage, as before (R2).
        metadata = {}

    usage = metadata.get("usage")
    if type(usage) is not dict:
        usage = {}

    def count(key: str) -> int:
        value = usage.get(key)
        return value if type(value) is int and value >= 0 else 0

    prompt_tokens = (
        count("input_tokens")
        + count("cache_creation_input_tokens")
        + count("cache_read_input_tokens")
    )
    completion_tokens = count("output_tokens")

    cost = metadata.get("total_cost_usd")
    if type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0:
        cost = None

    model_usage = metadata.get("modelUsage")
    actual_model = label
    if type(model_usage) is dict and len(model_usage) == 1:
        (model_key,) = model_usage
        if type(model_key) is str and model_key:
            actual_model = model_key

    return {
        "content": content,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "tokens_used": prompt_tokens + completion_tokens,
        "cost_usd": cost,
        "actual_model": actual_model,
        "requested_model": label,
        "provider": "claude-cli",
    }
