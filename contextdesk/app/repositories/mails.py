"""Mails: one row per message, holding the ``Mail`` it was parsed into."""

from __future__ import annotations

import sqlite3
from typing import Protocol

from contextdesk.app.models import StoredMail
from contextdesk.app.repositories.db import Database, stamp
from contextdesk.types import Mail


class MailRepo(Protocol):
    def add(self, mail: StoredMail) -> bool: ...
    def get(self, mail_id: str) -> StoredMail | None: ...
    def find(self, sha256: str, message_id: str | None) -> StoredMail | None: ...
    def newest(self) -> StoredMail | None: ...


class SqliteMails:
    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, mail: StoredMail) -> bool:
        """False when the same bytes are already stored."""
        m = mail.mail
        with self.db.tx() as c:
            cursor = c.execute(
                "INSERT OR IGNORE INTO mails (id, connector, ref, message_id, sender, subject, received_at, sha256, "
                "raw_path, mail_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (mail.id, mail.connector, mail.ref, m.message_id, m.sender, m.subject, stamp(m.received_at),
                 mail.sha256, mail.raw_path, m.model_dump_json(), stamp(mail.created_at)),
            )
            return cursor.rowcount == 1

    def get(self, mail_id: str) -> StoredMail | None:
        with self.db.read() as c:
            row = c.execute("SELECT * FROM mails WHERE id = ?", (mail_id,)).fetchone()
        return _stored(row) if row else None

    def find(self, sha256: str, message_id: str | None) -> StoredMail | None:
        with self.db.read() as c:
            row = c.execute(
                "SELECT * FROM mails WHERE sha256 = ? OR (? IS NOT NULL AND message_id = ?) ORDER BY created_at LIMIT 1",
                (sha256, message_id, message_id),
            ).fetchone()
        return _stored(row) if row else None

    def newest(self) -> StoredMail | None:
        with self.db.read() as c:
            row = c.execute("SELECT * FROM mails ORDER BY received_at DESC, created_at DESC LIMIT 1").fetchone()
        return _stored(row) if row else None


def _stored(row: sqlite3.Row) -> StoredMail:
    return StoredMail(
        id=row["id"],
        connector=row["connector"],
        ref=row["ref"],
        sha256=row["sha256"],
        raw_path=row["raw_path"],
        mail=Mail.model_validate_json(row["mail_json"]),
        created_at=row["created_at"],
    )
