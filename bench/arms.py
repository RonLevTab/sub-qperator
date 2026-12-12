"""What each arm shows Savant. Same model, prompt, schema and checks; only the history differs.

- ``mail``: no history at all, the directories only.
- ``window:N``: the last N days of the whole desk.
- ``bm25``: the rows that best match the mail's words, up to what fits a 128k model.
- ``keyed``: retrieval keyed on the customer and sites a first, mail-only reading found.
- ``oracle``: keyed on the true customer and lane (the ceiling of retrieval).
- ``full``: the whole desk. ``full+dist``: the whole desk and 200 other customers.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from contextdesk.types import Desk, Profile

CANDIDATES = 4000  # ranked rows offered; the runner keeps as many as fit a 128k model

_WORD = re.compile(r"[0-9A-Za-zÀ-ÿ]{2,}")


def words(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text)]


@dataclass
class BM25:
    """Okapi BM25 over history rows, each row expanded with its sites' and customer's names."""

    docs: list[list[str]]
    k1: float = 1.4
    b: float = 0.75

    def __post_init__(self) -> None:
        self.n = len(self.docs)
        self.avg = sum(len(d) for d in self.docs) / max(self.n, 1)
        df: Counter[str] = Counter()
        for d in self.docs:
            df.update(set(d))
        self.idf = {w: math.log(1 + (self.n - f + 0.5) / (f + 0.5)) for w, f in df.items()}
        self.tf = [Counter(d) for d in self.docs]

    def top(self, query: list[str], k: int) -> list[int]:
        q = [w for w in set(query) if w in self.idf]
        scores: list[tuple[float, int]] = []
        for i, tf in enumerate(self.tf):
            length = len(self.docs[i])
            s = 0.0
            for w in q:
                f = tf.get(w)
                if f:
                    s += self.idf[w] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * length / self.avg))
            if s > 0:
                scores.append((s, i))
        scores.sort(key=lambda t: (-t[0], t[1]))
        return [i for _, i in scores[:k]]


def _row_text(row: dict[str, Any], names: dict[str, str]) -> str:
    parts = [str(v) for v in row.values() if v not in (None, "")]
    for key in ("customer_code", "load_site_code", "unload_site_code", "invoice_party_code"):
        code = row.get(key)
        if code and code in names:
            parts.append(names[code])
    return " ".join(parts)


class Retriever:
    def __init__(self, profile: Profile, desk: Desk) -> None:
        self.profile = profile
        self.desk = desk
        names: dict[str, str] = {}
        for rows in desk.directories.values():
            for r in rows:
                code = r.get("code")
                if code:
                    names[code] = " ".join(str(r.get(c, "")) for c in ("name", "street", "postcode", "city", "email_domain"))
        self.rows = desk.history
        self.index = BM25([words(_row_text(r, names)) for r in self.rows])
        self.domain_to_customers: dict[str, list[str]] = {}
        for r in desk.directories.get("customers", []):
            self.domain_to_customers.setdefault(str(r.get("email_domain", "")).lower(), []).append(str(r.get("code")))

    def _newest(self, predicate) -> list[int]:
        idx = [i for i, r in enumerate(self.rows) if predicate(r)]
        idx.sort(key=lambda i: (self.rows[i].get("order_date") or date.min, str(self.rows[i].get("order_no"))), reverse=True)
        return idx

    def bm25(self, mail_text: str, sender_domain: str, budget: int = CANDIDATES) -> list[dict[str, Any]]:
        chosen: list[int] = []
        customers = set(self.domain_to_customers.get(sender_domain, []))
        if customers:
            chosen += self._newest(lambda r: r.get("customer_code") in customers)[:400]
        seen = set(chosen)
        for i in self.index.top(words(mail_text), budget):
            if len(chosen) >= budget:
                break
            if i not in seen:
                seen.add(i)
                chosen.append(i)
        return [self.rows[i] for i in chosen]

    def keyed(
        self, customer: str | None, load_site: str | None, unload_site: str | None, mail_text: str, budget: int = CANDIDATES
    ) -> list[dict[str, Any]]:
        chosen: list[int] = []
        seen: set[int] = set()

        def take(idx: list[int]) -> None:
            for i in idx:
                if len(chosen) >= budget:
                    return
                if i not in seen:
                    seen.add(i)
                    chosen.append(i)

        if customer:
            take(self._newest(lambda r: r.get("customer_code") == customer
                              and (not load_site or r.get("load_site_code") == load_site)
                              and (not unload_site or r.get("unload_site_code") == unload_site)))
            take(self._newest(lambda r: r.get("customer_code") == customer))
        sites = {s for s in (load_site, unload_site) if s}
        if sites:
            take(self._newest(lambda r: r.get("load_site_code") in sites or r.get("unload_site_code") in sites))
        take(self.index.top(words(mail_text), budget))
        return [self.rows[i] for i in chosen]


def window(desk: Desk, days: int, end: date) -> list[dict[str, Any]]:
    start = end - timedelta(days=days)
    return [r for r in desk.history if (r.get("order_date") or date.min) > start]
