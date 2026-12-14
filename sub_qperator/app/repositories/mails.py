"""Mails: one row per message, holding the ``Mail`` it was parsed into."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any, Protocol

from sub_qperator.app.models import StoredMail
from sub_qperator.app.repositories.db import Database, stamp
from sub_qperator.types import Mail


class MailRepo(Protocol):
    def add(self, mail: StoredMail) -> bool: ...
    def get(self, mail_id: str) -> StoredMail | None: ...
    def find(self, sha256: str, message_id: str | None) -> StoredMail | None: ...
    def newest(self) -> StoredMail | None: ...
    def before(self, at: datetime, exclude: str, max_chars: int) -> list[dict[str, Any]]: ...


def as_entry(mail: Mail) -> dict[str, Any]:
    """A stored mail as the mailbox shows it: when, from whom, the subject and its text with the attachments."""
    text = mail.body.strip()
    for a in mail.attachments:
        if a.text:
            text += f"\n\n=== Attachment: {a.filename} ===\n{a.text.strip()}"
    return {"id": mail.id, "date": mail.received_at.isoformat(timespec="minutes"), "from": mail.sender, "subject": mail.subject,
            "text": text}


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

    def before(self, at: datetime, exclude: str, max_chars: int) -> list[dict[str, Any]]:
        """The mails received before ``at``, newest kept within ``max_chars``, oldest first."""
        kept: list[dict[str, Any]] = []
        used = 0
        with self.db.read() as c:
            for row in c.execute("SELECT mail_json FROM mails WHERE received_at < ? AND id != ? "
                                 "ORDER BY received_at DESC", (stamp(at), exclude)):
                entry = as_entry(Mail.model_validate_json(row["mail_json"]))
                used += len(entry["text"]) + len(entry["subject"]) + 80
                if used > max_chars:
                    break
                kept.append(entry)
        return kept[::-1]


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
