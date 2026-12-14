"""One mail, several orders: a row per order, siblings to move between, a run again that maps by index."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from appkit import PASTED, PLAN, FakeClient, loads, text_of, use
from fastapi.testclient import TestClient

from sub_qperator.app.container import Services
from sub_qperator.app.repositories.db import SCHEMA, SCHEMA_VERSION, Database
from sub_qperator.types import Profile


def read_plan(api: TestClient, services: Services, fake: FakeClient, profile: Profile, n: int) -> list[dict]:
    """Paste the plan, let Savant answer ``n`` loads, and return the mail's orders by index."""
    fake.content = loads(profile, n)
    first = api.post("/api/mails", json={"text": PLAN}).json()["order_id"]
    services.worker.drain()
    return api.get(f"/api/orders/{first}").json()["siblings"]


def test_two_loads_become_two_orders_from_one_call(api: TestClient, services: Services, fake: FakeClient,
                                                   profile: Profile):
    use(api, "pointer")  # one request for the whole mail
    first, second = read_plan(api, services, fake, profile, 2)
    assert [(s["order_index"], s["status"]) for s in (first, second)] == [(0, "review"), (1, "review")]
    assert second["label"] == "Load 2: Genk to Milan, 09 Dec"

    detail = api.get(f"/api/orders/{second['id']}").json()
    assert (detail["order_index"], detail["order_count"], detail["label"]) == (1, 2, second["label"])
    assert detail["mail_summary"] == "Steel coils from Acme's Genk plant to the Milan hub."
    assert next(f for f in detail["fields"] if f["key"] == "load_date")["value"] == "2026-12-09"
    assert [s["id"] for s in detail["siblings"]] == [first["id"], second["id"]]

    items = api.get("/api/orders").json()["items"]
    assert [(i["order_index"], i["order_count"], i["label"]) for i in items] == [
        (0, 2, first["label"]), (1, 2, second["label"])]
    assert len(fake.calls) == 1 and api.get("/api/usage").json()["calls"] == 1

    call = detail["usage"]
    assert call["shared_by"] == 2 and call["prompt_tokens"] == 61_000
    assert all(i["cost_usd"] == round(call["cost_usd"] / 2, 6) and i["prompt_tokens"] == 61_000 for i in items)
    assert api.get("/api/usage").json()["spent_list_price"] == round(call["cost_usd"], 6)

    approved = api.post(f"/api/orders/{second['id']}/approve", json={"values": {}})
    assert approved.json()["order_no"] == "CD-1001"
    assert api.get(f"/api/orders/{first['id']}").json()["status"] == "review"


def test_a_run_again_maps_the_orders_by_index_and_never_touches_an_approved_one(
        api: TestClient, services: Services, fake: FakeClient, profile: Profile):
    first, second = read_plan(api, services, fake, profile, 2)
    api.post(f"/api/orders/{second['id']}/approve", json={"values": {"unload_reference": "MIL-2"}})

    fake.content = loads(profile, 3)
    api.post(f"/api/orders/{first['id']}/rerun", json={"note": "There is a third truck."})
    services.worker.drain()
    rows = api.get(f"/api/orders/{first['id']}").json()["siblings"]
    assert [(s["order_index"], s["status"]) for s in rows] == [(0, "review"), (1, "approved"), (2, "review")]
    asked = text_of(fake.calls[-1].messages[-1])
    previous = asked.split("## Your previous reading of this mail\n", 1)[1].split("\n", 1)[0]
    assert len(json.loads(previous)) == 2 and "There is a third truck." in asked

    fake.content = loads(profile, 1)
    api.post(f"/api/orders/{first['id']}/rerun", json={"note": "Only one truck after all."})
    services.worker.drain()
    rows = api.get(f"/api/orders/{first['id']}").json()["siblings"]
    assert [(s["order_index"], s["status"]) for s in rows] == [(0, "review"), (1, "approved")]
    kept = api.get(f"/api/orders/{second['id']}").json()
    assert kept["order_no"] == "CD-1001" and kept["label"] == second["label"]
    assert next(f for f in kept["fields"] if f["key"] == "unload_reference")["value"] == "MIL-2"
    assert api.get("/api/usage").json()["calls"] == 6  # three readings, two calls each under keyed_rules


def test_one_run_again_at_a_time_and_a_failed_one_keeps_every_order(
        api: TestClient, services: Services, fake: FakeClient, profile: Profile):
    first, second = read_plan(api, services, fake, profile, 2)
    assert api.post(f"/api/orders/{first['id']}/rerun", json={"note": "check"}).status_code == 200
    assert api.post(f"/api/orders/{second['id']}/rerun", json={"note": "again"}).status_code == 409

    fake.error = "HTTP 500: overloaded"
    services.worker.drain()
    rows = api.get(f"/api/orders/{first['id']}").json()["siblings"]
    assert [s["status"] for s in rows] == ["review", "review"]
    assert "the previous reading stays" in api.get(f"/api/orders/{first['id']}").json()["status_reason"]


def test_the_past_orders_most_like_the_mail_follow_the_cached_prefix(api: TestClient, services: Services,
                                                                     fake: FakeClient):
    use(api, "pointer")  # the past orders like the mail are pointer's block
    api.post("/api/mails", json={"text": PASTED})
    services.worker.drain()
    settings = api.get("/api/settings").json()
    assert settings["focus_rows"] == 250
    api.put("/api/settings", json={**settings, "focus_rows": 0})
    api.post("/api/mails", json={"text": PLAN})
    services.worker.drain()

    pointed, plain = fake.calls
    assert pointed.cache_key == plain.cache_key
    assert "past orders like this mail" not in text_of(pointed.messages[1])
    moving = text_of(pointed.messages[2])
    assert moving.startswith("## The sender\n") and "## The sender's newest orders (" in moving
    assert len(plain.messages) == 3  # no memory and no pointer: system, desk, mail
    assert api.get("/api/health").json()["desk"]["blocks"]["focus"] == 0


def test_a_version_1_database_is_migrated_in_place(tmp_path: Path):
    path = tmp_path / "app.db"
    v1 = SCHEMA.replace("    order_index INTEGER NOT NULL DEFAULT 0,\n    order_count INTEGER NOT NULL DEFAULT 1,\n"
                        "    mail_summary TEXT,\n", "")
    v1 = v1.replace("    rulebook_id INTEGER,\n    rule_alert TEXT,\n", "")
    v1 = v1.replace("CREATE UNIQUE INDEX IF NOT EXISTS orders_mail_index ON orders (mail_id, order_index);",
                    "CREATE INDEX IF NOT EXISTS orders_mail ON orders (mail_id);")
    with sqlite3.connect(path) as conn:
        conn.executescript(v1)
        conn.execute("INSERT INTO meta VALUES ('schema_version', '1')")
        conn.execute("INSERT INTO mails VALUES ('m1', 'paste', NULL, NULL, 'a@b.example', 's', "
                     "'2026-12-07T09:00:00+00:00', 'sha', 'mails/m1/raw.txt', '{}', '2026-12-07T09:00:00+00:00')")
        conn.execute("INSERT INTO orders (mail_id, status, created_at, updated_at) VALUES ('m1', 'review', 'x', 'x')")
    db = Database(path)
    assert db.schema_version() == SCHEMA_VERSION
    with db.read() as c:
        row = c.execute("SELECT order_index, order_count, mail_summary FROM orders").fetchone()
        indexes = {r["name"] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert tuple(row) == (0, 1, None)
    assert "orders_mail_index" in indexes and "orders_mail" not in indexes
    assert Database(path).schema_version() == SCHEMA_VERSION
