"""The pointer: the sender's records and the past orders most like a mail, read after the whole desk.

Every column it reads is named by the profile: the history's key, date and customer, the customer
directory's domain, and each code field's directory record.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from typing import Any

from sub_qperator.engine.prompt import HistoryFormat, build_messages
from sub_qperator.types import Desk, Mail, Profile

POINTER_ROWS = 250  # about 26k tokens: a pointer, not a second copy of the desk
KEYED_CANDIDATES = 4000  # ranked rows offered; the window keeps as many as fit
WINDOW_TOKENS = 120_000  # a 128k model's window, less room for the answer
SELECTION = "a selection of the desk's orders chosen for this mail; other orders exist"
WORD_SLOTS = ("name", "street", "postcode", "city")  # the fill slots whose words a code adds to its row
_WORD = re.compile(r"[0-9A-Za-zÀ-ÿ]{2,}")

Row = dict[str, Any]
Keys = tuple[str | None, str | None, str | None]  # the customer, the pickup site, the delivery site


def words(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text)]


@dataclass
class BM25:
    """Okapi BM25 over history rows, each row expanded with its codes' directory records."""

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


def record_words(profile: Profile, desk: Desk) -> dict[str, dict[str, str]]:
    """For each code field with a record (a fill), its codes to the record's name and address and mail domain."""
    out: dict[str, dict[str, str]] = {}
    for f in profile.fields:
        if f.type != "code" or not f.fill or f.table is None:
            continue
        table = profile.table(f.table)
        columns = [f.fill[s] for s in WORD_SLOTS if s in f.fill] + ([table.domain] if table.domain else [])
        out[f.key] = {
            r[table.key]: " ".join(str(r.get(c, "")) for c in columns)
            for r in desk.directories.get(table.name, [])
            if r.get(table.key)
        }
    return out


def _row_text(row: Row, records: dict[str, dict[str, str]]) -> str:
    parts = [str(v) for v in row.values() if v not in (None, "")]
    for key, text in records.items():
        code = row.get(key)
        if code and code in text:
            parts.append(text[code])
    return " ".join(parts)


def _by_domain(profile: Profile, desk: Desk) -> dict[str, list[Row]]:
    table = profile.customers
    if table is None or table.domain is None:
        return {}
    out: dict[str, list[Row]] = {}
    for r in desk.directories.get(table.name, []):
        out.setdefault(str(r.get(table.domain, "")).lower(), []).append(r)
    return out


def lane_fields(profile: Profile) -> tuple[str | None, str | None, str | None]:
    """The fields keyed search keys on: the customer's, and the ones whose role is the pickup or delivery site."""
    roles = {f.role: f.key for f in profile.fields if f.role}
    return profile.customer_key, roles.get("pickup.site"), roles.get("delivery.site")


def order_keys(profile: Profile, orders: list[dict[str, Any]]) -> list[Keys]:
    """Each order's customer and lane, as a first reading of the mail gave them."""
    columns = lane_fields(profile)

    def text(value: Any) -> str | None:
        return str(value) if value not in (None, "") else None

    keys = [tuple(text(o.get(c)) if c else None for c in columns) for o in orders]
    return keys or [(None, None, None)]  # type: ignore[return-value]


class Retriever:
    """The desk's history, ranked for a mail: the sender's newest orders, then the rows most like its words."""

    def __init__(self, profile: Profile, desk: Desk) -> None:
        self.table, customers = profile.history, profile.customers
        self.customer_column = self.table.customer if self.table else None
        _, self.load_column, self.unload_column = lane_fields(profile)
        self.code_column = customers.key if customers else ""
        self.rows = desk.history
        records = record_words(profile, desk)
        self.index = BM25([words(_row_text(r, records)) for r in self.rows])
        self.senders = _by_domain(profile, desk)

    def sender_records(self, sender_domain: str) -> list[Row]:
        """The customers whose directory record carries the mail's address domain."""
        return self.senders.get(sender_domain.lower(), []) if sender_domain else []

    def newest(self, predicate: Callable[[Row], bool]) -> list[int]:
        """The rows that match, newest first."""
        table = self.table
        if table is None:
            return []
        idx = [i for i, r in enumerate(self.rows) if predicate(r)]
        idx.sort(key=lambda i: (self.rows[i].get(table.date) or date.min, str(self.rows[i].get(table.key))),
                 reverse=True)
        return idx

    def bm25(self, mail_text: str, sender_domain: str, budget: int) -> list[Row]:
        """The sender's own newest orders first (when its domain is a customer's), then the best word matches."""
        codes = {str(r.get(self.code_column)) for r in self.sender_records(sender_domain)}
        chosen = self.newest(lambda r: r.get(self.customer_column) in codes)[: min(400, budget // 2)] if codes else []
        seen = set(chosen)
        for i in self.index.top(words(mail_text), budget):
            if len(chosen) >= budget:
                break
            if i not in seen:
                seen.add(i)
                chosen.append(i)
        return [self.rows[i] for i in chosen]


    def keyed(self, customer: str | None, load_site: str | None, unload_site: str | None, mail_text: str,
              budget: int) -> list[Row]:
        """The lane's orders, then the customer's, then the sites', then the best word matches."""

        def on_lane(row: Row) -> bool:
            return ((not load_site or not self.load_column or row.get(self.load_column) == load_site)
                    and (not unload_site or not self.unload_column or row.get(self.unload_column) == unload_site))

        ranked: list[list[int]] = []
        if customer:
            own = self.newest(lambda r: r.get(self.customer_column) == customer)
            ranked += [[i for i in own if on_lane(self.rows[i])], own]
        sites = {s for s in (load_site, unload_site) if s}
        if sites:
            ranked.append(self.newest(lambda r: r.get(self.load_column) in sites or r.get(self.unload_column) in sites))
        ranked.append(self.index.top(words(mail_text), budget))
        chosen = list(dict.fromkeys(i for idx in ranked for i in idx))[:budget]
        return [self.rows[i] for i in chosen]

    def keyed_rows(self, keys: list[Keys], mail_text: str, budget: int = KEYED_CANDIDATES) -> list[Row]:
        """Each order's keyed rows in turn, so every load of a mail gets its share of the window."""
        ranked = [self.keyed(*k, mail_text, budget) for k in dict.fromkeys(keys)]
        key = self.table.key if self.table else ""
        rows: list[Row] = []
        seen: set[str] = set()
        for i in range(max((len(r) for r in ranked), default=0)):
            for r in ranked:
                if i < len(r) and (no := str(r[i].get(key))) not in seen:
                    seen.add(no)
                    rows.append(r[i])
        return rows


def fit_history(profile: Profile, desk: Desk, rows: list[Row], mail: Mail, *, history_format: HistoryFormat = "csv",
                limit: int = WINDOW_TOKENS) -> Desk:
    """The desk with the best-ranked rows that fit a 128k model with everything else in the request."""
    n = len(rows)
    while True:
        view = replace(desk, history=rows[:n], history_scope=SELECTION)
        tokens = build_messages(profile, view, mail, history_format=history_format).est_tokens
        if tokens <= limit or n == 0:
            return view
        n = max(0, min(n - 1, int(n * limit / tokens * 0.99)))


def with_pointer(desk: Desk, retriever: Retriever, mail: Mail, rows: int = POINTER_ROWS) -> Desk:
    """The desk with this mail's pointer: the sender's directory records and the past orders most like the mail."""
    domain = mail.sender_domain
    return replace(desk, pointer=retriever.bm25(mail.text(), domain, rows),
                   sender_records=retriever.sender_records(domain))
