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

from contextdesk.engine.pointer import Retriever, words
from contextdesk.types import Desk

CANDIDATES = 4000  # ranked rows offered; the runner keeps as many as fit a 128k model


def window(desk: Desk, days: int, end: date) -> list[dict[str, Any]]:
    start = end - timedelta(days=days)
    return [r for r in desk.history if (r.get("order_date") or date.min) > start]


def _on_lane(row: dict[str, Any], load_site: str | None, unload_site: str | None) -> bool:
    return (not load_site or row.get("load_site_code") == load_site) and (
        not unload_site or row.get("unload_site_code") == unload_site
    )


def keyed(retriever: Retriever, customer: str | None, load_site: str | None, unload_site: str | None,
          mail_text: str, budget: int) -> list[dict[str, Any]]:
    """The lane's orders, then the customer's, then the sites', then the best word matches."""
    ranked: list[list[int]] = []
    if customer:
        own = retriever.newest(lambda r: r.get("customer_code") == customer)
        ranked += [[i for i in own if _on_lane(retriever.rows[i], load_site, unload_site)], own]
    sites = {s for s in (load_site, unload_site) if s}
    if sites:
        ranked.append(retriever.newest(lambda r: r.get("load_site_code") in sites or r.get("unload_site_code") in sites))
    ranked.append(retriever.index.top(words(mail_text), budget))
    chosen = list(dict.fromkeys(i for idx in ranked for i in idx))[:budget]
    return [retriever.rows[i] for i in chosen]
