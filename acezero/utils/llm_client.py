# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""
LLM Client - Unified interface for open-source LLM providers.
Supports Ollama, vLLM, DeepSeek, and Together AI.
"""
import logging
import time
from typing import Any

import httpx

from acezero.config.settings import settings
from acezero.utils.llm_errors import LLMQuotaExhaustedError  # noqa: F401 -- re-exported

logger = logging.getLogger(__name__)

# Cache for OpenRouter free models (populated on first use)
_openrouter_free_models_cache: list[str] | None = None
_openrouter_cache_time: float = 0
_OPENROUTER_CACHE_TTL = 3600  # 1 hour cache TTL

# HTTP statuses that mean "this key will keep failing until you fix billing/
# auth" — retrying or falling back to another model wastes time and money.
_QUOTA_EXHAUSTED_STATUS_CODES = frozenset({401, 402, 403})

# Message-body substrings that indicate quota/credit exhaustion even when a
# provider reuses a generic status code (e.g. 429) for it instead of 402.
_QUOTA_EXHAUSTED_KEYWORDS = (
    "insufficient credit",
    "insufficient_credit",
    "out of credit",
    "quota exceeded",
    "quota_exceeded",
    "payment required",
    "add credits",
    "exceeded your",
    "balance",
)


def _is_quota_exhausted(status_code: int, body: str) -> bool:
    if status_code in _QUOTA_EXHAUSTED_STATUS_CODES:
        return True
    body_lower = (body or "").lower()
    return any(kw in body_lower for kw in _QUOTA_EXHAUSTED_KEYWORDS)


def _fetch_openrouter_free_models() -> list[str]:
    """Fetch list of free models from OpenRouter API."""
    global _openrouter_free_models_cache, _openrouter_cache_time

    # Return cached result if still valid
    if _openrouter_free_models_cache is not None:
        if time.time() - _openrouter_cache_time < _OPENROUTER_CACHE_TTL:
            return _openrouter_free_models_cache

    try:
        with httpx.Client(timeout=10.0) as client:
            response = client.get("https://openrouter.ai/api/v1/models")
            response.raise_for_status()
            data = response.json()

        free_models = []
        for model in data.get("data", []):
            pricing = model.get("pricing", {})
            # Free models have prompt price of "0"
            if pricing.get("prompt") == "0":
                free_models.append(model["id"])

        # Sort by context length (prefer larger context) if available
        _openrouter_free_models_cache = free_models
        _openrouter_cache_time = time.time()

        logger.info(f"OpenRouter: cached {len(free_models)} free models")
        return free_models

    except Exception as e:
        logger.warning(f"Failed to fetch OpenRouter models: {e}")
        # Return cached result even if expired, or empty list
        return _openrouter_free_models_cache or []


# Room for a reasoning model's hidden reasoning plus a whole source file.
_OPENROUTER_DEFAULT_MAX_TOKENS = 16384

class LLMClient:
    """
    Unified LLM client supporting multiple providers.

    Providers:
    - Ollama (local)
    - OpenAI
    - Anthropic
    - DeepSeek
    """

    def __init__(
        self,
        provider: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
    ) -> None:
        """
        Initialize LLM client.

        Args:
            provider: LLM provider (default from settings)
            model: Model name (default from settings)
            base_url: Custom base URL for vLLM endpoints (optional)
        """
        self.provider = provider or settings.default_llm_provider
        self.model = self._get_default_model(model)
        self.base_url = base_url  # For vLLM custom endpoints
        self.timeout = 120.0  # seconds (2 min for cloud APIs; local models use vLLM path)

        logger.info(f"Initialized LLM client: {self.provider}/{self.model}")

    def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        max_tokens: int | None = None,
        temperature: float = 0.7,
    ) -> dict[str, Any]:
        """
        Generate completion from LLM.

        Args:
            prompt: User prompt
            system_prompt: System prompt (optional)
            max_tokens: Maximum tokens to generate
            temperature: Sampling temperature (0-1)

        Returns:
            Dictionary with:
            - content: Generated text
            - tokens_used: Total tokens consumed
            - latency_ms: Generation time in milliseconds
            - model: Model used
        """
        start_time = time.time()

        if self.provider == "ollama":
            result = self._generate_ollama(prompt, system_prompt, temperature)
        elif self.provider == "vllm":
            result = self._generate_vllm(prompt, system_prompt, max_tokens, temperature)
        elif self.provider == "openai":
            result = self._generate_openai(prompt, system_prompt, max_tokens, temperature)
        elif self.provider == "anthropic":
            result = self._generate_anthropic(prompt, system_prompt, max_tokens, temperature)
        elif self.provider == "deepseek":
            result = self._generate_deepseek(prompt, system_prompt, max_tokens, temperature)
        elif self.provider == "togetherai":
            result = self._generate_togetherai(prompt, system_prompt, max_tokens, temperature)
        elif self.provider == "openrouter":
            result = self._generate_openrouter(prompt, system_prompt, max_tokens, temperature)
        else:
            raise ValueError(f"Unsupported provider: {self.provider}")

        latency_ms = int((time.time() - start_time) * 1000)
        result["latency_ms"] = latency_ms
        result["model"] = self.model

        logger.debug(
            f"Generated {result['tokens_used']} tokens in {latency_ms}ms "
            f"using {self.provider}/{self.model}"
        )

        return result

    def _generate_vllm(
        self,
        prompt: str,
        system_prompt: str | None,
        max_tokens: int | None,
        temperature: float,
    ) -> dict[str, Any]:
        """Generate using vLLM API (OpenAI-compatible)."""
        if not self.base_url:
            raise ValueError("vLLM provider requires base_url to be specified")

        url = f"{self.base_url}/v1/completions"

        # Combine system prompt with user prompt if provided
        full_prompt = prompt
        if system_prompt:
            full_prompt = f"{system_prompt}\n\n{prompt}"

        payload = {
            "model": self.model,
            "prompt": full_prompt,
            "max_tokens": max_tokens or 1024,
            "temperature": temperature,
        }

        try:
            timeout = httpx.Timeout(timeout=self.timeout, connect=60.0)
            with httpx.Client(timeout=timeout) as client:
                response = client.post(url, json=payload)
                response.raise_for_status()
                data = response.json()

            return {
                "content": data["choices"][0]["text"],
                "tokens_used": data["usage"]["total_tokens"],
            }

        except httpx.TimeoutException as e:
            logger.error(f"vLLM API timeout after {self.timeout}s: {e}")
            raise RuntimeError(f"vLLM timeout: {e}") from e
        except httpx.HTTPError as e:
            logger.error(f"vLLM API error: {e}")
            raise RuntimeError(f"Failed to generate with vLLM: {e}") from e

    def _generate_ollama(
        self,
        prompt: str,
        system_prompt: str | None,
        temperature: float,
    ) -> dict[str, Any]:
        """Generate using Ollama API."""
        url = f"{settings.ollama_base_url}/api/generate"

        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": temperature,
            },
        }

        if system_prompt:
            payload["system"] = system_prompt

        try:
            # Use explicit timeout with connect and read timeouts
            timeout = httpx.Timeout(timeout=self.timeout, connect=60.0)
            with httpx.Client(timeout=timeout) as client:
                response = client.post(url, json=payload)
                response.raise_for_status()
                data = response.json()

            return {
                "content": data.get("response", ""),
                "prompt_tokens": data.get("prompt_eval_count", 0),
                "completion_tokens": data.get("eval_count", 0),
                "tokens_used": data.get("eval_count", 0) + data.get("prompt_eval_count", 0),
            }

        except httpx.TimeoutException as e:
            logger.error(f"Ollama API timeout after {self.timeout}s: {e}")
            raise RuntimeError(f"Ollama timeout - model may be too slow on this hardware: {e}") from e
        except httpx.HTTPError as e:
            logger.error(f"Ollama API error: {e}")
            raise RuntimeError(f"Failed to generate with Ollama: {e}") from e

    def _generate_openai(
        self,
        prompt: str,
        system_prompt: str | None,
        max_tokens: int | None,
        temperature: float,
    ) -> dict[str, Any]:
        """Generate using OpenAI API."""
        if not settings.openai_api_key:
            raise ValueError("OpenAI API key not configured")

        # Using httpx directly (can be replaced with openai library)
        url = "https://api.openai.com/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {settings.openai_api_key}",
            "Content-Type": "application/json",
        }

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }

        if max_tokens:
            payload["max_tokens"] = max_tokens

        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(url, headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()

            usage = data["usage"]
            return {
                "content": data["choices"][0]["message"]["content"],
                "prompt_tokens": usage.get("prompt_tokens", 0),
                "completion_tokens": usage.get("completion_tokens", 0),
                "tokens_used": usage["total_tokens"],
            }

        except httpx.HTTPError as e:
            logger.error(f"OpenAI API error: {e}")
            raise RuntimeError(f"Failed to generate with OpenAI: {e}") from e

    def _generate_anthropic(
        self,
        prompt: str,
        system_prompt: str | None,
        max_tokens: int | None,
        temperature: float,
    ) -> dict[str, Any]:
        """Generate using Anthropic API."""
        if not settings.anthropic_api_key:
            raise ValueError("Anthropic API key not configured")

        url = "https://api.anthropic.com/v1/messages"
        headers = {
            "x-api-key": settings.anthropic_api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }

        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,
            "max_tokens": max_tokens or 4096,
        }

        if system_prompt:
            payload["system"] = system_prompt

        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(url, headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()

            return {
                "content": data["content"][0]["text"],
                "prompt_tokens": data["usage"]["input_tokens"],
                "completion_tokens": data["usage"]["output_tokens"],
                "tokens_used": data["usage"]["input_tokens"] + data["usage"]["output_tokens"],
            }

        except httpx.HTTPError as e:
            logger.error(f"Anthropic API error: {e}")
            raise RuntimeError(f"Failed to generate with Anthropic: {e}") from e

    def _generate_deepseek(
        self,
        prompt: str,
        system_prompt: str | None,
        max_tokens: int | None,
        temperature: float,
    ) -> dict[str, Any]:
        """Generate using DeepSeek API."""
        if not settings.deepseek_api_key:
            raise ValueError("DeepSeek API key not configured")

        # DeepSeek uses OpenAI-compatible API
        url = "https://api.deepseek.com/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {settings.deepseek_api_key}",
            "Content-Type": "application/json",
        }

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }

        if max_tokens:
            payload["max_tokens"] = max_tokens

        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(url, headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()

            usage = data["usage"]
            return {
                "content": data["choices"][0]["message"]["content"],
                "prompt_tokens": usage.get("prompt_tokens", 0),
                "completion_tokens": usage.get("completion_tokens", 0),
                "tokens_used": usage["total_tokens"],
            }

        except httpx.HTTPError as e:
            logger.error(f"DeepSeek API error: {e}")
            raise RuntimeError(f"Failed to generate with DeepSeek: {e}") from e

    def _generate_togetherai(
        self,
        prompt: str,
        system_prompt: str | None,
        max_tokens: int | None,
        temperature: float,
    ) -> dict[str, Any]:
        """Generate using Together AI API (open-source models)."""
        if not settings.togetherai_api_key:
            raise ValueError("Together AI API key not configured")

        # Together AI uses OpenAI-compatible API
        url = "https://api.together.ai/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {settings.togetherai_api_key}",
            "Content-Type": "application/json",
        }

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }

        if max_tokens:
            payload["max_tokens"] = max_tokens

        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(url, headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()

            usage = data["usage"]
            return {
                "content": data["choices"][0]["message"]["content"],
                "prompt_tokens": usage.get("prompt_tokens", 0),
                "completion_tokens": usage.get("completion_tokens", 0),
                "tokens_used": usage["total_tokens"],
            }

        except httpx.HTTPError as e:
            logger.error(f"Together AI API error: {e}")
            raise RuntimeError(f"Failed to generate with Together AI: {e}") from e

    def _generate_openrouter(
        self,
        prompt: str,
        system_prompt: str | None,
        max_tokens: int | None,
        temperature: float,
    ) -> dict[str, Any]:
        """Generate using OpenRouter API (access to many models including free tiers)."""
        if not settings.openrouter_api_key:
            raise ValueError("OpenRouter API key not configured")

        # Build list of models to try (primary + fallbacks)
        models_to_try = [self.model]
        if self.model.endswith(":free"):
            # Fetch available free models dynamically and add as fallbacks
            free_models = _fetch_openrouter_free_models()
            models_to_try.extend([m for m in free_models if m != self.model])

        # OpenRouter uses OpenAI-compatible API
        url = "https://openrouter.ai/api/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {settings.openrouter_api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/carlhuxley/acezero",  # Required by OpenRouter
            "X-Title": "ACEZero",
        }

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        last_error = None

        for model in models_to_try:
            payload: dict[str, Any] = {
                "model": model,
                "messages": messages,
                "temperature": temperature,
                # OpenRouter requires an explicit max_tokens. Reasoning-capable
                # models (DeepSeek, gpt-6-luna, ...) spend it on hidden
                # reasoning before emitting `content`; at 4096, gpt-6-luna
                # truncated every RED/GREEN reply of a #101 run. Billing is
                # per generated token, so a higher cap costs nothing extra.
                "max_tokens": max_tokens or _OPENROUTER_DEFAULT_MAX_TOKENS,
                # Keeps reasoning text out of the response (nothing here reads
                # result["reasoning"]). It does NOT stop the model reasoning or
                # spending max_tokens on it -- hence the larger cap above.
                "reasoning": {"exclude": True},
            }
            # Prevent silent fallback to a different provider (e.g. DeepSeek) when
            # a named Anthropic model is requested. Free-tier models keep fallbacks
            # enabled because the explicit fallback list is the point.
            if model.startswith("anthropic/") and not model.endswith(":free"):
                payload["provider"] = {"allow_fallbacks": False}

            # Retry logic with exponential backoff for rate limits
            max_retries = 3
            base_delay = 1.0  # seconds

            for attempt in range(max_retries):
                try:
                    with httpx.Client(timeout=self.timeout) as client:
                        response = client.post(url, headers=headers, json=payload)
                        response.raise_for_status()
                        data = response.json()

                    # OpenRouter returns actual model used (important for auto-routing)
                    actual_model = data.get("model", model)

                    if model != self.model:
                        logger.info(f"OpenRouter: using fallback model {model} (requested: {self.model})")

                    # Extract content, handling potential None or truncation
                    content = data["choices"][0]["message"]["content"]
                    finish_reason = data["choices"][0].get("finish_reason")
                    if content is None or finish_reason == "length":
                        if content is None:
                            last_error = RuntimeError(
                                f"{model} returned no content (finish_reason={finish_reason})"
                            )
                        else:
                            # A non-empty completion that hit max_tokens is not a
                            # success -- it's a silently truncated document (e.g.
                            # CONTEXT.md cut off mid-sentence, acezero#44).
                            # Never accept it; treat exactly like content=None so
                            # it retries/falls back instead of being written out.
                            last_error = RuntimeError(
                                f"{model} returned truncated content ({len(content)} chars, "
                                f"finish_reason=length, max_tokens={payload['max_tokens']}) "
                                "-- refusing to accept a truncated completion as success"
                            )
                        # Confirmed live at ~18% of calls against
                        # qwen/qwen3-coder-30b-a3b-instruct despite
                        # reasoning:{exclude:true} above -- an empty
                        # completion is frequently transient (the very next
                        # call to the same model often succeeds), but this
                        # used to `break` straight to "try next model"
                        # after a single occurrence, burning none of the
                        # retry budget every other transient failure mode
                        # here gets. Retry with the same backoff as 429/5xx
                        # before giving up on this model.
                        if attempt < max_retries - 1:
                            delay = base_delay * (2 ** attempt)
                            logger.warning(
                                f"OpenRouter: {last_error}, retrying in {delay}s "
                                f"(attempt {attempt + 1}/{max_retries})"
                            )
                            time.sleep(delay)
                            continue
                        else:
                            logger.warning(
                                f"OpenRouter: {model} returned no usable content after "
                                f"{max_retries} attempts, trying fallback"
                            )
                            break  # Try next model

                    usage = data.get("usage", {})
                    return {
                        "content": content,
                        "prompt_tokens": usage.get("prompt_tokens", 0),
                        "completion_tokens": usage.get("completion_tokens", 0),
                        "tokens_used": usage.get("total_tokens", 0),
                        "actual_model": actual_model,
                        "requested_model": self.model,
                        "provider": data.get("provider", "unknown"),
                        "cost_usd": usage.get("cost"),
                        "finish_reason": finish_reason,
                    }

                except httpx.HTTPStatusError as e:
                    last_error = e
                    status_code = e.response.status_code

                    # Fail fast on quota/credit exhaustion regardless of which
                    # status code the provider used for it — retrying or
                    # falling back to another model against a dead key just
                    # burns the retry budget for no benefit.
                    if _is_quota_exhausted(status_code, e.response.text):
                        logger.error(f"OpenRouter quota exhausted for {model}: {e}")
                        raise LLMQuotaExhaustedError(
                            f"OpenRouter quota/credit exhausted (status={status_code}): {e}"
                        ) from e

                    # Handle rate limiting with retry
                    if status_code == 429:
                        if attempt < max_retries - 1:
                            # Check for Retry-After header
                            retry_after = e.response.headers.get("Retry-After")
                            if retry_after:
                                delay = float(retry_after)
                            else:
                                # Exponential backoff: 1s, 2s, 4s
                                delay = base_delay * (2 ** attempt)

                            logger.warning(
                                f"OpenRouter rate limited for {model} (429), retrying in {delay}s "
                                f"(attempt {attempt + 1}/{max_retries})"
                            )
                            time.sleep(delay)
                            continue
                        else:
                            # Max retries exhausted for this model, try next fallback
                            logger.warning(f"OpenRouter: {model} rate limited after {max_retries} retries, trying fallback")
                            break

                    # Handle model not found - try next fallback
                    elif status_code == 404:
                        logger.warning(f"OpenRouter: model {model} not found (404), trying fallback")
                        break

                    # Handle server errors with retry
                    elif status_code >= 500:
                        if attempt < max_retries - 1:
                            delay = base_delay * (2 ** attempt)
                            logger.warning(
                                f"OpenRouter server error for {model} ({status_code}), retrying in {delay}s "
                                f"(attempt {attempt + 1}/{max_retries})"
                            )
                            time.sleep(delay)
                            continue
                        else:
                            logger.warning(f"OpenRouter: {model} server errors after {max_retries} retries, trying fallback")
                            break

                    else:
                        # Non-retryable HTTP error (4xx except 429 and 404)
                        logger.error(f"OpenRouter API error for {model}: {e}")
                        logger.error(f"Response: {e.response.text}")
                        raise RuntimeError(f"Failed to generate with OpenRouter: {e}") from e

                except httpx.TimeoutException as e:
                    logger.error(f"OpenRouter timeout for {model}: {e}")
                    last_error = e
                    break  # Try next model

                except httpx.HTTPError as e:
                    logger.error(f"OpenRouter API error for {model}: {e}")
                    last_error = e
                    raise RuntimeError(f"Failed to generate with OpenRouter: {e}") from e

        # All models exhausted
        raise RuntimeError(
            f"OpenRouter: all models exhausted without a usable response. "
            f"Last error: {last_error}"
        )

    def _get_default_model(self, model: str | None) -> str:
        """Get default model for provider."""
        if model:
            return model

        if self.provider == "ollama":
            return settings.ollama_default_model
        elif self.provider == "openai":
            return settings.openai_default_model
        elif self.provider == "anthropic":
            return settings.anthropic_default_model
        elif self.provider == "deepseek":
            return settings.deepseek_default_model
        elif self.provider == "togetherai":
            return settings.togetherai_default_model
        elif self.provider == "openrouter":
            return settings.openrouter_default_model
        else:
            return "unknown"

    def check_availability(self) -> bool:
        """
        Check if the LLM provider is available.

        Returns:
            True if provider is reachable and working
        """
        try:
            if self.provider == "ollama":
                url = f"{settings.ollama_base_url}/api/tags"
                with httpx.Client(timeout=5.0) as client:
                    response = client.get(url)
                    response.raise_for_status()
                return True
            else:
                # For API providers, just check if API key is configured
                if self.provider == "openai":
                    return bool(settings.openai_api_key)
                elif self.provider == "anthropic":
                    return bool(settings.anthropic_api_key)
                elif self.provider == "deepseek":
                    return bool(settings.deepseek_api_key)
                elif self.provider == "togetherai":
                    return bool(settings.togetherai_api_key)
                elif self.provider == "openrouter":
                    return bool(settings.openrouter_api_key)

        except Exception as e:
            logger.warning(f"LLM provider {self.provider} not available: {e}")
            return False

        return False


# ---------------------------------------------------------------------------
# Model version extraction
# ---------------------------------------------------------------------------

# OpenRouter and compatible providers surface the resolved model identifier in
# various response headers.  We check the most common ones in priority order.
_VERSION_HEADER_KEYS = (
    "x-model-version",
    "x-openrouter-model",
    "openai-model",
    "x-model",
    "x-ratelimit-model",
)


def extract_model_version(response_headers: dict | None) -> str | None:
    """Extract the model version string from HTTP response headers.

    Checks a prioritised list of header names used by OpenRouter and
    compatible providers.  Returns None when no version header is found.

    Args:
        response_headers: Mapping of header name → value (case-insensitive
                          lookup is performed internally).

    Returns:
        Model version string, or None.
    """
    if not response_headers:
        return None
    lower = {k.lower(): v for k, v in response_headers.items()}
    for key in _VERSION_HEADER_KEYS:
        if key in lower:
            return lower[key]
    return None
