"""Orders: one row per order a mail asks for, by index; ingest makes the first, a reading adds the rest."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Collection
from datetime import datetime
from typing import Any, Protocol

from sub_qperator.app.models import STATUSES, OrderRecord, OrderStatus, OrderSummary, RuleAlert
from sub_qperator.app.repositories.db import Database, loads, stamp
from sub_qperator.engine.triage import Triage
from sub_qperator.types import Extraction

_SEARCH = r"""(:like IS NULL OR m.sender LIKE :like ESCAPE '\' OR m.subject LIKE :like ESCAPE '\'
    OR o.order_no LIKE :like ESCAPE '\' OR o.customer_code LIKE :like ESCAPE '\'
    OR o.customer_code IN (SELECT value FROM json_each(:codes)))"""

_SUMMARIES = f"""
SELECT o.id, o.mail_id, o.order_index, o.order_count, o.status, o.status_reason, o.customer_code, o.order_no,
       o.flag_count, o.habit_count, o.started_at, o.triage, o.draft, o.approved,
       json_extract(o.extraction, '$.summary') AS label,
       json_extract(o.extraction, '$.values') AS extracted, json_extract(o.extraction, '$.usage') AS usage,
       m.sender, m.subject, m.received_at
FROM orders AS o JOIN mails AS m ON m.id = o.mail_id
WHERE (:status IS NULL OR o.status = :status) AND {_SEARCH}
ORDER BY m.received_at DESC, o.mail_id, o.order_index
LIMIT :limit OFFSET :offset
"""

_COUNTS = f"""
SELECT o.status, count(*) AS n FROM orders AS o JOIN mails AS m ON m.id = o.mail_id
WHERE {_SEARCH} GROUP BY o.status
"""


class OrderRepo(Protocol):
    def add(self, mail_id: str, order_index: int = 0) -> int: ...
    def get(self, order_id: int) -> OrderRecord | None: ...
    def for_mail(self, mail_id: str) -> OrderRecord | None: ...
    def siblings(self, mail_id: str) -> list[OrderRecord]: ...
    def next_received(self, exclude: Collection[int] = ()) -> int | None: ...
    def claim(self) -> OrderRecord | None: ...
    def set_status(self, order_id: int, status: OrderStatus, reason: str | None = None) -> None: ...
    def save_triage(self, order_id: int, triage: Triage | None, status: OrderStatus) -> None: ...
    def save_reading(self, order_id: int, *, status: OrderStatus, reason: str | None, extraction: Extraction,
                     mail_summary: str, profile_hash: str, customer_code: str | None, flag_count: int,
                     habit_count: int, rulebook_id: int | None = None) -> None: ...
    def set_rule_alert(self, order_id: int, alert: RuleAlert | None) -> None: ...
    def open_readings(self) -> list[OrderRecord]: ...
    def remove_unapproved(self, mail_id: str, from_index: int) -> int: ...
    def save_draft(self, order_id: int, draft: dict[str, Any]) -> None: ...
    def approve(self, order_id: int, *, order_no: str, values: dict[str, Any], customer_code: str | None,
                at: datetime) -> bool: ...
    def rerun(self, order_id: int, note: str | None) -> None: ...
    def requeue_all(self, status: OrderStatus, reason: str) -> int: ...
    def order_numbers(self, prefix: str) -> list[str]: ...
    def summaries(self, *, status: OrderStatus | None, search: str | None, codes: list[str], limit: int,
                  offset: int) -> list[OrderSummary]: ...
    def counts(self, *, search: str | None, codes: list[str]) -> dict[str, int]: ...


class SqliteOrders:
    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, mail_id: str, order_index: int = 0) -> int:
        now = stamp()
        with self.db.tx() as c:
            cursor = c.execute(
                "INSERT INTO orders (mail_id, order_index, status, created_at, updated_at) "
                "VALUES (?, ?, 'received', ?, ?)",
                (mail_id, order_index, now, now),
            )
            return int(cursor.lastrowid or 0)

    def get(self, order_id: int) -> OrderRecord | None:
        with self.db.read() as c:
            row = c.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        return _record(row) if row else None

    def for_mail(self, mail_id: str) -> OrderRecord | None:
        """The mail's first order."""
        with self.db.read() as c:
            row = c.execute("SELECT * FROM orders WHERE mail_id = ? ORDER BY order_index LIMIT 1", (mail_id,)).fetchone()
        return _record(row) if row else None

    def siblings(self, mail_id: str) -> list[OrderRecord]:
        """Every order of the mail, by index."""
        with self.db.read() as c:
            rows = c.execute("SELECT * FROM orders WHERE mail_id = ? ORDER BY order_index", (mail_id,)).fetchall()
        return [_record(r) for r in rows]

    def next_received(self, exclude: Collection[int] = ()) -> int | None:
        with self.db.read() as c:
            row = c.execute(
                "SELECT id FROM orders WHERE status = 'received' AND id NOT IN (SELECT value FROM json_each(?)) "
                "ORDER BY id LIMIT 1",
                (json.dumps(list(exclude)),),
            ).fetchone()
        return int(row["id"]) if row else None

    def claim(self) -> OrderRecord | None:
        """The oldest queued order, now running."""
        now = stamp()
        with self.db.tx() as c:
            rows = c.execute(
                "UPDATE orders SET status = 'running', status_reason = NULL, attempts = attempts + 1, "
                "started_at = ?, updated_at = ? WHERE id = "
                "(SELECT id FROM orders WHERE status = 'queued' ORDER BY queued_at, id LIMIT 1) RETURNING *",
                (now, now),
            ).fetchall()
        return _record(rows[0]) if rows else None

    def set_status(self, order_id: int, status: OrderStatus, reason: str | None = None) -> None:
        now = stamp()
        with self.db.tx() as c:
            c.execute(
                "UPDATE orders SET status = ?, status_reason = ?, updated_at = ?, "
                "queued_at = CASE WHEN ? = 'queued' THEN ? ELSE queued_at END WHERE id = ?",
                (status, reason, now, status, now, order_id),
            )

    def save_triage(self, order_id: int, triage: Triage | None, status: OrderStatus) -> None:
        now = stamp()
        with self.db.tx() as c:
            c.execute(
                "UPDATE orders SET triage = ?, status = ?, updated_at = ?, "
                "queued_at = CASE WHEN ? = 'queued' THEN ? ELSE queued_at END WHERE id = ? AND status = 'received'",
                (triage.model_dump_json() if triage else None, status, now, status, now, order_id),
            )

    def save_reading(self, order_id: int, *, status: OrderStatus, reason: str | None, extraction: Extraction,
                     mail_summary: str, profile_hash: str, customer_code: str | None, flag_count: int,
                     habit_count: int, rulebook_id: int | None = None) -> None:
        """A new reading of the order, replacing the last one and any draft; an approved order is left as it is."""
        now = stamp()
        with self.db.tx() as c:
            c.execute(
                "UPDATE orders SET status = ?, status_reason = ?, extraction = ?, draft = NULL, order_count = ?, "
                "mail_summary = ?, profile_hash = ?, customer_code = ?, flag_count = ?, habit_count = ?, "
                "rulebook_id = ?, rule_alert = NULL, finished_at = ?, updated_at = ? WHERE id = ? AND status != 'approved'",
                (status, reason, extraction.model_dump_json(), extraction.order_count, mail_summary, profile_hash,
                 customer_code, flag_count, habit_count, rulebook_id, now, now, order_id),
            )

    def set_rule_alert(self, order_id: int, alert: RuleAlert | None) -> None:
        """A rule that came into force since the reading and would change it; None clears it."""
        with self.db.tx() as c:
            c.execute("UPDATE orders SET rule_alert = ?, updated_at = ? WHERE id = ? AND status = 'review'",
                      (alert.model_dump_json() if alert else None, stamp(), order_id))

    def open_readings(self) -> list[OrderRecord]:
        """The orders waiting for review with a reading: the ones a new rule can still change."""
        with self.db.read() as c:
            rows = c.execute("SELECT * FROM orders WHERE status = 'review' AND extraction IS NOT NULL ORDER BY id").fetchall()
        return [_record(r) for r in rows]

    def remove_unapproved(self, mail_id: str, from_index: int) -> int:
        """Drop the mail's orders from this index on that were never approved."""
        with self.db.tx() as c:
            cursor = c.execute(
                "DELETE FROM orders WHERE mail_id = ? AND order_index >= ? AND status != 'approved'",
                (mail_id, from_index),
            )
            return cursor.rowcount

    def save_draft(self, order_id: int, draft: dict[str, Any]) -> None:
        with self.db.tx() as c:
            c.execute("UPDATE orders SET draft = ?, updated_at = ? WHERE id = ?", (json.dumps(draft), stamp(), order_id))

    def approve(self, order_id: int, *, order_no: str, values: dict[str, Any], customer_code: str | None,
                at: datetime) -> bool:
        """False when the order is no longer open for approval."""
        with self.db.tx() as c:
            cursor = c.execute(
                "UPDATE orders SET status = 'approved', status_reason = NULL, approved = ?, draft = NULL, order_no = ?, "
                "customer_code = ?, approved_at = ?, updated_at = ? WHERE id = ? AND status IN ('review', 'failed')",
                (json.dumps(values), order_no, customer_code, stamp(at), stamp(), order_id),
            )
            return cursor.rowcount == 1

    def rerun(self, order_id: int, note: str | None) -> None:
        now = stamp()
        with self.db.tx() as c:
            c.execute(
                "UPDATE orders SET status = 'queued', status_reason = NULL, rerun_note = ?, draft = NULL, "
                "queued_at = ?, updated_at = ? WHERE id = ?",
                (note, now, now, order_id),
            )

    def requeue_all(self, status: OrderStatus, reason: str) -> int:
        now = stamp()
        with self.db.tx() as c:
            cursor = c.execute(
                "UPDATE orders SET status = 'queued', status_reason = ?, queued_at = ?, updated_at = ? WHERE status = ?",
                (reason, now, now, status),
            )
            return cursor.rowcount

    def order_numbers(self, prefix: str) -> list[str]:
        with self.db.read() as c:
            rows = c.execute(r"SELECT order_no FROM orders WHERE order_no LIKE ? ESCAPE '\'", (_like_prefix(prefix),))
            return [r["order_no"] for r in rows]

    def summaries(self, *, status: OrderStatus | None, search: str | None, codes: list[str], limit: int,
                  offset: int) -> list[OrderSummary]:
        params = {**_search(search, codes), "status": status, "limit": limit, "offset": offset}
        with self.db.read() as c:
            rows = c.execute(_SUMMARIES, params).fetchall()
        return [_summary(r) for r in rows]

    def counts(self, *, search: str | None, codes: list[str]) -> dict[str, int]:
        """Orders per status, every status listed."""
        with self.db.read() as c:
            found = {r["status"]: r["n"] for r in c.execute(_COUNTS, _search(search, codes))}
        return {status: found.get(status, 0) for status in STATUSES}


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _like_prefix(prefix: str) -> str:
    return _escape(prefix) + "%"


def _search(search: str | None, codes: list[str]) -> dict[str, Any]:
    return {"like": f"%{_escape(search)}%" if search else None, "codes": json.dumps(codes)}


def _record(row: sqlite3.Row) -> OrderRecord:
    data = dict(row)
    for column in ("triage", "extraction", "draft", "approved", "rule_alert"):
        data[column] = loads(data[column])
    return OrderRecord.model_validate(data)


def _summary(row: sqlite3.Row) -> OrderSummary:
    data = dict(row)
    for column in ("triage", "draft", "approved", "extracted", "usage"):
        data[column] = loads(data[column])
    return OrderSummary.model_validate(data)
