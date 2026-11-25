# Built via:
#   ace tdd --feature features/claude_cli_client_json_output.feature \
#           --impl acezero/utils/claude_cli_client.py \
#           --edit acezero/agents/tdd_cycle_runner.py \
#           --model openrouter/openai/gpt-6-luna-pro
#
# Real failure this addresses: builds run with plain `--model claude-cli`
# record only the label "claude-cli" in the audit log, never the model
# that answered, and every token count is 0. ClaudeCliClient runs
# `claude --print --output-format text`, which returns just the reply, and
# sets actual_model to its own label. Recovering the model afterwards
# meant matching audit timestamps against Claude Code's session
# transcripts -- which Claude Code deletes after about 30 days, so all 272
# plain claude-cli cycles from 2026-09-15..20 are now unattributable.
#
# `claude --print --output-format json` (checked live, Claude Code 2.1.312)
# prints one JSON object on stdout, e.g.:
#   {"type": "result", "subtype": "success", "is_error": false,
#    "result": "OK", "total_cost_usd": 0.0175618,
#    "usage": {"input_tokens": 2, "cache_creation_input_tokens": 2168,
#              "cache_read_input_tokens": 649, "output_tokens": 4, ...},
#    "modelUsage": {"claude-opus-5-5": {"inputTokens": 2, "outputTokens": 4,
#                   "costUSD": 0.0175618, ...}}, ...}
#
# 1. acezero/utils/claude_cli_client.py, ClaudeCliClient.generate:
#    - Pass "--output-format", "json" instead of "text". Nothing else in
#      the command changes.
#    - On exit 0, parse stdout as JSON. When it is an object whose
#      "result" is a str, return:
#        content           = result.strip()
#        actual_model      = the modelUsage key with the most outputTokens
#                            (ties: first in the object); self.model when
#                            modelUsage is missing or empty
#        requested_model   = self.model (unchanged: what the caller asked for)
#        provider          = "claude-cli"
#        prompt_tokens     = usage.input_tokens + usage.cache_creation_input_tokens
#                            + usage.cache_read_input_tokens (missing keys count 0)
#        completion_tokens = usage.output_tokens (missing: 0)
#        tokens_used       = prompt_tokens + completion_tokens
#        cost_usd          = total_cost_usd, or None when missing
#    - When stdout is not JSON, or not an object with a str "result",
#      return exactly what the client returns today: content =
#      stdout.strip(), zero token counts, actual_model = self.model, and
#      cost_usd None. Existing tests fake stdout="ok" and must keep passing.
#    - An exit-0 object with "is_error": true is a failed attempt, handled
#      like a non-zero exit: message f"claude CLI error (exit 0): {detail}"
#      where detail is its "result" text, else its "subtype"; checked
#      against _QUOTA_SIGNATURES (raise LLMQuotaExhaustedError) and
#      otherwise retried with the same backoff and final RuntimeError.
#
# 2. acezero/agents/tdd_cycle_runner.py: every CYCLE_COMPLETED payload gains
#    "actual_model" and "requested_model", taken from the most recent
#    TokenUsage in the cycle's token_usage that has actual_model or
#    provider set -- the same rule _log already uses for the experiment
#    logger (factor it into one helper used by both). None when no entry
#    has them.
#
# Testing strategy: patch subprocess.run as tests/test_claude_cli_client.py
# does, with a fake CompletedProcess whose stdout is a json.dumps of the
# object above. For the runner, a pod double whose token_usage() returns
# TokenUsage entries, and a MagicMock audit_client.
#
# Import as:
#   from acezero.utils.claude_cli_client import ClaudeCliClient
#   from acezero.agents.tdd_cycle_runner import TDDCycleRunner
#   from acezero.agents.language_pod import PhaseResult, PodSpec, TokenUsage

Feature: Record the model and tokens behind every claude-cli call
  As someone reading the audit log after a build
  I want each claude-cli call to report the model that actually answered
  So that a plain `--model claude-cli` build is attributable after Claude Code's transcripts expire

  Scenario: The CLI is asked for JSON output
    When ClaudeCliClient().generate("hi") is called
    Then the command passed to subprocess.run contains "--output-format" followed by "json"
    And it does not contain "text" as the --output-format value

  Scenario: The reply text comes from the JSON result field
    Given the CLI prints a JSON result object with "result" "  OK \n"
    When ClaudeCliClient().generate("hi") is called
    Then the response's content is "OK"

  Scenario: The answering model is reported as actual_model
    Given the CLI prints a JSON result object whose modelUsage has one key "claude-opus-5-5"
    When ClaudeCliClient().generate("hi") is called
    Then the response's actual_model is "claude-opus-5-5"
    And its requested_model is "claude-cli"
    And its provider is "claude-cli"

  Scenario: A named model keeps its label as requested_model
    Given the CLI prints a JSON result object whose modelUsage has one key "claude-haiku-5-5"
    When ClaudeCliClient(model="haiku").generate("hi") is called
    Then the response's actual_model is "claude-haiku-5-5"
    And its requested_model is "claude-cli:haiku"

  Scenario: With several models, the one that wrote the most output wins
    Given the CLI prints a JSON result object whose modelUsage is {"claude-haiku-5-5": {"outputTokens": 12}, "claude-opus-5-5": {"outputTokens": 340}}
    When ClaudeCliClient().generate("hi") is called
    Then the response's actual_model is "claude-opus-5-5"

  Scenario: Token counts and cost come from usage and total_cost_usd
    Given the CLI prints a JSON result object with usage {"input_tokens": 2, "cache_creation_input_tokens": 2168, "cache_read_input_tokens": 649, "output_tokens": 4} and total_cost_usd 0.0175618
    When ClaudeCliClient().generate("hi") is called
    Then the response's prompt_tokens is 2819, completion_tokens is 4 and tokens_used is 2823
    And its cost_usd is 0.0175618

  Scenario: Missing modelUsage falls back to the client's label
    Given the CLI prints a JSON result object with "result" "OK" and no modelUsage key
    When ClaudeCliClient(model="sonnet").generate("hi") is called
    Then the response's actual_model is "claude-cli:sonnet"

  Scenario: Plain-text stdout is handled exactly as before
    Given the CLI prints "ok" with exit code 0
    When ClaudeCliClient().generate("hi") is called
    Then the response's content is "ok", its token counts are 0, its actual_model is "claude-cli" and its cost_usd is None

  Scenario: An error result with exit 0 is retried and then raised
    Given the CLI exits 0 every time, printing a JSON object with "is_error" true and "result" "API Error: overloaded"
    And time.sleep is patched out
    When ClaudeCliClient().generate("hi") is called
    Then subprocess.run was called _MAX_ATTEMPTS times (import it from acezero.utils.claude_cli_client)
    And a RuntimeError is raised mentioning "claude CLI error (exit 0): API Error: overloaded"

  Scenario: A quota error result with exit 0 raises LLMQuotaExhaustedError at once
    Given the CLI exits 0, printing a JSON object with "is_error" true and "result" "You've hit your usage limit"
    When ClaudeCliClient().generate("hi") is called
    Then LLMQuotaExhaustedError is raised
    And subprocess.run was called once

  Scenario: CYCLE_COMPLETED carries the cycle's actual and requested model
    Given a pod whose RED fails, GREEN and REFACTOR pass, and whose token_usage() returns TokenUsage entries, the last with actual_model "claude-opus-5-5" and requested_model "claude-cli"
    And a MagicMock audit_client
    When TDDCycleRunner(pod, audit_client=audit_client).run(spec) is called
    Then the CYCLE_COMPLETED payload has "actual_model" "claude-opus-5-5" and "requested_model" "claude-cli"

  Scenario: CYCLE_COMPLETED has None models when no call reported one
    Given a pod whose token_usage() returns []
    And a MagicMock audit_client
    When TDDCycleRunner(pod, audit_client=audit_client).run(spec) is called
    Then the CYCLE_COMPLETED payload has "actual_model" None and "requested_model" None
