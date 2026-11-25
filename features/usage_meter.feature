# Built 2026-11-09 via `ace tdd --feature features/usage_meter.feature
#   --impl acezero/agents/usage_meter.py --model openrouter/openai/gpt-6-luna-pro`
#   (10/10 scenarios), then part 2 by hand. Review: the build defined its
#   own TokenUsage and UsageRecord classes instead of using
#   acezero.analytics.token_efficiency.TokenUsage (they worked only because
#   cycle_cost reads attributes); rewritten on the real dataclass, with
#   Decimal cost sums as the Python pod had. The Go and simulation pods'
#   per-phase counter resets went with their counters: each phase already
#   ends by recording its usage. No pod test asserted output_tokens 0.
#
# One shared meter for every language pod's LLM usage: tokens, calls,
# reported cost and model attribution. The first step to bringing the
# TypeScript, Go and simulation pods up to the Python pod's level: written
# once, a feature reaches all four.
#
# Today (checked 2026-11-07): each pod has its own copy of the same code:
# an _intercept_tokens that replaces its LLM client's generate() with a
# counting wrapper, counters on the pod, a _record_usage that appends a
# TokenUsage and resets them, and token_usage(). The copies have drifted:
#   - Only the Python pod counts calls and reported cost
#     (features/build_cost_wiring.feature), so TypeScript, Go and
#     simulation cycles are always unpriced.
#   - The Go and simulation pods count every token as input
#     (tokens_used), with output_tokens always 0, even when the client
#     reports prompt and completion tokens.
#   - The Python pod re-wraps its escalation client each time escalation
#     swaps it in (run_green), so a second escalation in one pod counts that
#     client's calls twice; use_llm_client guards against this with a list
#     of wrapped clients, escalation does not.
#
# 1. acezero/agents/usage_meter.py: class UsageMeter. Standard library
#    plus acezero.analytics.token_efficiency.TokenUsage only.
#    wrap(client)
#      [R1] Replaces client.generate with a wrapper that calls the original
#           with the same arguments and returns its result unchanged, and
#           counts the call ([R2]-[R4]). Wrapping a client this meter has
#           already wrapped does nothing, so a call is never counted twice,
#           however often the client is wrapped. Each meter counts only the
#           calls made through its own wrappers.
#    Each call through a wrapper, when its result is a dict:
#      [R2] input tokens += its "prompt_tokens" when that is an int (not a
#           bool) above 0, else its "tokens_used" when that is an int (not a
#           bool) of 0 or more, else 0; output tokens += its
#           "completion_tokens" when that is an int (not a bool) of 0 or
#           more, else 0. (The Python pod's rule today.)
#      [R3] The call counts as one LLM call. When its "cost_usd" is an int
#           or float, not a bool, finite and 0 or more, it is also a priced
#           call and the cost is added; any other value adds nothing.
#      [R4] "actual_model", "requested_model" and "provider", each when the
#           key is present, replace the meter's current value (the last
#           call wins, as today).
#      [R5] A result that is not a dict still counts as one LLM call, adds
#           no tokens or cost, and leaves the attribution unchanged. The
#           wrapper never raises because of the result's contents; an
#           exception from the original generate propagates unchanged, and
#           that call is not counted.
#    record(cycle_number) -> TokenUsage
#      [R6] Appends and returns TokenUsage(cycle_number, input_tokens,
#           output_tokens, actual_model, requested_model, provider,
#           llm_calls, priced_calls, cost_usd), where cost_usd is the
#           summed cost rounded to 6 decimal places, or None when
#           priced_calls is 0. Then the tokens, calls and cost start again
#           from 0; the attribution is kept.
#    log() -> list[TokenUsage]
#      [R7] The recorded entries in order, as a new list each time.
#
# 2. Wiring, the four pods (python_language_pod.py,
#    typescript_language_pod.py, go_language_pod.py, simulation_pod.py)
#    - Each pod has one UsageMeter, and wraps with it every client it
#      wraps today: its worker's or own LLM client at construction, the
#      Python pod's escalation client in run_green, and use_llm_client's
#      client.
#    - _record_usage(cycle_number) is meter.record(cycle_number), and
#      token_usage() is meter.log().
#    - Each pod's own counters, _intercept_tokens wrapper and the Python
#      pod's _token_tracked_clients are removed.
#    - Existing pod tests pass unchanged, except tests that assert the Go
#      or simulation pod records output_tokens 0 for a client that reports
#      completion_tokens: those now see the completion tokens.
#    After this, TypeScript, Go and simulation cycles carry llm_calls,
#    priced_calls and cost_usd on CYCLE_COMPLETED like Python's, since
#    TDDCycleRunner already sums TokenUsage with build_cost.cycle_cost.
#
# Testing strategy: part 1 with a fake client class whose generate(*args,
# **kwargs) returns queued results and records its arguments. Part 2: each
# pod's existing tests, plus one test per pod that its token_usage() after
# a cycle has the fake client's calls, tokens and cost.

Feature: One usage meter for every language pod
  As someone weighing ACE's cost against what it builds
  I want every language pod to count tokens, calls and reported cost the same way
  So that TypeScript, Go and simulation builds are priced like Python ones

  @rule-R1
  Scenario: A wrapped client's results pass through and its calls are counted
    Given a fake client returning {"content": "x", "prompt_tokens": 10, "completion_tokens": 2}
    When a meter wraps it and client.generate("p", temperature=0.1) is called
    Then the result is the fake's result, the fake received ("p",) and {"temperature": 0.1}
    And meter.record(1) has input_tokens 10, output_tokens 2 and llm_calls 1

  @rule-R1
  Scenario: Wrapping the same client twice still counts each call once
    Given a meter that has wrapped a fake client three times
    When client.generate("p") is called twice
    Then meter.record(1) has llm_calls 2

  @rule-R1
  Scenario: Two meters count only their own calls
    Given meter A wrapping client 1 and meter B wrapping client 2
    When client 1 is called once and client 2 twice
    Then A.record(1) has llm_calls 1 and B.record(1) has llm_calls 2

  @rule-R2
  Scenario: Tokens use prompt and completion counts, falling back to tokens_used
    Given a fake client returning {"prompt_tokens": 100, "completion_tokens": 20}, then {"tokens_used": 50}, then {"prompt_tokens": 0, "tokens_used": 7}, then {"prompt_tokens": True, "completion_tokens": "3"}
    When a wrapping meter's client is called four times
    Then meter.record(1) has input_tokens 157 and output_tokens 20

  @rule-R3
  Scenario: Only real, non-negative numbers are prices
    Given a fake client returning cost_usd 0.001, then 0.0, then True, then -1.0, then float("nan"), then "0.5", then none
    When a wrapping meter's client is called seven times
    Then meter.record(1) has llm_calls 7, priced_calls 2 and cost_usd 0.001

  @rule-R4
  Scenario: The last call's model attribution wins
    Given a fake client returning {"actual_model": "a", "provider": "p1"}, then {"actual_model": "b"}
    When a wrapping meter's client is called twice
    Then meter.record(1) has actual_model "b", provider "p1" and requested_model None

  @rule-R5
  Scenario: A non-dict result is a call with nothing to count
    Given a fake client returning "just text"
    When a wrapping meter's client is called
    Then the result is "just text" and meter.record(1) has llm_calls 1, input_tokens 0 and cost_usd None

  @rule-R5
  Scenario: A failing call raises unchanged and is not counted
    Given a fake client whose generate raises RuntimeError("down")
    When a wrapping meter's client is called
    Then RuntimeError("down") is raised and meter.record(1) has llm_calls 0

  @rule-R6
  Scenario: Recording a cycle starts the next from zero but keeps the model
    Given a fake client returning {"prompt_tokens": 10, "completion_tokens": 2, "cost_usd": 0.1234567, "actual_model": "a"}
    When a wrapping meter's client is called, then meter.record(1) and meter.record(2) are called
    Then the first record has cost_usd 0.123457 and priced_calls 1
    And the second has input_tokens 0, output_tokens 0, llm_calls 0, priced_calls 0, cost_usd None and actual_model "a"

  @rule-R7
  Scenario: The log lists records in order, as a new list each time
    Given a meter that has recorded cycles 1 and 2
    When meter.log() is called twice and the first list is cleared
    Then the second list has the records for cycles 1 and 2, in that order
