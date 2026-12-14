"""What changed in the app: the latest report, a run with a live or a recorded model, the API, the replays, the export."""

from __future__ import annotations

import json
import time
from pathlib import Path

from appkit import USAGE, FakeClient
from fastapi.testclient import TestClient

from sub_qperator.app.container import Services
from sub_qperator.app.main import build_services, create_app
from sub_qperator.app.replay import ReplayClient, import_change_replays
from sub_qperator.app.services.export import export_static
from sub_qperator.app.shared.config import Config
from sub_qperator.engine.changes import question
from sub_qperator.types import Profile

ANSWER = json.dumps({"summary": "Acme moved to Bulk.", "changes": [{
    "customer_code": "ACME01", "scope": "the customer", "old": "ROAD", "new": "BULK", "since": "2026-10-19",
    "last_old_order": "ON-1007", "first_new_order": "ON-1010", "note": ""}]})


def test_with_no_report_the_page_reads_the_watched_fields(api: TestClient, profile: Profile):
    body = api.get("/api/changes").json()
    assert body["reports"] == [] and body["at"] is None and body["running"] is False
    assert body["fields"] == profile.watch


def test_a_live_run_writes_the_report_and_records_its_cost(api: TestClient, services: Services, fake: FakeClient,
                                                           profile: Profile):
    fake.content = ANSWER
    out = services.changes.run()
    assert len(fake.calls) == len(profile.watch)
    assert [r.field for r in out.reports] == profile.watch and out.orders == 30 and out.at is not None
    body = api.get("/api/changes").json()
    first = body["reports"][0]["changes"][0]
    assert first["customer_name"] == "Acme Steel NV" and first["since"] == "2026-10-19"
    assert body["orders"] == 30
    assert api.get("/api/health").json()["budget"]["spent"] > 0


def test_asking_with_no_model_is_held(data_dir: Path):
    with TestClient(create_app(data_dir, start_threads=False)) as api:
        answer = api.post("/api/changes")
        assert answer.status_code == 423
        assert api.get("/api/changes").json()["reports"] == []


def test_asking_answers_at_once_and_the_report_follows(api: TestClient, fake: FakeClient):
    fake.content = ANSWER
    assert api.post("/api/changes").status_code == 202
    for _ in range(200):
        body = api.get("/api/changes").json()
        if body["reports"] and not body["running"]:
            break
        time.sleep(0.01)
    assert body["reports"] and not body["running"]


def bench_run(folder: Path, profile: Profile) -> Path:
    """A whole-desk run: one answered field, one that failed."""
    run = folder / "changes-whole-v1"
    run.mkdir(parents=True)
    usage = {**USAGE, "latency_ms": 90_000, "attempts": 1, "finish_reason": "stop", "cost_usd": 0.2}
    good = {"field": "department_code", "report": {"field": "department_code", "raw": ANSWER, "usage": usage,
                                                     "request": {"model": "subq-savant-1.4"}, "error": None}}
    bad = {"field": "goods_description", "report": {"field": "goods_description", "raw": None, "error": "HTTP 500"}}
    (run / "department_code.json").write_text(json.dumps(good), encoding="utf-8")
    (run / "goods_description.json").write_text(json.dumps(bad), encoding="utf-8")
    return run


def test_imported_answers_are_replayed_by_their_question(tmp_path: Path, profile: Profile):
    assert import_change_replays(bench_run(tmp_path, profile), profile, tmp_path / "replays") == 1
    client = ReplayClient(tmp_path / "replays")
    raw = client.complete([{"role": "system", "content": "x"}, {"role": "user", "content": "history"},
                           {"role": "user", "content": question(profile, "department_code")}],
                          response_format=None, effort="low", max_tokens=100, cache_key=None)
    assert raw.content == ANSWER and raw.extra["replayed"] and raw.model == "subq-savant-1.4"
    assert raw.usage["prompt_tokens"] == USAGE["prompt_tokens"] and raw.latency_ms == 90_000
    other = client.complete([{"role": "user", "content": question(profile, "goods_description")}],
                            response_format=None, effort="low", max_tokens=100, cache_key=None)
    assert other.error and other.content is None


def test_a_replayed_run_records_no_cost(tmp_path: Path, profile: Profile, data_dir: Path, monkeypatch):
    import_change_replays(bench_run(tmp_path, profile), profile, tmp_path / "replays")
    monkeypatch.setenv("SUB_QPERATOR_REPLAYS", str(tmp_path / "replays"))
    app = create_app(data_dir, start_threads=False)
    with TestClient(app) as api:
        out = app.state.services.changes.run()
        by_field = {r.field: r for r in out.reports}
        assert by_field["department_code"].changes[0].new == "BULK"
        assert by_field["goods_description"].error
        assert api.get("/api/health").json()["budget"]["spent"] == 0


def test_the_static_export_writes_the_latest_report_and_asks_nothing(data_dir: Path, tmp_path: Path, profile: Profile):
    fake = FakeClient(content=ANSWER)
    services = build_services(Config.from_env(data_dir), fake)
    index = export_static(services, tmp_path / "demo")
    page = json.loads((tmp_path / "demo" / index["/api/changes"]).read_text(encoding="utf-8"))
    assert index["/api/changes"] == "api/changes.json"
    assert page["reports"] == [] and page["at"] is None and fake.calls == []
    services.changes.run()  # a report asked for on its own is what the next export writes
    asked = len(fake.calls)
    index = export_static(services, tmp_path / "again")
    page = json.loads((tmp_path / "again" / index["/api/changes"]).read_text(encoding="utf-8"))
    assert [r["field"] for r in page["reports"]] == profile.watch and page["at"] is not None
    assert len(fake.calls) == asked


def test_a_fresh_demo_folder_with_no_key_exports_no_changes_and_asks_nothing(data_dir: Path, tmp_path: Path,
                                                                            monkeypatch):
    # No key, but recorded mail readings: the replay client is there, and it holds no answer to a changes question.
    monkeypatch.setenv("SUBQ_API_KEY", "")
    replays = tmp_path / "replays"
    replays.mkdir()
    record = {"key": "k", "mail_id": "dev-001", "run_id": "r", "content": "{}", "usage": {}, "model": "subq-savant-1.4"}
    (replays / "k.json").write_text(json.dumps(record), encoding="utf-8")
    monkeypatch.setenv("SUB_QPERATOR_REPLAYS", str(replays))
    services = build_services(Config.from_env(data_dir))
    assert isinstance(services.changes.client, ReplayClient)

    def no_run():
        raise AssertionError("the export asked the desk what changed")

    monkeypatch.setattr(services.changes, "run", no_run)
    asked = []
    monkeypatch.setattr(ReplayClient, "complete", lambda self, *a, **k: asked.append(a) or None)
    out = tmp_path / "demo"
    index = export_static(services, out)
    page = json.loads((out / index["/api/changes"]).read_text(encoding="utf-8"))
    assert page["reports"] == [] and page["at"] is None and page["running"] is False
    assert asked == []
    assert "No recorded reading" not in (out / index["/api/changes"]).read_text(encoding="utf-8")


def test_the_committed_static_demo_carries_no_failed_reading():
    demo = Path(__file__).resolve().parents[2] / "web" / "public" / "demo"
    pages = list(demo.rglob("*.json"))
    assert pages, f"no static demo under {demo}"
    bad = [str(p.relative_to(demo)) for p in pages if "No recorded reading" in p.read_text(encoding="utf-8")]
    assert bad == []
