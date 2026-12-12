"""The SubQ client: one chat completion, retried the way SubQ's docs ask, with usage recorded.

SubQ is OpenAI-compatible, so this is the official ``openai`` SDK pointed at ``api.subq.ai``.
A 429 carries no Retry-After header, so it is retried with exponential backoff and jitter; a 400
is a request we must fix, so it is not retried.
"""

from __future__ import annotations

import os
import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import openai

DEFAULT_BASE_URL = "https://api.subq.ai/v1"
DEFAULT_MODEL = "subq-savant-1.4"


@dataclass
class RawAnswer:
    content: str | None
    reasoning: str | None
    finish_reason: str | None
    usage: dict[str, int]
    latency_ms: int
    attempts: int
    model: str
    error: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class LLMClient(Protocol):
    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        response_format: dict[str, Any] | None,
        effort: str,
        max_tokens: int,
        cache_key: str | None,
        metadata: dict[str, str] | None = None,
    ) -> RawAnswer: ...


def load_env(path: str | Path = ".env") -> None:
    """Read KEY=VALUE lines into the environment, leaving variables already set alone."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and key and not key.startswith("#") and key not in os.environ:
            os.environ[key] = value.strip().strip('"').strip("'")


def _usage(response: Any) -> dict[str, int]:
    u = getattr(response, "usage", None)
    if u is None:
        return {}
    prompt_details = getattr(u, "prompt_tokens_details", None)
    completion_details = getattr(u, "completion_tokens_details", None)
    return {
        "prompt_tokens": int(getattr(u, "prompt_tokens", 0) or 0),
        "cached_tokens": int(getattr(prompt_details, "cached_tokens", 0) or 0) if prompt_details else 0,
        "completion_tokens": int(getattr(u, "completion_tokens", 0) or 0),
        "reasoning_tokens": int(getattr(completion_details, "reasoning_tokens", 0) or 0) if completion_details else 0,
    }


class SubQClient:
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout_s: float = 1200,
        max_attempts: int = 8,
    ) -> None:
        self.model = model or os.environ.get("SUBQ_MODEL", DEFAULT_MODEL)
        self.max_attempts = max_attempts
        self._client = openai.OpenAI(
            api_key=api_key or os.environ["SUBQ_API_KEY"],
            base_url=base_url or os.environ.get("SUBQ_BASE_URL", DEFAULT_BASE_URL),
            timeout=timeout_s,
            max_retries=0,
        )

    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        response_format: dict[str, Any] | None,
        effort: str = "high",
        max_tokens: int = 32000,
        cache_key: str | None = None,
        metadata: dict[str, str] | None = None,
    ) -> RawAnswer:
        body: dict[str, Any] = {"reasoning_effort": effort}
        if cache_key:
            body["prompt_cache_key"] = cache_key
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "extra_body": body,
        }
        if response_format is not None:
            kwargs["response_format"] = response_format
        if metadata:
            kwargs["metadata"] = metadata
        started = time.monotonic()
        last_error = ""
        rate_limited = False
        for attempt in range(1, self.max_attempts + 1):
            try:
                response = self._client.chat.completions.create(**kwargs)
            except openai.RateLimitError as exc:
                last_error = f"RateLimitError: {str(exc)[:300]}"
                rate_limited = True
            except (openai.APITimeoutError, openai.APIConnectionError, openai.InternalServerError) as exc:
                last_error = f"{type(exc).__name__}: {str(exc)[:300]}"
                rate_limited = False
            except openai.APIStatusError as exc:
                if exc.status_code in (408, 409, 425, 429) or exc.status_code >= 500:
                    last_error = f"HTTP {exc.status_code}: {str(exc)[:300]}"
                else:
                    return RawAnswer(None, None, None, {}, _ms(started), attempt, self.model, f"HTTP {exc.status_code}: {str(exc)[:500]}")
            else:
                choice = response.choices[0]
                message = choice.message
                extra = getattr(message, "model_extra", None) or {}
                return RawAnswer(
                    content=message.content,
                    reasoning=extra.get("reasoning") if isinstance(extra, dict) else None,
                    finish_reason=choice.finish_reason,
                    usage=_usage(response),
                    latency_ms=_ms(started),
                    attempts=attempt,
                    model=getattr(response, "model", self.model) or self.model,
                )
            if attempt < self.max_attempts:
                # A 429 has no Retry-After; a refused concurrent-token request waits for one in flight to end.
                wait = min(120.0, 20.0 * attempt) if rate_limited else min(60.0, 2.0 * 2 ** (attempt - 1))
                time.sleep(wait * random.uniform(0.7, 1.0))
        return RawAnswer(None, None, None, {}, _ms(started), self.max_attempts, self.model, last_error or "failed")


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)
