"""What each arm shows Savant. Same model, prompt, schema and checks; only the history differs.

- ``mail``: no history at all, the directories only.
- ``window60`` / ``window180``: the last N days of the whole desk.
- ``bm25``: the sender's newest orders and the rows that best match the mail's words, as many as fit a 128k model.
- ``keyed``: retrieval keyed on the customer and sites a first, mail-only reading found, as many as fit a 128k model.
- ``oracle``: keyed on the true customer and lane (the ceiling of retrieval).
- ``full``: the whole desk. ``full_dist``: the whole desk and 200 other customers.
- ``full_focus``: the whole desk, then the pointer: the 250 past orders most like the mail just before it.
- ``full_keyed``: the whole desk, then keyed search's rows as the pointer: the 250 it ranks first, from the
  customer and sites a first, mail-only reading found.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sub_qperator.engine.pointer import KEYED_CANDIDATES, Retriever
from sub_qperator.types import Desk

CANDIDATES = KEYED_CANDIDATES  # ranked rows offered; the runner keeps as many as fit a 128k model


def window(desk: Desk, days: int, end: date) -> list[dict[str, Any]]:
    start = end - timedelta(days=days)
    return [r for r in desk.history if (r.get("order_date") or date.min) > start]


def keyed(retriever: Retriever, customer: str | None, load_site: str | None, unload_site: str | None,
          mail_text: str, budget: int) -> list[dict[str, Any]]:
    """The lane's orders, then the customer's, then the sites', then the best word matches (the engine's ranking)."""
    return retriever.keyed(customer, load_site, unload_site, mail_text, budget)
