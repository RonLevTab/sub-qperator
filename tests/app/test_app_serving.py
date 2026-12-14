"""Running for real: the demo's first start and its static export, the built frontend, and the background worker."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import yaml
from appkit import PASTED, TABLES, FakeClassifier, FakeClient, answer, eml, export_problems
from fastapi.testclient import TestClient

from sub_qperator.app.main import build_services, create_app
from sub_qperator.app.replay import import_replays
from sub_qperator.app.services.export import export_static
from sub_qperator.app.services.seed import DEMO_MAILS, demo_mails, demo_notices
from sub_qperator.app.shared.config import ROOT, Config
from sub_qperator.types import Profile, Rule, Rulebook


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


def test_the_demo_desk_is_desk_v2r_unless_the_environment_names_another(tmp_path: Path, monkeypatch):
    assert Config.from_env(tmp_path).demo_folder == ROOT / "data" / "desk-v2r"
    monkeypatch.setenv("SUB_QPERATOR_DEMO_DESK", "desk-v1")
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
    write_notices(root)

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
    notices = json.loads(page("/api/notices"))["current"]
    assert notices["method"] == "chunked" and [r["id"] for r in notices["rules"]] == ["N1", "N2"]
    assert export_problems(out) == []


def test_the_built_frontend_is_served_with_its_client_routes(data_dir: Path, tmp_path: Path, monkeypatch):
    web = tmp_path / "dist"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<!doctype html><title>SUB-Qperator</title>", encoding="utf-8")
    (web / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    monkeypatch.setenv("SUB_QPERATOR_WEB", str(web))
    with TestClient(create_app(data_dir, client=FakeClient(), start_threads=False)) as api:
        assert "SUB-Qperator" in api.get("/").text
        assert "SUB-Qperator" in api.get("/orders/3").text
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
    from sub_qperator.engine.rulebook import SYSTEM as NOTICES  # the desk's first notices may build beside it
    assert len([c for c in fake.calls if c.messages[0]["content"] != NOTICES]) == 2  # keyed_rules: two calls


# --- the demo's recorded notices ------------------------------------------------------------------


def notice(rule_id: str) -> Rule:
    return Rule(id=rule_id, field="equipment_type", covers="sites", codes=["S001"], value="13.6 MEGA",
                mail="[r00649] 2026-09-05T09:16 | From: Site <a@genk.example> | Subject: Mega only",
                quote="mega trailers only")


def write_notices(root: Path) -> None:
    path = root / "data" / "demo" / "notices.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    book = Rulebook(rules=[notice("N1"), notice("N2")], summary="Two notices.", method="chunked", mails=80)
    path.write_text(book.model_dump_json(), encoding="utf-8")


def demo_config(tmp_path: Path) -> Config:
    root = tmp_path / "repo"
    shutil.copytree(ROOT / "profiles", root / "profiles")
    (root / "data" / "demo" / "mails").mkdir(parents=True)  # no demo mails to queue
    return Config(data=tmp_path / "data", root=root, demo=True, replays=tmp_path / "none")


def test_a_demo_start_imports_the_recorded_notices_as_the_build_in_use(tmp_path: Path, fake: FakeClient, monkeypatch):
    config = demo_config(tmp_path)
    write_notices(config.root)
    monkeypatch.setattr(Config, "from_env", lambda *_: config)
    with TestClient(create_app(config.data, client=fake, start_threads=False, classifier=FakeClassifier())) as api:
        current = api.get("/api/notices").json()["current"]
    assert current["status"] == "ready" and current["method"] == "chunked" and len(current["rules"]) == 2


def test_a_restart_over_the_same_data_imports_the_notices_once(tmp_path: Path, fake: FakeClient):
    config = demo_config(tmp_path)
    write_notices(config.root)
    first = build_services(config, fake, FakeClassifier())
    book = first.rules.rules.current()
    again = build_services(config, fake, FakeClassifier())
    assert again.rules.rules.newest().id == book.id
    assert demo_notices(config, again.rules.rules) is False


def test_with_no_recorded_notices_the_demo_has_no_build(tmp_path: Path, fake: FakeClient):
    config = demo_config(tmp_path)
    services = build_services(config, fake, FakeClassifier())
    assert services.rules.rules.newest() is None
    assert demo_notices(config, services.rules.rules) is False


def test_the_repos_recorded_notices_read_as_a_rulebook():
    book = Rulebook.model_validate_json((ROOT / "data" / "demo" / "notices.json").read_text(encoding="utf-8"))
    assert book.rules and all(r.mail.startswith(f"[{r.mail_id}] ") for r in book.rules)
