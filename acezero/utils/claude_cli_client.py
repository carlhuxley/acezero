# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""ClaudeCliClient — LLM client backed by the local 'claude -p' CLI.

Replaces HTTP API calls (OpenRouter / Anthropic) with a subprocess call to the
Claude Code CLI that is already authenticated on the host machine.

Architecture contract:
  Host  → claude -p "prompt"  → synthesised text written to /dev/shm workspace
  Container → podman exec vitest run → pass / fail returned to host

The container remains a pure execution sandbox with --network none.
No API keys, no external billing — uses the active Claude Code session.

--tools "" is load-bearing, not cosmetic: `claude --print` without it runs a
full agentic session with tool access (Write/Bash/...), not a text
completion. Confirmed live -- omitting it, the CLI tried to invoke its own
Write tool against the host filesystem for a prompt asking it to "output"
test code, hit the non-interactive permission prompt, and returned the
refusal text as the "generated code". Every LLM call in this codebase must
stay a pure text completion; --tools "" is what actually enforces that.

--strict-mcp-config is the same fix for a second attack surface: --tools ""
only disables the CLI's *built-in* tool set (Write/Bash/...) -- it says
nothing about MCP servers. On a host where this repo's own MCP server
(acezero/mcp/) is registered in the ambient claude config, a nested
`claude --print` call still discovers and can attempt to call its
`build_feature` tool, hit the same non-interactive permission wall, and
leak the refusal text as "generated code" (reproduced live: a TypeScript
polyglot e2e run got "I need permission to run `build_feature`..." embedded
verbatim inside add.test.ts). --strict-mcp-config with no --mcp-config
value means zero MCP servers are loaded, regardless of what's configured
on the host running the tests.

--setting-sources "" closes the third leak in the same family: project/
local settings.json can define hooks (e.g. this very repo's SessionStart
hook) that inject text into every nested session's context regardless of
--tools/--strict-mcp-config, since hooks aren't tools. Confirmed live --
without this flag, a nested call echoed back a paragraph about this
repo's SessionStart hook instead of a clean completion. --bare would also
suppress hooks but was rejected: its help text states it restricts auth to
ANTHROPIC_API_KEY/apiKeyHelper and never reads OAuth/keychain, which
breaks this class's whole premise of reusing the host's already-
authenticated Claude Code session with no API key. --setting-sources ""
skips project/local hooks (and CLAUDE.md/permissions) while leaving auth
untouched.

_NO_TOOLS_SYSTEM_PROMPT is a fourth, different-shaped leak in the same
family, found live running the bootstrap TS synthesis pipeline: even with
tools/MCP/hooks all disabled above, Claude's own training still has it
reach for exploration ("let me check the existing test/impl files
first") before answering. With nowhere to actually run that tool call, it
narrates the attempt as text instead -- literal JSON like
{"command":"ls ../other-repo/...","description":"..."} or
markdown like "**Bash** `find ...`" -- which then gets parsed as if it
were the requested scenario/code and fails (0/20 modules synthesised
successfully in the run that surfaced this; every failure traced back to
this pattern, confirmed by ~7.5 "parse error"/"could not parse scenario"
log lines per failed module). --tools "" stops it from actually running a
tool; this stops it from trying to in the first place, by telling it
up front there's nothing to reach for. Always prepended to whatever
system_prompt the caller supplies (or sent alone if none is given) --
this constraint is true for every ClaudeCliClient call, not specific to
one caller, so it belongs here rather than in each prompt-building site.

generate()'s retry loop is hardening against a fifth failure class, this
one at the subprocess/process level rather than in the response content:
the local `claude` binary is nvm-managed and self-updates in place, which
opens a few-second window where `subprocess.run(["claude", ...])` raises
FileNotFoundError (confirmed live, killed one bootstrap run). Separately,
`claude --print` calls have also failed with a bare "exit 1" and empty
stderr under sustained load (confirmed live, twice, each time taking out
most of the remaining modules in a long bootstrap batch run -- 85+ modules
in one case). Both are transient and self-clear; retrying a few calls
costs seconds, but not retrying costs the rest of a run. Scoped to the
client for the same reason as everything above: this is a property of the
CLI mechanism itself, not of what any particular caller asked for, so
every caller (IncrementalPlanner/IterativeTDDRunner included, without
touching either) gets the resilience automatically. Timeouts are
deliberately NOT retried -- a slow/hung call needs a different response
than "try again immediately", and retrying would just compound the delay.
"""
import logging
import os
import re
import subprocess
import time
from typing import Any

from acezero.utils.claude_cli_output import ClaudeCliResultError, parse_cli_output
from acezero.utils.llm_errors import LLMQuotaExhaustedError

logger = logging.getLogger(__name__)

_NO_TOOLS_SYSTEM_PROMPT = (
    "CRITICAL: You have NO file system access, terminal access, or tools "
    "available in this session. Do NOT output tool calls, JSON commands, "
    "bash snippets, or narration about what you would inspect or run. "
    "Emit ONLY the raw content requested (code, Gherkin, JSON, etc.) and "
    "nothing else."
)

# The "bare exit 1, empty stderr under sustained load" failure class documented
# above has been observed to hit 2+ consecutive calls back to back, each
# exhausting the old 3-attempt / flat-3s budget outright. One more
# attempt plus a backoff schedule (3s/6s/12s, not three closely-spaced
# identical attempts) gives that condition more room to clear — retrying costs
# seconds, not retrying costs the rest of a run.
_MAX_ATTEMPTS = 4
_RETRY_DELAY_SECONDS = 3.0

# CLI output meaning "this account is out of quota until a reset" --
# e.g. "You've hit your session limit · resets 3am (Europe/London)" on exit 1
# (confirmed live; it took out two whole `ace tdd` runs, each retried 4x per
# call and then swallowed per scenario). Retrying cannot help, so these halt
# the run immediately instead of entering the backoff loop.
_QUOTA_SIGNATURES = (
    "hit your session limit",
    "hit your usage limit",
    "hit your weekly limit",
    "hit your limit",
    "usage limit reached",
    "credit balance is too low",
    "quota exceeded",
)

# Rate limiting may clear within the backoff window, so it is retried like
# any transient failure -- but if it is still rate-limited after every
# attempt, the run halts rather than moving on to burn the next call.
_RATE_LIMIT_SIGNATURES = ("rate limit", "rate_limit", "too many requests")
_HTTP_429 = re.compile(r"\b429\b")


def _matches(detail: str, signatures: tuple[str, ...]) -> bool:
    lowered = detail.lower()
    return any(sig in lowered for sig in signatures)


class ClaudeCliClient:
    """Drop-in replacement for LLMClient using the local claude CLI.

    Returns dicts in the same shape as LLMClient.generate() so WorkerAgent,
    TypeScriptWorkerAgent, IncrementalPlanner, Reflector, Curator, and
    extract.py need no changes. max_tokens is accepted for interface
    compatibility but not enforceable via the CLI, so it's ignored.
    """

    def __init__(self, timeout: int = 300, model: str | None = None, effort: str | None = None) -> None:
        """`timeout` is in seconds, per CLI call. `model` and `effort` go to
        `claude --print` as --model and --effort; None or "" keeps the
        CLI's own default."""
        self._timeout = timeout
        # `model` (e.g. "haiku", "sonnet", "opus") is passed to `claude --print
        # --model`; None uses whatever the authenticated Claude Code session is
        # configured for. Haiku is markedly faster per call — worth trading down
        # for since every LLM call pays a ~2.5s CLI-subprocess boot tax.
        self._model = model or None
        # `effort` (low/medium/high/xhigh/max) is passed to `claude --print
        # --effort`; None uses the CLI's own default. Higher effort trades
        # latency for more deliberation before answering -- useful for tasks
        # where a model's default pass tends to miss a boundary condition it
        # would catch given more time to check its own reasoning, without
        # switching model or provider.
        self._effort = effort or None
        self.provider = "claude-cli"
        self.model = f"claude-cli:{model}" if model else "claude-cli"

    def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        max_tokens: int | None = None,
        temperature: float = 0.0,
    ) -> dict[str, Any]:
        """Run claude -p with prompt; return the reply with its usage (parse_cli_output)."""
        # Strip CLAUDE* vars so the subprocess doesn't detect a nested session
        # and refuse to run (CLAUDECODE=1 causes exit 1 when nested).
        env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
        cmd = [
            "claude", "--print", "--output-format", "json",
            "--tools", "", "--strict-mcp-config", "--setting-sources", "",
        ]
        if self._model:
            cmd += ["--model", self._model]
        if self._effort:
            cmd += ["--effort", self._effort]
        combined_system_prompt = (
            f"{_NO_TOOLS_SYSTEM_PROMPT}\n\n{system_prompt}" if system_prompt else _NO_TOOLS_SYSTEM_PROMPT
        )
        cmd += ["--system-prompt", combined_system_prompt]

        # --output-format json carries the reply with its token use, cost
        # and model (features/claude_cli_output.feature); text gave none.
        parsed: dict[str, Any] | None = None
        last_error: Exception | None = None
        for attempt in range(1, _MAX_ATTEMPTS + 1):
            try:
                # prompt travels via stdin, not argv: a prompt appended
                # to argv (the previous `cmd += ["--", prompt]`) raises
                # `OSError: [Errno 7] Argument list too long` once its
                # encoded size crosses the kernel's MAX_ARG_STRLEN (128 KiB
                # per argument) -- confirmed live once accumulated ace tdd
                # prompts (test code + implementation + error output +
                # playbook bullets) grew past it. stdin has no comparable
                # size ceiling. `claude --print` reads the prompt from
                # stdin when none is given positionally (confirmed live).
                result = subprocess.run(
                    cmd,
                    input=prompt,
                    capture_output=True,
                    text=True,
                    timeout=self._timeout,
                    env=env,
                )
            except OSError as exc:
                # e.g. FileNotFoundError during a claude-CLI self-update race.
                last_error = exc
            else:
                if result.returncode == 0:
                    try:
                        parsed = parse_cli_output(result.stdout, self.model)
                        break
                    except ClaudeCliResultError as exc:
                        # Exit 0 but an error result: a failed attempt, like
                        # a non-zero exit -- quota halts, others are retried.
                        message = f"claude CLI error result: {exc}"
                        if _matches(str(exc), _QUOTA_SIGNATURES):
                            logger.error(message)
                            raise LLMQuotaExhaustedError(message) from exc
                        last_error = RuntimeError(message)
                else:
                    # stderr is empty for the "bare exit 1 under sustained
                    # load" class -- fall back to stdout, then an
                    # explicit marker, so a failure is debuggable instead of
                    # a bare "(exit 1): ".
                    detail = result.stderr.strip() or result.stdout.strip() or "<no output>"
                    message = f"claude CLI error (exit {result.returncode}): {detail}"
                    if _matches(f"{result.stderr}\n{result.stdout}", _QUOTA_SIGNATURES):
                        logger.error(message)
                        raise LLMQuotaExhaustedError(message)
                    last_error = RuntimeError(message)

            if attempt < _MAX_ATTEMPTS:
                delay = _RETRY_DELAY_SECONDS * (2 ** (attempt - 1))
                logger.warning(
                    f"claude CLI call failed (attempt {attempt}/{_MAX_ATTEMPTS}): "
                    f"{last_error} -- retrying in {delay:.0f}s"
                )
                time.sleep(delay)

        if parsed is None:
            if last_error is not None and (
                _matches(str(last_error), _RATE_LIMIT_SIGNATURES) or _HTTP_429.search(str(last_error))
            ):
                raise LLMQuotaExhaustedError(
                    f"claude CLI still rate-limited after {_MAX_ATTEMPTS} attempts: {last_error}"
                ) from last_error
            raise RuntimeError(
                f"claude CLI failed after {_MAX_ATTEMPTS} attempts: {last_error}"
            ) from last_error

        return parsed
