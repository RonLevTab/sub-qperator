"""The desk's rulebooks: each build of the rulebook, and its rules. A build is kept; the newest ready one is in use."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Protocol

from sub_qperator.app.models import StoredRulebook
from sub_qperator.app.repositories.db import Database, loads, stamp
from sub_qperator.types import Rule, Rulebook, Usage


class RulesRepo(Protocol):
    def start(self, method: str, at: datetime) -> int: ...
    def finish(self, rulebook_id: int, book: Rulebook, at: datetime) -> None: ...
    def fail(self, rulebook_id: int, error: str, at: datetime) -> None: ...
    def current(self) -> StoredRulebook | None: ...
    def newest(self) -> StoredRulebook | None: ...
    def get(self, rulebook_id: int) -> StoredRulebook | None: ...


class SqliteRules:
    def __init__(self, db: Database) -> None:
        self.db = db

    def start(self, method: str, at: datetime) -> int:
        with self.db.tx() as c:
            cursor = c.execute("INSERT INTO rulebooks (status, method, started_at) VALUES ('building', ?, ?)",
                               (method, stamp(at)))
            return int(cursor.lastrowid or 0)

    def finish(self, rulebook_id: int, book: Rulebook, at: datetime) -> None:
        """The build and its rules land together: ready with every rule, or failed with none."""
        with self.db.tx() as c:
            c.execute(
                "UPDATE rulebooks SET status = ?, mails = ?, mails_through = ?, summary = ?, error = ?, usage = ?, "
                "finished_at = ? WHERE id = ?",
                ("failed" if book.error else "ready", book.mails, stamp(book.through) if book.through else None,
                 book.summary, book.error, book.usage.model_dump_json() if book.usage else None, stamp(at), rulebook_id),
            )
            if book.error:
                return
            c.executemany(
                "INSERT INTO rules (rulebook_id, id, field, covers, codes, replaces, value, starts, ends, state, mail, "
                "mail_id, quote, later, note, flags, verified) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(rulebook_id, r.id, r.field, r.covers, json.dumps(r.codes), r.replaces, r.value,
                  r.starts.isoformat() if r.starts else None, r.ends.isoformat() if r.ends else None, r.state, r.mail,
                  r.mail_id, r.quote, r.later, r.note, json.dumps([f.model_dump() for f in r.flags]), int(r.verified))
                 for r in book.rules],
            )

    def fail(self, rulebook_id: int, error: str, at: datetime) -> None:
        with self.db.tx() as c:
            c.execute("UPDATE rulebooks SET status = 'failed', error = ?, finished_at = ? WHERE id = ?",
                      (error[:500], stamp(at), rulebook_id))

    def current(self) -> StoredRulebook | None:
        """The rulebook in use: the newest one that was built whole."""
        return self._one("SELECT * FROM rulebooks WHERE status = 'ready' ORDER BY id DESC LIMIT 1", ())

    def newest(self) -> StoredRulebook | None:
        return self._one("SELECT * FROM rulebooks ORDER BY id DESC LIMIT 1", ())

    def get(self, rulebook_id: int) -> StoredRulebook | None:
        return self._one("SELECT * FROM rulebooks WHERE id = ?", (rulebook_id,))

    def _one(self, sql: str, args: tuple[object, ...]) -> StoredRulebook | None:
        with self.db.read() as c:
            row = c.execute(sql, args).fetchone()
            rules = c.execute("SELECT * FROM rules WHERE rulebook_id = ? ORDER BY rowid", (row["id"],)).fetchall() if row else []
        return _book(row, rules) if row else None


def _book(row: sqlite3.Row, rules: list[sqlite3.Row]) -> StoredRulebook:
    usage = loads(row["usage"])
    return StoredRulebook(
        id=row["id"], status=row["status"], method=row["method"], mails=row["mails"], mails_through=row["mails_through"],
        summary=row["summary"], error=row["error"], usage=Usage.model_validate(usage) if usage else None,
        started_at=row["started_at"], finished_at=row["finished_at"],
        rules=[Rule.model_validate({**{k: v for k, v in dict(r).items() if k not in ("rulebook_id", "verified")},
                                    "codes": json.loads(r["codes"]), "flags": json.loads(r["flags"])})
               for r in rules],
    )
