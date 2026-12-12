"""Find the past orders most like a mail: the pointer the app adds after the whole desk, and the benchmark's retrieval."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from contextdesk.types import Desk, Profile

FOCUS_ROWS = 250  # about 26k tokens: a pointer, not a second copy of the desk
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
        names: dict[str, str] = {}
        for rows in desk.directories.values():
            for r in rows:
                code = r.get("code")
                if code:
                    names[code] = " ".join(str(r.get(c, "")) for c in ("name", "street", "postcode", "city", "email_domain"))
        self.rows = desk.history
        self.index = BM25([words(_row_text(r, names)) for r in self.rows])
        self.domain_to_customers: dict[str, list[str]] = {}
        self.sender_records: dict[str, list[dict[str, Any]]] = {}
        for r in desk.directories.get("customers", []):
            domain = str(r.get("email_domain", "")).lower()
            self.domain_to_customers.setdefault(domain, []).append(str(r.get("code")))
            self.sender_records.setdefault(domain, []).append(r)

    def _newest(self, predicate: Callable[[dict[str, Any]], bool]) -> list[int]:
        idx = [i for i, r in enumerate(self.rows) if predicate(r)]
        idx.sort(key=lambda i: (self.rows[i].get("order_date") or date.min, str(self.rows[i].get("order_no"))), reverse=True)
        return idx

    def bm25(self, mail_text: str, sender_domain: str, budget: int) -> list[dict[str, Any]]:
        """The sender's own newest orders first (when its domain is a customer's), then the best word matches."""
        customers = set(self.domain_to_customers.get(sender_domain, []))
        chosen = self._newest(lambda r: r.get("customer_code") in customers)[: min(400, budget // 2)] if customers else []
        seen = set(chosen)
        for i in self.index.top(words(mail_text), budget):
            if len(chosen) >= budget:
                break
            if i not in seen:
                seen.add(i)
                chosen.append(i)
        return [self.rows[i] for i in chosen]

    def keyed(
        self, customer: str | None, load_site: str | None, unload_site: str | None, mail_text: str, budget: int
    ) -> list[dict[str, Any]]:
        """The lane's orders, then the customer's, then the sites', then the best word matches."""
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


def focus_rows(retriever: Retriever, mail_text: str, sender_domain: str, rows: int = FOCUS_ROWS) -> list[dict[str, Any]]:
    return retriever.bm25(mail_text, sender_domain, rows)


def sender(retriever: Retriever, sender_domain: str) -> list[dict[str, Any]]:
    """The customers whose directory record carries the mail's address domain."""
    return retriever.sender_records.get(sender_domain.lower(), []) if sender_domain else []
