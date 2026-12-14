"""The usage ledger: one row per model call, failures and replays included."""

from __future__ import annotations

from typing import Protocol

from sub_qperator.app.models import Purpose, RunRecord
from sub_qperator.app.repositories.db import Database, stamp

_COLUMNS = tuple(RunRecord.model_fields)


class RunRepo(Protocol):
    def add(self, run: RunRecord) -> None: ...
    def latest(self, mail_id: str, purpose: Purpose = "read") -> RunRecord | None: ...
    def all(self) -> list[RunRecord]: ...


class SqliteRuns:
    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, run: RunRecord) -> None:
        values = {**run.model_dump(), "started_at": stamp(run.started_at)}
        with self.db.tx() as c:
            c.execute(
                f"INSERT INTO runs ({', '.join(_COLUMNS)}) VALUES ({', '.join('?' for _ in _COLUMNS)})",
                tuple(values[k] for k in _COLUMNS),
            )

    def latest(self, mail_id: str, purpose: Purpose = "read") -> RunRecord | None:
        """The newest call for any order of the mail: one reading serves all of them."""
        with self.db.read() as c:
            row = c.execute(
                "SELECT r.* FROM runs AS r JOIN orders AS o ON o.id = r.order_id WHERE o.mail_id = ? AND r.purpose = ? "
                "ORDER BY r.id DESC LIMIT 1",
                (mail_id, purpose),
            ).fetchone()
        return RunRecord.model_validate(dict(row)) if row else None

    def all(self) -> list[RunRecord]:
        with self.db.read() as c:
            return [RunRecord.model_validate(dict(r)) for r in c.execute("SELECT * FROM runs ORDER BY id")]
