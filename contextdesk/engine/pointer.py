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

from contextdesk.types import Desk, Mail, Profile

POINTER_ROWS = 250  # about 26k tokens: a pointer, not a second copy of the desk
WORD_SLOTS = ("name", "street", "postcode", "city")  # the fill slots whose words a code adds to its row
_WORD = re.compile(r"[0-9A-Za-zÀ-ÿ]{2,}")

Row = dict[str, Any]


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


class Retriever:
    """The desk's history, ranked for a mail: the sender's newest orders, then the rows most like its words."""

    def __init__(self, profile: Profile, desk: Desk) -> None:
        self.table, customers = profile.history, profile.customers
        self.customer_column = self.table.customer if self.table else None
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


def with_pointer(desk: Desk, retriever: Retriever, mail: Mail, rows: int = POINTER_ROWS) -> Desk:
    """The desk with this mail's pointer: the sender's directory records and the past orders most like the mail."""
    domain = mail.sender_domain
    return replace(desk, pointer=retriever.bm25(mail.text(), domain, rows),
                   sender_records=retriever.sender_records(domain))
