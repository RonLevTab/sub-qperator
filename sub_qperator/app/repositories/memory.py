"""The desk's memory: approved orders as history rows, and the operators' corrections."""

from __future__ import annotations

import json
from typing import Protocol

from sub_qperator.app.models import DeskRow
from sub_qperator.app.repositories.db import Database, stamp
from sub_qperator.types import Correction


class MemoryRepo(Protocol):
    def add_row(self, row: DeskRow) -> None: ...
    def rows(self) -> list[DeskRow]: ...
    def add_corrections(self, order_id: int, corrections: list[Correction]) -> None: ...
    def corrections(self) -> list[Correction]: ...
    def version(self) -> tuple[int, int]: ...


class SqliteMemory:
    def __init__(self, db: Database) -> None:
        self.db = db

    def add_row(self, row: DeskRow) -> None:
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO desk_rows (order_id, order_no, customer_code, order_date, row_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (row.order_id, row.order_no, row.customer_code, row.order_date.isoformat(), json.dumps(row.values),
                 stamp(row.created_at)),
            )

    def rows(self) -> list[DeskRow]:
        with self.db.read() as c:
            rows = c.execute("SELECT * FROM desk_rows ORDER BY id").fetchall()
        return [DeskRow.model_validate({**dict(r), "values": json.loads(r["row_json"])}) for r in rows]

    def add_corrections(self, order_id: int, corrections: list[Correction]) -> None:
        with self.db.tx() as c:
            c.executemany(
                "INSERT INTO corrections (order_id, order_no, customer_code, field, model_value, human_value, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                [(order_id, k.order_no, k.customer_code, k.field, k.model_value, k.human_value, stamp(k.at))
                 for k in corrections],
            )

    def corrections(self) -> list[Correction]:
        with self.db.read() as c:
            rows = c.execute(
                "SELECT order_no, customer_code, field, model_value, human_value, created_at AS at "
                "FROM corrections ORDER BY id"
            ).fetchall()
        return [Correction.model_validate(dict(r)) for r in rows]

    def version(self) -> tuple[int, int]:
        """The newest row and correction; both tables only grow."""
        with self.db.read() as c:
            row = c.execute("SELECT (SELECT coalesce(max(id), 0) FROM desk_rows), "
                            "(SELECT coalesce(max(id), 0) FROM corrections)").fetchone()
        return int(row[0]), int(row[1])
