"""Running for real: the demo's first start and its static export, the built frontend, and the background worker."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import yaml
from appkit import PASTED, TABLES, FakeClassifier, FakeClient, answer, eml, export_problems
from fastapi.testclient import TestClient

from qperator.app.main import build_services, create_app
from qperator.app.replay import import_replays
from qperator.app.services.export import export_static
from qperator.app.services.seed import DEMO_MAILS, demo_mails
from qperator.app.shared.config import ROOT, Config
from qperator.types import Profile


def test_a_demo_start_copies_the_desk_and_queues_its_mails_once(tmp_path: Path, fake: FakeClient):
    root = tmp_path / "repo"
    config = Config(data=tmp_path / "data", root=root, demo=True, replays=tmp_path / "none")
    shutil.copytree(ROOT / "profiles", root / "profiles")
    shutil.copytree(TABLES, config.demo_folder / "tables")
    demo = root / "data" / "demo" / "mails"
    demo.mkdir(parents=True)
    (demo / "a.eml").write_bytes(eml())
    (demo / "b.eml").write_bytes(eml(subject="Order BF-9001", message_id="<bf-9001@boltfoods.example>"))

    first = build_services(config, fake, FakeClassifier())
    assert sorted(p.name for p in config.tables.iterdir()) == sorted(p.name for p in TABLES.iterdir())
    assert first.queue.search(status="received", q=None, limit=10, offset=0).total == 2
    assert first.worker.drain() == 4
    again = build_services(config, fake, FakeClassifier())
    assert again.queue.search(status=None, q=None, limit=10, offset=0).total == 2


def test_the_demo_desk_is_desk_v2_unless_the_environment_names_another(tmp_path: Path, monkeypatch):
    assert Config.from_env(tmp_path).demo_folder == ROOT / "data" / "desk-v2"
    monkeypatch.setenv("QPERATOR_DEMO_DESK", "desk-v1")
    assert Config.from_env(tmp_path).demo_folder == ROOT / "data" / "desk-v1"


def test_with_no_chosen_mails_the_demo_queues_the_desks_first_dev_mails(tmp_path: Path):
    config = Config(data=tmp_path / "data", root=tmp_path / "repo")
    dev = config.demo_folder / "mails" / "dev"
    dev.mkdir(parents=True)
    for n in range(1, 15):
        (dev / f"dev-{n:03}.eml").write_bytes(b"")
    assert [p.name for p in demo_mails(config)] == [f"dev-{n:03}.eml" for n in range(1, DEMO_MAILS + 1)]


def test_the_static_demo_of_desk_v2_reads_from_recordings_with_no_key(tmp_path: Path, profile: Profile):
    root = tmp_path / "repo"
    config = Config(data=tmp_path / "data", root=root, demo=True, replays=tmp_path / "replays")
    shutil.copytree(ROOT / "profiles", root / "profiles")
    shutil.copytree(ROOT / "data" / config.demo_desk / "tables", config.demo_folder / "tables")
    dev, run = config.demo_folder / "mails" / "dev", tmp_path / "runs" / "v2-full-dev"
    dev.mkdir(parents=True)
    run.mkdir(parents=True)
    for name in ("dev-001", "dev-002"):
        shutil.copyfile(ROOT / "data" / config.demo_desk / "mails" / "dev" / f"{name}.eml", dev / f"{name}.eml")
        record = {"mail_id": name, "reading": {"raw": json.dumps(answer(profile)), "error": None}}
        (run / f"{name}.json").write_text(json.dumps(record), encoding="utf-8")
    assert import_replays(run, dev, config.replays).written == 2

    out = tmp_path / "demo"
    index = export_static(build_services(config), out, process=True)

    def page(api_path: str) -> str:
        return (out / index[api_path]).read_text(encoding="utf-8")

    assert json.loads(page("/api/health"))["llm"] == "replay"
    orders = json.loads(page("/api/orders"))["items"]
    assert [o["status"] for o in orders] == ["review", "review"]
    for o in orders:
        detail = json.loads(page(f"/api/orders/{o['id']}"))
        values = {f["key"]: f["value"] for f in detail["fields"]}
        assert detail["usage"]["replayed"] is True and values["customer_code"] == "ACME01"
    assert yaml.safe_load(page("/api/profile.yaml"))["name"] == profile.name
    assert export_problems(out) == []


def test_the_built_frontend_is_served_with_its_client_routes(data_dir: Path, tmp_path: Path, monkeypatch):
    web = tmp_path / "dist"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<!doctype html><title>Qperator</title>", encoding="utf-8")
    (web / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    monkeypatch.setenv("QPERATOR_WEB", str(web))
    with TestClient(create_app(data_dir, client=FakeClient(), start_threads=False)) as api:
        assert "Qperator" in api.get("/").text
        assert "Qperator" in api.get("/orders/3").text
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
    from qperator.engine.rulebook import SYSTEM as NOTICES  # the desk's first notices may build beside it
    assert len([c for c in fake.calls if c.messages[0]["content"] != NOTICES]) == 2  # keyed_rules: two calls
