"""Running for real: the demo's first start, the built frontend, and the background worker."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

from appkit import PASTED, TABLES, FakeClassifier, FakeClient, eml
from fastapi.testclient import TestClient

from contextdesk.app.main import build_services, create_app
from contextdesk.app.shared.config import ROOT, Config


def test_a_demo_start_copies_the_desk_and_queues_its_mails_once(tmp_path: Path, fake: FakeClient):
    root = tmp_path / "repo"
    shutil.copytree(ROOT / "profiles", root / "profiles")
    shutil.copytree(TABLES, root / "data" / "desk-v1" / "tables")
    demo = root / "data" / "demo" / "mails"
    demo.mkdir(parents=True)
    (demo / "a.eml").write_bytes(eml())
    (demo / "b.eml").write_bytes(eml(subject="Order BF-9001", message_id="<bf-9001@boltfoods.example>"))
    config = Config(data=tmp_path / "data", root=root, demo=True, replays=tmp_path / "none")

    first = build_services(config, fake, FakeClassifier())
    assert sorted(p.name for p in config.tables.iterdir()) == sorted(p.name for p in TABLES.iterdir())
    assert first.queue.search(status="received", q=None, limit=10, offset=0).total == 2
    assert first.worker.drain() == 4
    again = build_services(config, fake, FakeClassifier())
    assert again.queue.search(status=None, q=None, limit=10, offset=0).total == 2


def test_the_built_frontend_is_served_with_its_client_routes(data_dir: Path, tmp_path: Path, monkeypatch):
    web = tmp_path / "dist"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<!doctype html><title>ContextDesk</title>", encoding="utf-8")
    (web / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    monkeypatch.setenv("CONTEXTDESK_WEB", str(web))
    with TestClient(create_app(data_dir, client=FakeClient(), start_threads=False)) as api:
        assert "ContextDesk" in api.get("/").text
        assert "ContextDesk" in api.get("/orders/3").text
        assert api.get("/assets/app.js").text == "console.log(1)"
        missing = api.get("/api/nothing")
        assert missing.status_code == 404 and missing.json()["message"] == "No API route /api/nothing."
        assert api.get("/api/health").json()["ok"] is True


def test_the_background_worker_reads_a_pasted_mail(data_dir: Path, fake: FakeClient, classifier: FakeClassifier):
    with TestClient(create_app(data_dir, client=fake, classifier=classifier)) as api:
        order_id = api.post("/api/mails", json={"text": PASTED}).json()["order_id"]
        deadline = time.monotonic() + 10
        while api.get(f"/api/orders/{order_id}").json()["status"] != "review" and time.monotonic() < deadline:
            time.sleep(0.05)
        assert api.get(f"/api/orders/{order_id}").json()["status"] == "review"
    assert len(fake.calls) == 1
