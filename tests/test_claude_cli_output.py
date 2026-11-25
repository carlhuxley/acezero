# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for parse_cli_output (features/claude_cli_output.feature)."""

import json

import pytest

from acezero.utils.claude_cli_output import ClaudeCliResultError, parse_cli_output


def test_parse_cli_output_strips_json_result_content():
    stdout = json.dumps({"type": "result", "is_error": False, "result": "  def f(): pass\n"})

    assert parse_cli_output(stdout, "claude-cli:haiku")["content"] == "def f(): pass"


def test_parse_cli_output_preserves_non_result_stdout_with_zero_usage():
    cases = [
        ("plain answer\n", "plain answer"),
        ("[1, 2]", "[1, 2]"),
        ("{not json", "{not json"),
        (json.dumps({"result": 5}), '{"result": 5}'),
    ]

    for stdout, expected_content in cases:
        result = parse_cli_output(stdout, "claude-cli:haiku")
        assert result["content"] == expected_content
        assert result["prompt_tokens"] == 0
        assert result["completion_tokens"] == 0
        assert result["tokens_used"] == 0
        assert result["cost_usd"] is None
        assert result["actual_model"] == "claude-cli:haiku"


def test_parse_cli_output_includes_cache_creation_and_read_tokens():
    stdout = json.dumps(
        {
            "result": "x",
            "usage": {
                "input_tokens": 2,
                "cache_creation_input_tokens": 596,
                "cache_read_input_tokens": 100,
                "output_tokens": 4,
            },
        }
    )

    result = parse_cli_output(stdout, "claude-cli:haiku")

    assert result["prompt_tokens"] == 698
    assert result["completion_tokens"] == 4
    assert result["tokens_used"] == 702


def test_parse_cli_output_counts_unusable_usage_values_as_zero():
    stdouts = [
        json.dumps(
            {
                "result": "x",
                "usage": {
                    "input_tokens": True,
                    "cache_creation_input_tokens": -5,
                    "cache_read_input_tokens": "7",
                    "output_tokens": 3.0,
                },
            }
        ),
        json.dumps({"result": "x", "usage": [1, 2]}),
    ]

    for stdout in stdouts:
        result = parse_cli_output(stdout, "claude-cli:haiku")
        assert result["prompt_tokens"] == 0
        assert result["completion_tokens"] == 0
        assert result["tokens_used"] == 0


def test_parse_cli_output_rejects_nonfinite_and_invalid_cost_values():
    costs = [0.0001214, 0, True, -1.0, "0.5", float("nan"), None]
    results = [
        parse_cli_output(
            json.dumps({"result": "x", "total_cost_usd": cost}),
            "claude-cli:haiku",
        )
        for cost in costs
    ]

    assert [result["cost_usd"] for result in results] == [
        0.0001214,
        0,
        None,
        None,
        None,
        None,
        None,
    ]


def test_parse_cli_output_uses_model_usage_only_when_it_has_one_nonempty_key():
    model_usages = [
        {"claude-haiku-5-5": {}},
        {"a": {}, "b": {}},
        {"": {}},
        [],
        None,
    ]
    results = []
    for model_usage in model_usages:
        payload = {"result": "x"}
        if model_usage is not None:
            payload["modelUsage"] = model_usage
        results.append(parse_cli_output(json.dumps(payload), "claude-cli:haiku"))

    assert [result["actual_model"] for result in results] == [
        "claude-haiku-5-5",
        "claude-cli:haiku",
        "claude-cli:haiku",
        "claude-cli:haiku",
        "claude-cli:haiku",
    ]
    assert all(
        result["requested_model"] == "claude-cli:haiku" and result["provider"] == "claude-cli"
        for result in results
    )


def test_parse_cli_output_raises_for_error_result_with_cli_message():
    stdout = json.dumps(
        {
            "type": "result",
            "is_error": True,
            "result": "You've hit your limit",
        }
    )

    with pytest.raises(ClaudeCliResultError) as exc_info:
        parse_cli_output(stdout, "claude-cli:haiku")

    assert str(exc_info.value) == "You've hit your limit"


def test_parse_cli_output_uses_generic_error_message_and_only_boolean_true_is_error():
    error_stdout = json.dumps({"is_error": True, "result": ""})
    with pytest.raises(ClaudeCliResultError) as exc_info:
        parse_cli_output(error_stdout, "claude-cli:haiku")
    assert str(exc_info.value) == "claude CLI reported an error"

    result_stdout = json.dumps({"is_error": "yes", "result": "ok"})
    assert parse_cli_output(result_stdout, "claude-cli:haiku")["content"] == "ok"


def test_parse_cli_output_ignores_usage_when_result_is_not_a_string():
    """[R2]: an object without a string result is text; its usage is not read."""
    stdout = json.dumps(
        {
            "result": 5,
            "total_cost_usd": 1.0,
            "usage": {"input_tokens": 9, "output_tokens": 9},
            "modelUsage": {"m": {}},
        }
    )
    result = parse_cli_output(stdout, "claude-cli:haiku")
    assert result["content"] == stdout
    assert result["tokens_used"] == 0
    assert result["cost_usd"] is None
    assert result["actual_model"] == "claude-cli:haiku"


def test_parse_cli_output_never_raises_on_deeply_nested_input():
    """[R2]: input too deep for the JSON parser is returned as text."""
    stdout = "[" * 100_000
    assert parse_cli_output(stdout, "claude-cli:haiku")["content"] == stdout
