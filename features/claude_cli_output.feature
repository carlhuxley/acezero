# Built 2026-11-08 via `ace tdd --feature features/claude_cli_output.feature
#   --impl acezero/utils/claude_cli_output.py --model openrouter/openai/gpt-6-luna-pro`
#   (8/8 scenarios), then part 2 by hand. Review fixed one gap against [R2]:
#   an object whose "result" was not a string still had its usage, cost and
#   model read; tests/test_claude_cli_output.py now covers it.
#
# Builds run with --model claude-cli report their token use and cost, as
# builds through an API provider already do.
#
# Today (checked 2026-11-08): ClaudeCliClient.generate
# (acezero/utils/claude_cli_client.py) runs `claude --print --output-format
# text` and returns prompt_tokens, completion_tokens and tokens_used 0,
# no cost_usd, and actual_model "claude-cli" or "claude-cli:<model>". A
# first ACEZero build (README's slugify example, claude-cli/haiku, 8
# calls) recorded input_tokens 0, output_tokens 0, priced_calls 0 and
# cost_usd null, so `ace` printed no cost although the README promises one.
# With --output-format json the CLI prints one JSON object (checked
# 2026-11-08, same flags as ACE: --tools "" --strict-mcp-config
# --setting-sources "" --system-prompt):
#   {"type": "result", "subtype": "success", "is_error": false,
#    "result": "OK", "total_cost_usd": 0.0001214,
#    "usage": {"input_tokens": 2, "cache_creation_input_tokens": 596,
#              "cache_read_input_tokens": 0, "output_tokens": 4, ...},
#    "modelUsage": {"claude-haiku-5-5": {...}}, ...}
#
# 1. acezero/utils/claude_cli_output.py: standard library only.
#    class ClaudeCliResultError(Exception)
#    parse_cli_output(stdout: str, label: str) -> dict
#      Returns a dict shaped like LLMClient.generate's: "content",
#      "prompt_tokens", "completion_tokens", "tokens_used", "cost_usd",
#      "actual_model", "requested_model" and "provider".
#      [R1] When stdout, stripped, parses as a JSON object whose "result"
#           is a string, content is that string, stripped.
#      [R2] Otherwise (not JSON, not an object, or "result" missing or not
#           a string), content is stdout stripped, the token counts are 0,
#           cost_usd is None and actual_model is label: what the client
#           returns today. Never raises for this.
#      [R3] For a JSON object, a count is usable when it is an int (not a
#           bool) of 0 or more; any other value counts as 0, as does a
#           missing key or a "usage" that is not an object.
#           prompt_tokens is usage's input_tokens +
#           cache_creation_input_tokens + cache_read_input_tokens;
#           completion_tokens is its output_tokens; tokens_used is
#           prompt_tokens + completion_tokens.
#      [R4] cost_usd is "total_cost_usd" when that is an int or float, not
#           a bool, finite and 0 or more; otherwise None.
#      [R5] actual_model is the key of "modelUsage" when that is an object
#           with exactly one key and the key is a non-empty string;
#           otherwise label. requested_model is always label, and provider
#           is always "claude-cli".
#      [R6] When the JSON object's "is_error" is true, raises
#           ClaudeCliResultError whose message is its "result" when that is
#           a non-empty string, else "claude CLI reported an error". Only
#           the boolean true counts.
#
# 2. Hand-written after the build (glue):
#    - ClaudeCliClient.generate runs `--output-format json` and returns
#      parse_cli_output(result.stdout, self.model).
#    - A ClaudeCliResultError from an exit-0 result is a failed attempt,
#      like a non-zero exit: its message is checked against
#      _QUOTA_SIGNATURES (raising LLMQuotaExhaustedError) and the rate-limit
#      signatures, and otherwise retried.
#    - tests/test_claude_cli_client.py: one test that the command has
#      "--output-format", "json"; one that a JSON stdout's cost and tokens
#      reach generate's result; one that an is_error result is retried.
#      Its existing tests fake plain-text stdout ("ok"), which [R2] keeps
#      working unchanged.
#    - README "Your first build": the cost line now holds for claude-cli.
#
# Testing strategy: stdout strings built with json.dumps from dicts like
# the sample above; label "claude-cli:haiku".

Feature: Token use and cost from the claude CLI
  As someone building with --model claude-cli
  I want each call's tokens, cost and model read from the CLI's JSON output
  So that claude-cli builds are priced like builds through an API provider

  @rule-R1
  Scenario: The reply text comes from the JSON result
    Given stdout is the JSON object {"type": "result", "is_error": false, "result": "  def f(): pass\n"}
    When parse_cli_output is called with label "claude-cli:haiku"
    Then content is "def f(): pass"

  @rule-R2
  Scenario: Output that is not a JSON result is returned as text, as today
    Given stdouts "plain answer\n", "[1, 2]", "{not json" and the JSON object {"result": 5}
    When parse_cli_output is called on each with label "claude-cli:haiku"
    Then their contents are "plain answer", "[1, 2]", "{not json" and "{\"result\": 5}"
    And each has prompt_tokens 0, completion_tokens 0, tokens_used 0, cost_usd None and actual_model "claude-cli:haiku"

  @rule-R3
  Scenario: Prompt tokens include cache writes and reads
    Given stdout is a JSON result "x" with usage {"input_tokens": 2, "cache_creation_input_tokens": 596, "cache_read_input_tokens": 100, "output_tokens": 4}
    When parse_cli_output is called with label "claude-cli:haiku"
    Then prompt_tokens is 698, completion_tokens is 4 and tokens_used is 702

  @rule-R3
  Scenario: Unusable counts count as zero
    Given stdout is a JSON result "x" with usage {"input_tokens": true, "cache_creation_input_tokens": -5, "cache_read_input_tokens": "7", "output_tokens": 3.0}
    And a second JSON result "x" whose usage is [1, 2]
    When parse_cli_output is called on each with label "claude-cli:haiku"
    Then both have prompt_tokens 0, completion_tokens 0 and tokens_used 0

  @rule-R4
  Scenario: Only a real, non-negative number is a cost
    Given JSON results "x" with total_cost_usd 0.0001214, 0, true, -1.0, "0.5", NaN, and none
    When parse_cli_output is called on each with label "claude-cli:haiku"
    Then their cost_usd values are 0.0001214, 0, None, None, None, None and None

  @rule-R5
  Scenario: The model is the one the CLI reports, when there is exactly one
    Given JSON results "x" with modelUsage {"claude-haiku-5-5": {}}, {"a": {}, "b": {}}, {"": {}}, [] and none
    When parse_cli_output is called on each with label "claude-cli:haiku"
    Then their actual_model values are "claude-haiku-5-5", "claude-cli:haiku", "claude-cli:haiku", "claude-cli:haiku" and "claude-cli:haiku"
    And each has requested_model "claude-cli:haiku" and provider "claude-cli"

  @rule-R6
  Scenario: An error result raises with the CLI's message
    Given stdout is the JSON object {"type": "result", "is_error": true, "result": "You've hit your limit"}
    When parse_cli_output is called with label "claude-cli:haiku"
    Then ClaudeCliResultError is raised with message "You've hit your limit"

  @rule-R6
  Scenario: Only a true is_error is an error
    Given the JSON objects {"is_error": true, "result": ""} and {"is_error": "yes", "result": "ok"}
    When parse_cli_output is called on each with label "claude-cli:haiku"
    Then the first raises ClaudeCliResultError with message "claude CLI reported an error"
    And the second returns content "ok"
