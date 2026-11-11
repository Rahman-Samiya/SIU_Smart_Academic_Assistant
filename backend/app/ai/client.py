"""Claude API access for the whole app.

One entry point: `ai.structured(...)` sends a prompt and returns a validated Pydantic object
(structured outputs), so callers never parse free text. Requests use the server-side refusal
fallback (`fallbacks: "default"`), so a safety decline is retried on Anthropic's recommended
fallback model automatically. Tests replace the client with a fake via `set_ai_client`.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from collections.abc import Iterator
from typing import Any, Literal, Protocol, TypeVar

import anthropic
from pydantic import BaseModel, ValidationError

from app.core.config import get_settings
from app.core.rate_limit import RateLimiter
from app.services.errors import ServiceError

log = logging.getLogger("siu.ai")
T = TypeVar("T", bound=BaseModel)
Effort = Literal["low", "medium", "high"]

FALLBACK_BETA = "server-side-fallback-2026-07-01"
_PLACEHOLDER_KEYS = {"", "your_key_here", "changeme", "change_me"}


class AIUnavailable(ServiceError):
    def __init__(self, message: str = "AI features need an Anthropic API key. Add ANTHROPIC_API_KEY to the .env "
                                      "file and restart the backend."):
        super().__init__(message, status_code=503)


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""
    seconds: float = 0.0


@dataclass
class StreamEnd:
    """Last item of `stream_text`: why generation stopped, and the token usage."""
    usage: Usage
    stop_reason: str | None


class AIRefused(ServiceError):
    """The model (and its fallback) declined. Any streamed text must be discarded."""

    def __init__(self):
        super().__init__("The AI declined this request.", status_code=422)


class AIClient(Protocol):
    model: str

    def structured(self, *, system: str, content: list[dict[str, Any]] | str, output: type[T],
                   effort: Effort = "medium", max_tokens: int = 16000) -> tuple[T, Usage]: ...

    def stream_text(self, *, system: str, messages: list[dict[str, Any]], effort: Effort = "low",
                    max_tokens: int = 2000) -> Iterator[str | StreamEnd]: ...


def _api_error(exc: Exception) -> ServiceError:
    """One readable error for every way an API call can fail."""
    if isinstance(exc, anthropic.AuthenticationError):
        return AIUnavailable("The Anthropic API key in .env was rejected. Check ANTHROPIC_API_KEY.")
    if isinstance(exc, anthropic.PermissionDeniedError):
        return AIUnavailable("The Anthropic API key can't use this model. Check CLAUDE_MODEL in .env.")
    if isinstance(exc, anthropic.RateLimitError):
        return ServiceError("The AI service is busy right now. Try again in a minute.", status_code=503)
    if isinstance(exc, anthropic.BadRequestError):
        log.warning("Claude rejected a request: %s", exc.message)
        return ServiceError("The AI couldn't process this request. Try a shorter or simpler input.", status_code=422)
    if isinstance(exc, anthropic.APIStatusError):
        log.warning("Claude API error %s: %s", exc.status_code, exc.message)
        return ServiceError("The AI service had an error. Try again shortly.", status_code=503)
    return ServiceError("Can't reach the AI service. Check the internet connection.", status_code=503)


class ClaudeClient:
    """The real client: Claude API through the official SDK."""

    def __init__(self, api_key: str, model: str, http_client=None):
        self.model = model
        # Retries cover 429 / 5xx / connection errors (SDK default: 2). Generation can take a while.
        self._client = anthropic.Anthropic(api_key=api_key, timeout=180.0, max_retries=2,
                                           **({"http_client": http_client} if http_client else {}))

    def structured(self, *, system: str, content: list[dict[str, Any]] | str, output: type[T],
                   effort: Effort = "medium", max_tokens: int = 16000) -> tuple[T, Usage]:
        started = time.perf_counter()
        try:
            raw = self._client.beta.messages.with_raw_response.parse(
                model=self.model,
                max_tokens=max_tokens,
                # The system prompt is stable per feature, so it is cached across requests.
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": content}],
                output_config={"effort": effort},
                output_format=output,
                betas=[FALLBACK_BETA],
                fallbacks="default",
            )
        except (anthropic.APIStatusError, anthropic.APIConnectionError) as exc:
            raise _api_error(exc) from exc

        # Check why generation stopped before validating: a refusal or a cut-off answer isn't valid JSON.
        body = raw.http_response.json()
        stop = body.get("stop_reason")
        if stop == "refusal":
            raise ServiceError("The AI declined this request. Rephrase it and try again.", status_code=422)
        if stop == "max_tokens":
            raise ServiceError("The AI's answer was cut off. Ask for fewer items at once.", status_code=422)
        try:
            response = raw.parse()
        except ValidationError as exc:
            log.warning("Claude returned output that doesn't match the schema: %s", exc)
            raise ServiceError("The AI's answer couldn't be read. Try again.", status_code=502) from exc
        if response.parsed_output is None:
            raise ServiceError("The AI's answer couldn't be read. Try again.", status_code=502)
        usage = Usage(response.usage.input_tokens, response.usage.output_tokens, response.model,
                      round(time.perf_counter() - started, 2))
        log.info("claude %s in=%s out=%s %.1fs", usage.model, usage.input_tokens, usage.output_tokens, usage.seconds)
        return response.parsed_output, usage

    def stream_text(self, *, system: str, messages: list[dict[str, Any]], effort: Effort = "low",
                    max_tokens: int = 2000) -> Iterator[str | StreamEnd]:
        """Yield text as Claude writes it, then one StreamEnd. Raises AIRefused when the whole
        fallback chain declines (the caller throws away what was streamed)."""
        started = time.perf_counter()
        try:
            with self._client.beta.messages.stream(
                model=self.model,
                max_tokens=max_tokens,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=messages,
                output_config={"effort": effort},
                betas=[FALLBACK_BETA],
                fallbacks="default",
            ) as stream:
                for event in stream:
                    if event.type == "text":
                        yield event.text
                final = stream.get_final_message()
        except (anthropic.APIStatusError, anthropic.APIConnectionError) as exc:
            raise _api_error(exc) from exc
        if final.stop_reason == "refusal":
            raise AIRefused()
        usage = Usage(final.usage.input_tokens, final.usage.output_tokens, final.model,
                      round(time.perf_counter() - started, 2))
        log.info("claude stream %s in=%s out=%s %.1fs", usage.model, usage.input_tokens, usage.output_tokens,
                 usage.seconds)
        yield StreamEnd(usage, final.stop_reason)


_override: AIClient | None = None
_cached: tuple[str, str, ClaudeClient] | None = None
limiter = RateLimiter(limit=get_settings().ai_calls_per_hour, window_seconds=3600)


def set_ai_client(client: AIClient | None) -> None:
    """Tests: install a fake client (None restores the real one)."""
    global _override
    _override = client


def ai_enabled() -> bool:
    return _override is not None or get_settings().anthropic_api_key.strip() not in _PLACEHOLDER_KEYS


def get_ai(user_id: int | None = None) -> AIClient:
    """The AI client, or a clear 503 when no key is configured. Counts one call against the
    user's hourly allowance."""
    if user_id is not None:
        ok, wait = limiter.hit(f"user:{user_id}")
        if not ok:
            raise ServiceError(f"You've used your AI allowance for this hour. Try again in {wait // 60 + 1} minutes.",
                               status_code=429)
    if _override is not None:
        return _override
    s = get_settings()
    key = s.anthropic_api_key.strip()
    if key in _PLACEHOLDER_KEYS:
        raise AIUnavailable()
    global _cached
    if _cached is None or _cached[0] != key or _cached[1] != s.claude_model:
        _cached = (key, s.claude_model, ClaudeClient(key, s.claude_model))
    return _cached[2]


def model_name() -> str:
    return _override.model if _override is not None else get_settings().claude_model
