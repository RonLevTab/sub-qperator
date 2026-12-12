"""One request per mail: build it, call Savant, shape the answer.

``build_messages`` and ``shape`` are pure; only ``LLMClient.complete`` touches the network, so a
stored raw answer can be shaped and scored again for free.
"""

from __future__ import annotations

from typing import Any

from contextdesk.engine.client import LLMClient, RawAnswer
from contextdesk.engine.prompt import HistoryFormat, Request, build_messages
from contextdesk.engine.schema import response_format
from contextdesk.engine.shape import shape
from contextdesk.types import Desk, Extraction, Mail, Profile


def call(profile: Profile, request: Request, client: LLMClient, *, effort: str = "low", max_tokens: int = 32000) -> RawAnswer:
    return client.complete(
        request.messages,
        response_format=response_format(profile),
        effort=effort,
        max_tokens=max_tokens,
        cache_key=request.cache_key,
    )


def extract(
    profile: Profile,
    desk: Desk,
    mail: Mail,
    client: LLMClient,
    *,
    effort: str = "low",
    history_format: HistoryFormat = "csv",
    note: str | None = None,
    previous: dict[str, Any] | None = None,
    blobs: dict[str, bytes] | None = None,
    stable: str | None = None,
) -> tuple[Extraction, RawAnswer, Request]:
    request = build_messages(
        profile, desk, mail, history_format=history_format, note=note, previous=previous, blobs=blobs, stable=stable
    )
    raw = call(profile, request, client, effort=effort)
    return shape(profile, desk, mail, raw, request, effort=effort), raw, request


__all__ = ["build_messages", "call", "extract", "shape"]
