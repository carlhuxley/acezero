# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""LLM-provider errors shared by every client (HTTP and claude-CLI).

Kept in its own dependency-free module so `claude_cli_client` can raise it
without importing `llm_client` (httpx + settings).
"""


class LLMQuotaExhaustedError(BaseException):
    """Raised when the provider reports the account has no quota left: no
    credit, a session/usage limit, or rate limiting that outlasted every
    retry.

    Distinct from transient errors (5xx, timeouts, the claude CLI's bare
    "exit 1" under load): retrying or falling back to another model will not
    help -- every subsequent call fails the same way until the limit resets.

    Deliberately a `BaseException`, like `KeyboardInterrupt`, not an
    `Exception` (#84): the TDD loop is full of best-effort `except Exception`
    handlers (pods turning any generation error into a failed PhaseResult,
    the planner's per-scenario skip, Reflector/Curator learning that "must
    never fail a build"). Each of those swallowed a quota error and moved on,
    so a run kept cycling through every remaining scenario with zero
    successful LLM calls -- and the LEARN pass "learned" from the error text.
    As a BaseException it passes through all of them and halts the run;
    callers that loop over independent units of work (bootstrap's
    orchestrate/extract, `ace tdd`/`ace project` at the top level) catch it
    by name.
    """
