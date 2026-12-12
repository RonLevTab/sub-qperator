"""What each arm shows Savant. Same model, prompt, schema and checks; only the history differs.

- ``mail``: no history at all, the directories only.
- ``window60`` / ``window180``: the last N days of the whole desk.
- ``bm25``: the sender's newest orders and the rows that best match the mail's words, as many as fit a 128k model.
- ``keyed``: retrieval keyed on the customer and sites a first, mail-only reading found, as many as fit a 128k model.
- ``oracle``: keyed on the true customer and lane (the ceiling of retrieval).
- ``full``: the whole desk. ``full_dist``: the whole desk and 200 other customers.
- ``full_focus``: the whole desk, then the 250 past orders most like the mail just before it.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from contextdesk.engine.focus import BM25, Retriever, words
from contextdesk.types import Desk

CANDIDATES = 4000  # ranked rows offered; the runner keeps as many as fit a 128k model

__all__ = ["BM25", "CANDIDATES", "Retriever", "window", "words"]


def window(desk: Desk, days: int, end: date) -> list[dict[str, Any]]:
    start = end - timedelta(days=days)
    return [r for r in desk.history if (r.get("order_date") or date.min) > start]
