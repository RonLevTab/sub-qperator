"""One request per mail: build it, call Savant, shape the answer.

``build_messages`` and ``shape`` are pure; only ``LLMClient.complete`` touches the network, so a
stored raw answer can be shaped and scored again for free.
"""

from __future__ import annotations

import json
from typing import Any

from contextdesk.engine.client import LLMClient, RawAnswer
from contextdesk.engine.prompt import HistoryFormat, Request, build_messages
from contextdesk.engine.schema import response_format
from contextdesk.engine.shape import shape
from contextdesk.types import Desk, Mail, Profile, Reading


def call(profile: Profile, request: Request, client: LLMClient, *, effort: str = "low", max_tokens: int = 48000) -> RawAnswer:
    return client.complete(
        request.messages,
        response_format=response_format(profile),
        effort=effort,
        max_tokens=max_tokens,
        cache_key=request.cache_key,
    )


def answered(raw: RawAnswer) -> bool:
    """False for an answer worth asking again: cut off, not JSON, or no orders. Transport errors were retried by the client."""
    if raw.error:
        return True
    if raw.finish_reason == "length" or not raw.content:
        return False
    try:
        return bool(json.loads(raw.content).get("orders"))
    except (ValueError, AttributeError):
        return False


def call_answered(profile: Profile, request: Request, client: LLMClient, *, effort: str = "low", attempts: int = 2) -> RawAnswer:
    """A mail that reaches Savant asks for at least one order, so a cut-off, unreadable or empty answer is asked again."""
    raw = call(profile, request, client, effort=effort)
    for _ in range(attempts - 1):
        if answered(raw):
            break
        again = call(profile, request, client, effort=effort)
        again.usage = {k: (raw.usage.get(k) or 0) + (again.usage.get(k) or 0) for k in raw.usage.keys() | again.usage.keys()}
        again.latency_ms += raw.latency_ms
        again.attempts += raw.attempts
        raw = again
    return raw


def extract(
    profile: Profile,
    desk: Desk,
    mail: Mail,
    client: LLMClient,
    *,
    effort: str = "low",
    history_format: HistoryFormat = "csv",
    note: str | None = None,
    previous: list[dict[str, Any]] | None = None,
    blobs: dict[str, bytes] | None = None,
    stable: str | None = None,
) -> tuple[Reading, RawAnswer, Request]:
    request = build_messages(
        profile, desk, mail, history_format=history_format, note=note, previous=previous, blobs=blobs, stable=stable
    )
    raw = call_answered(profile, request, client, effort=effort)
    return shape(profile, desk, mail, raw, request, effort=effort), raw, request


__all__ = ["answered", "build_messages", "call", "call_answered", "extract", "shape"]
