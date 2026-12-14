"""The layers hold: repositories alone speak SQL, services know no HTTP, the store keeps its rules."""

from __future__ import annotations

import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sub_qperator.app.models import StoredMail
from sub_qperator.app.repositories.db import SCHEMA_VERSION, Database
from sub_qperator.app.repositories.mails import SqliteMails
from sub_qperator.app.repositories.orders import SqliteOrders
from sub_qperator.types import Mail

APP = Path(__file__).resolve().parents[2] / "sub_qperator" / "app"


def sources(folder: str) -> dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8") for p in (APP / folder).glob("*.py")}


def test_services_import_neither_fastapi_nor_sqlite():
    for name, text in sources("services").items():
        assert not re.search(r"^\s*(from|import) (fastapi|starlette|sqlite3)\b", text, re.MULTILINE), name


def test_routes_hold_no_sql():
    for name, text in sources("routes").items():
        assert "sqlite3" not in text and not re.search(r"\b(SELECT|INSERT|UPDATE)\b", text), name


def stored(mail_id: str) -> StoredMail:
    mail = Mail(id=mail_id, sender="a@b.example", body="hi", received_at=datetime(2026, 12, 7, 9, tzinfo=UTC))
    return StoredMail(id=mail_id, connector="test", sha256=mail_id * 4, raw_path=f"mails/{mail_id}/raw.eml",
                      mail=mail, created_at=datetime.now(UTC))


def test_the_store_moves_an_order_through_its_states_in_memory():
    db = Database(":memory:")
    assert db.schema_version() == SCHEMA_VERSION
    mails, orders = SqliteMails(db), SqliteOrders(db)
    assert mails.add(stored("m1")) and not mails.add(stored("m1"))
    order_id = orders.add("m1")
    assert orders.next_received() == order_id and orders.next_received([order_id]) is None
    orders.save_triage(order_id, None, "queued")
    claimed = orders.claim()
    assert claimed is not None and (claimed.status, claimed.attempts) == ("running", 1)
    assert orders.claim() is None
    assert orders.requeue_all("running", "restarted") == 1
    assert orders.get(order_id).status == "queued"  # type: ignore[union-attr]
    with pytest.raises(sqlite3.IntegrityError), db.tx() as c:
        c.execute("UPDATE orders SET status = 'lost' WHERE id = ?", (order_id,))


def test_a_transaction_rolls_back_every_write_in_it():
    db = Database(":memory:")
    mails, orders = SqliteMails(db), SqliteOrders(db)
    with pytest.raises(RuntimeError), db.tx():
        mails.add(stored("m2"))
        orders.add("m2")
        raise RuntimeError("stop")
    assert mails.get("m2") is None


def test_the_openapi_is_typed_for_the_frontend(api: TestClient):
    spec = api.get("/openapi.json").json()
    detail = spec["paths"]["/api/orders/{order_id}"]["get"]["responses"]["200"]["content"]["application/json"]
    assert detail["schema"]["$ref"].endswith("/OrderDetail")
    assert spec["components"]["schemas"]["FieldOut"]["properties"]["flags"]["items"]["$ref"].endswith("/Flag")
    errors = spec["paths"]["/api/orders/{order_id}/approve"]["post"]["responses"]["422"]["content"]
    assert errors["application/json"]["schema"]["$ref"].endswith("/ErrorBody")
    assert set(spec["paths"]["/api/mails"]["post"]["requestBody"]["content"]) == {"application/json", "multipart/form-data"}
