"""The SubQ client: one chat completion, retried the way SubQ's docs ask, with usage recorded.

SubQ is OpenAI-compatible, so this is the official ``openai`` SDK pointed at ``api.subq.ai``.
A 429 carries no Retry-After header, so it is retried with exponential backoff and jitter; a 400
is a request we must fix, so it is not retried.

Streamed, a call that goes quiet for ``idle_s`` is a stall and is tried again, and an answer that turns into
blank space is cut off as a runaway instead of running on to the output cap.
"""

from __future__ import annotations

import os
import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import httpx
import openai

DEFAULT_BASE_URL = "https://api.subq.ai/v1"
DEFAULT_MODEL = "subq-savant-1.4"

# how a failed call's error begins, so a reader can tell why without parsing the text
RATE_LIMITED = openai.RateLimitError.__name__
TIMED_OUT = openai.APITimeoutError.__name__
KEY_REFUSED = openai.AuthenticationError.__name__
RUNAWAY = "runaway"  # the finish_reason of an answer cut off when it turned into blank space
RUNAWAY_CHARS = 2000


def http_error(status: int) -> str:
    return f"HTTP {status}"


def subq_url(given: str | None = None) -> str:
    """SubQ's address: the one given, else ``SUBQ_BASE_URL``, else the public API."""
    return (given or os.environ.get("SUBQ_BASE_URL", DEFAULT_BASE_URL)).rstrip("/")


def backoff(attempt: int, *, rate_limited: bool = False) -> float:
    """Seconds to wait after a failed attempt. A 429 carries no Retry-After, and a request refused over
    the concurrent-token limit waits for one in flight to end."""
    wait = min(120.0, 20.0 * attempt) if rate_limited else min(60.0, 2.0 * 2 ** (attempt - 1))
    return wait * random.uniform(0.7, 1.0)


@dataclass
class RawAnswer:
    content: str | None = None
    reasoning: str | None = None
    finish_reason: str | None = None
    usage: dict[str, int] = field(default_factory=dict)
    latency_ms: int = 0
    attempts: int = 1
    model: str = ""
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
        stream: bool | None = None,
        idle_s: float = 300,
    ) -> None:
        self.model = model or os.environ.get("SUBQ_MODEL", DEFAULT_MODEL)
        self.max_attempts = max_attempts
        self.stream = os.environ.get("SUBQ_STREAM", "0") == "1" if stream is None else stream
        self.idle_s = idle_s
        self.timeout_s = timeout_s
        self._client = openai.OpenAI(
            api_key=api_key or os.environ["SUBQ_API_KEY"],
            base_url=subq_url(base_url),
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
        started = time.monotonic()
        last_error = ""
        rate_limited = False
        for attempt in range(1, self.max_attempts + 1):
            try:
                if self.stream:
                    return self._streamed(kwargs, started, attempt)
                response = self._client.chat.completions.create(**kwargs)
            except openai.RateLimitError as exc:
                last_error = f"{RATE_LIMITED}: {str(exc)[:300]}"
                rate_limited = True
            except (openai.APITimeoutError, openai.APIConnectionError, openai.InternalServerError) as exc:
                last_error = f"{type(exc).__name__}: {str(exc)[:300]}"
                rate_limited = False
            except openai.APIStatusError as exc:
                if exc.status_code in (408, 409, 425, 429) or exc.status_code >= 500:
                    last_error = f"{http_error(exc.status_code)}: {str(exc)[:300]}"
                else:
                    return RawAnswer(latency_ms=_ms(started), attempts=attempt, model=self.model,
                                     error=f"{http_error(exc.status_code)}: {str(exc)[:500]}")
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
                time.sleep(backoff(attempt, rate_limited=rate_limited))
        return RawAnswer(latency_ms=_ms(started), attempts=self.max_attempts, model=self.model,
                         error=last_error or "failed")


    def _streamed(self, kwargs: dict[str, Any], started: float, attempt: int) -> RawAnswer:
        """One streamed call: the read timeout is the longest quiet gap allowed between chunks."""
        timeout = httpx.Timeout(self.timeout_s, connect=30.0, read=self.idle_s)
        stream = self._client.chat.completions.create(**kwargs, stream=True, stream_options={"include_usage": True},
                                                      timeout=timeout)
        content: list[str] = []
        reasoning: list[str] = []
        finish: str | None = None
        usage: dict[str, int] = {}
        model = self.model
        blank = 0  # blank characters at the end of the answer so far
        try:
            for chunk in stream:
                model = getattr(chunk, "model", None) or model
                if getattr(chunk, "usage", None):
                    usage = _usage(chunk)
                if not chunk.choices:
                    continue
                choice = chunk.choices[0]
                delta = choice.delta
                extra = getattr(delta, "model_extra", None) or {}
                if isinstance(extra, dict) and extra.get("reasoning"):
                    reasoning.append(str(extra["reasoning"]))
                if delta.content:
                    content.append(delta.content)
                    text = delta.content
                    blank = blank + len(text) if not text.strip() else len(text) - len(text.rstrip())
                    if blank > RUNAWAY_CHARS:
                        finish = RUNAWAY
                        break
                if choice.finish_reason:
                    finish = choice.finish_reason
        finally:
            stream.close()
        return RawAnswer(content="".join(content) or None, reasoning="".join(reasoning) or None, finish_reason=finish,
                         usage=usage, latency_ms=_ms(started), attempts=attempt, model=model)


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)
