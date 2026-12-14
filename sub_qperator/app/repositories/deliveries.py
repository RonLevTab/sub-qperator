"""Deliveries: every hand-over of an approved order's files, and every reply, with its outcome."""

from __future__ import annotations

import json
from typing import Protocol

from sub_qperator.app.models import DeliveryRecord
from sub_qperator.app.repositories.db import Database, stamp


class DeliveryRepo(Protocol):
    def add(self, record: DeliveryRecord) -> None: ...
    def for_order(self, order_id: int) -> list[DeliveryRecord]: ...


class SqliteDeliveries:
    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, record: DeliveryRecord) -> None:
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO deliveries (order_id, connector, ok, detail, paths, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (record.order_id, record.connector, record.ok, record.detail, json.dumps(record.paths),
                 stamp(record.created_at)),
            )

    def for_order(self, order_id: int) -> list[DeliveryRecord]:
        with self.db.read() as c:
            rows = c.execute("SELECT * FROM deliveries WHERE order_id = ? ORDER BY id", (order_id,)).fetchall()
        return [DeliveryRecord.model_validate({**dict(r), "paths": json.loads(r["paths"])}) for r in rows]
