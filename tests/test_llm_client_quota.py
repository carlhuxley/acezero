# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""Tests for OpenRouter quota-exhaustion detection (acezero-wki)."""
import httpx
import pytest

from acezero.utils.llm_client import LLMClient, LLMQuotaExhaustedError, _is_quota_exhausted

# ---------------------------------------------------------------------------
# Unit: _is_quota_exhausted helper
# ---------------------------------------------------------------------------

def test_402_is_quota_exhausted():
    assert _is_quota_exhausted(402, "") is True


def test_401_is_quota_exhausted():
    assert _is_quota_exhausted(401, "") is True


def test_403_is_quota_exhausted():
    assert _is_quota_exhausted(403, "") is True


def test_plain_429_without_keywords_is_not_quota_exhausted():
    assert _is_quota_exhausted(429, "Too many requests, slow down") is False


def test_429_with_quota_keywords_is_quota_exhausted():
    # status 429 alone isn't in the fatal-status list; keyword match should catch it
    assert _is_quota_exhausted(429, "You have exceeded your monthly quota") is True
    assert _is_quota_exhausted(429, "insufficient credits remaining") is True


def test_500_without_keywords_is_not_quota_exhausted():
    assert _is_quota_exhausted(500, "internal server error") is False


def test_keyword_match_is_case_insensitive():
    assert _is_quota_exhausted(429, "INSUFFICIENT CREDIT") is True


# ---------------------------------------------------------------------------
# Integration: _generate_openrouter wiring (real httpx.Client via MockTransport)
# ---------------------------------------------------------------------------

_REAL_HTTPX_CLIENT = httpx.Client  # captured before any monkeypatching


def _client_with_mock_transport(monkeypatch, handler):
    """Patch httpx.Client so _generate_openrouter's `with httpx.Client(...)` uses
    a MockTransport instead of hitting the network."""
    def factory(*args, **kwargs):
        return _REAL_HTTPX_CLIENT(transport=httpx.MockTransport(handler), timeout=kwargs.get("timeout", 5))

    monkeypatch.setattr("acezero.utils.llm_client.httpx.Client", factory)


@pytest.fixture
def llm(monkeypatch):
    monkeypatch.setattr("acezero.utils.llm_client.settings.openrouter_api_key", "test-key")
    return LLMClient(provider="openrouter", model="anthropic/claude-haiku-4-5")


def test_402_response_raises_quota_exhausted_immediately(monkeypatch, llm):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(402, json={"error": {"message": "Insufficient credits"}})

    _client_with_mock_transport(monkeypatch, handler)

    with pytest.raises(LLMQuotaExhaustedError):
        llm.generate("hello")

    # No retries for a quota error — one call, not three.
    assert len(calls) == 1


def test_429_with_quota_keywords_raises_without_retry(monkeypatch, llm):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(
            429, json={"error": {"message": "You have exceeded your quota, add credits to continue"}}
        )

    _client_with_mock_transport(monkeypatch, handler)

    with pytest.raises(LLMQuotaExhaustedError):
        llm.generate("hello")

    assert len(calls) == 1


def test_plain_429_still_retries_and_raises_generic_runtime_error(monkeypatch, llm):
    monkeypatch.setattr("acezero.utils.llm_client.time.sleep", lambda *_: None)
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(429, json={"error": {"message": "rate limited"}})

    _client_with_mock_transport(monkeypatch, handler)

    with pytest.raises(RuntimeError) as excinfo:
        llm.generate("hello")

    assert not isinstance(excinfo.value, LLMQuotaExhaustedError)
    assert len(calls) == 3  # exhausted all retries, not fast-failed


# ---------------------------------------------------------------------------
# Regression: reasoning-capable models (DeepSeek etc.) can burn max_tokens on
# internal reasoning and return content=None -- confirmed live against
# deepseek/deepseek-v4-flash via OpenRouter, even for a trivial prompt.
# ---------------------------------------------------------------------------

def test_payload_disables_reasoning(monkeypatch, llm):
    """reasoning: {exclude: true} must be sent so max_tokens isn't spent on
    <reasoning> content nothing in this codebase ever consumes."""
    captured = {}

    def handler(request):
        import json
        captured["payload"] = json.loads(request.content)
        return httpx.Response(200, json={
            "model": "anthropic/claude-haiku-4-5",
            "choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        })

    _client_with_mock_transport(monkeypatch, handler)
    llm.generate("hello")

    assert captured["payload"]["reasoning"] == {"exclude": True}


def _capture_payload(monkeypatch, captured):
    def handler(request):
        import json
        captured["payload"] = json.loads(request.content)
        return httpx.Response(200, json={
            "model": "anthropic/claude-haiku-4-5",
            "choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        })

    _client_with_mock_transport(monkeypatch, handler)


def test_default_max_tokens_leaves_room_for_hidden_reasoning(monkeypatch, llm):
    """exclude:true only hides reasoning from the response; the model still
    spends max_tokens on it. At 4096, gpt-6-luna truncated every RED/GREEN
    reply of a whole #101 run (5-14k chars of content, finish_reason=length)."""
    captured = {}
    _capture_payload(monkeypatch, captured)
    llm.generate("hello")
    assert captured["payload"]["max_tokens"] == 16384


def test_explicit_max_tokens_is_still_honored(monkeypatch, llm):
    captured = {}
    _capture_payload(monkeypatch, captured)
    llm.generate("hello", max_tokens=256)
    assert captured["payload"]["max_tokens"] == 256


def test_none_content_from_reasoning_exhaustion_reports_finish_reason(monkeypatch, llm):
    """Previously: content=None set no diagnostic at all, so the final
    RuntimeError read 'Last error: None' -- useless for debugging. Now the
    finish_reason (e.g. "length" for reasoning-token exhaustion) surfaces."""
    def handler(request):
        return httpx.Response(200, json={
            "model": "anthropic/claude-haiku-4-5",
            "choices": [{"message": {"content": None, "reasoning": "thinking..."}, "finish_reason": "length"}],
            "usage": {},
        })

    _client_with_mock_transport(monkeypatch, handler)

    with pytest.raises(RuntimeError) as excinfo:
        llm.generate("hello")

    assert "Last error: None" not in str(excinfo.value)
    assert "finish_reason=length" in str(excinfo.value)


def test_none_content_retries_same_model_before_giving_up(monkeypatch, llm):
    """Found live against qwen/qwen3-coder-30b-a3b-instruct: ~18% of Arm 1
    calls in a 5-run, 30-task benchmark returned content=None despite
    reasoning:{exclude:true}, and the old code gave up after a single
    occurrence -- burning none of the retry budget every other transient
    failure mode (429, 5xx) here gets, even though the very next call to
    the same model routinely succeeds."""
    monkeypatch.setattr("acezero.utils.llm_client.time.sleep", lambda *_: None)
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={
            "model": "anthropic/claude-haiku-4-5",
            "choices": [{"message": {"content": None}, "finish_reason": "stop"}],
            "usage": {},
        })

    _client_with_mock_transport(monkeypatch, handler)

    with pytest.raises(RuntimeError):
        llm.generate("hello")

    assert len(calls) == 3, "must exhaust all retries on the same model, not give up after one"


def test_none_content_then_success_recovers_on_retry(monkeypatch, llm):
    """The actual point of the fix: a transient empty completion followed
    by a real response on the next attempt must succeed, not surface as a
    failed call."""
    monkeypatch.setattr("acezero.utils.llm_client.time.sleep", lambda *_: None)
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(200, json={
                "model": "anthropic/claude-haiku-4-5",
                "choices": [{"message": {"content": None}, "finish_reason": "stop"}],
                "usage": {},
            })
        return httpx.Response(200, json={
            "model": "anthropic/claude-haiku-4-5",
            "choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        })

    _client_with_mock_transport(monkeypatch, handler)

    result = llm.generate("hello")

    assert result["content"] == "hi"
    assert len(calls) == 2


# ---------------------------------------------------------------------------
# Regression: a non-empty completion that hit max_tokens (finish_reason=length)
# was accepted as a successful result and written out verbatim -- confirmed
# live: a real CONTEXT.md regen was truncated mid-sentence this way and
# committed to main (acezero#44). Must be treated like content=None,
# never returned as success.
# ---------------------------------------------------------------------------

def test_truncated_content_reports_finish_reason(monkeypatch, llm):
    def handler(request):
        return httpx.Response(200, json={
            "model": "anthropic/claude-haiku-4-5",
            "choices": [{"message": {"content": "some partial tex"}, "finish_reason": "length"}],
            "usage": {},
        })

    _client_with_mock_transport(monkeypatch, handler)

    with pytest.raises(RuntimeError) as excinfo:
        llm.generate("hello")

    assert "finish_reason=length" in str(excinfo.value)
    assert "truncated" in str(excinfo.value)


def test_truncated_content_retries_same_model_before_giving_up(monkeypatch, llm):
    monkeypatch.setattr("acezero.utils.llm_client.time.sleep", lambda *_: None)
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={
            "model": "anthropic/claude-haiku-4-5",
            "choices": [{"message": {"content": "some partial tex"}, "finish_reason": "length"}],
            "usage": {},
        })

    _client_with_mock_transport(monkeypatch, handler)

    with pytest.raises(RuntimeError):
        llm.generate("hello")

    assert len(calls) == 3, "must exhaust all retries on the same model, not give up after one"


def test_truncated_content_then_success_recovers_on_retry(monkeypatch, llm):
    monkeypatch.setattr("acezero.utils.llm_client.time.sleep", lambda *_: None)
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(200, json={
                "model": "anthropic/claude-haiku-4-5",
                "choices": [{"message": {"content": "some partial tex"}, "finish_reason": "length"}],
                "usage": {},
            })
        return httpx.Response(200, json={
            "model": "anthropic/claude-haiku-4-5",
            "choices": [{"message": {"content": "the full completion"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 4, "total_tokens": 5},
        })

    _client_with_mock_transport(monkeypatch, handler)

    result = llm.generate("hello")

    assert result["content"] == "the full completion"
    assert len(calls) == 2


def test_truncated_content_error_distinguishes_from_no_content(monkeypatch, llm):
    def handler(request):
        return httpx.Response(200, json={
            "model": "anthropic/claude-haiku-4-5",
            "choices": [{"message": {"content": "some partial tex"}, "finish_reason": "length"}],
            "usage": {},
        })

    _client_with_mock_transport(monkeypatch, handler)

    with pytest.raises(RuntimeError) as excinfo:
        llm.generate("hello")

    assert "no content" not in str(excinfo.value)
