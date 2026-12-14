"""Recorded readings: a benchmark run's answers, imported and replayed with no API key."""

from __future__ import annotations

import json
from pathlib import Path

from appkit import USAGE, bench_run, eml
from fastapi.testclient import TestClient

from sub_qperator.app.main import create_app
from sub_qperator.app.replay import ReplayClassifier, ReplayClient, ReplayRecord, import_replays, key_of
from sub_qperator.engine.prompt import mail_block
from sub_qperator.engine.triage import Triage, state_of
from sub_qperator.mail import parse_mime
from sub_qperator.types import Profile


def test_import_writes_one_record_per_answered_mail(tmp_path: Path, profile: Profile):
    run, mails = bench_run(tmp_path, profile)
    report = import_replays(run, mails, tmp_path / "replays")
    assert (report.written, report.missing, report.skipped) == (1, 1, 0)
    mail, _ = parse_mime((mails / "dev-001.eml").read_bytes())
    record = json.loads((tmp_path / "replays" / f"{key_of(mail.text())}.json").read_text(encoding="utf-8"))
    assert (record["mail_id"], record["run_id"], record["latency_ms"]) == ("dev-001", run.name, 41_000)


def test_an_older_run_is_imported_in_the_list_schema(tmp_path: Path, profile: Profile):
    run, mails = bench_run(tmp_path, profile, old=True)
    assert import_replays(run, mails, tmp_path / "replays").written == 1
    record = json.loads(next((tmp_path / "replays").glob("*.json")).read_text(encoding="utf-8"))
    content = json.loads(record["content"])
    assert content["summary"] and content["orders"][0]["label"] == content["summary"]
    assert content["orders"][0]["customer_code"]["value"] == "ACME01"


def test_the_replay_client_returns_the_recorded_answer(tmp_path: Path, profile: Profile):
    run, mails = bench_run(tmp_path, profile)
    import_replays(run, mails, tmp_path / "replays")
    client = ReplayClient(tmp_path / "replays")
    mail, _ = parse_mime((mails / "dev-001.eml").read_bytes())
    for block in (mail_block(mail), mail_block(mail, note="Check the weight.", previous=[{"x": 1}])):
        raw = client.complete([{"role": "user", "content": block}], response_format=None, effort="low",
                              max_tokens=100, cache_key=None)
        assert json.loads(raw.content or "")["orders"][0]["customer_code"]["value"] == "ACME01"
        assert raw.extra["replayed"] and raw.usage["prompt_tokens"] == USAGE["prompt_tokens"]
    missing = client.complete([{"role": "user", "content": "## The mail\n<<<MAIL\nother\nMAIL>>>"}],
                              response_format=None, effort="low", max_tokens=100, cache_key=None)
    assert missing.error and missing.content is None


def test_the_replay_client_names_the_model_of_its_first_recording(tmp_path: Path, profile: Profile):
    assert ReplayClient(tmp_path / "missing").model == "replay"
    (tmp_path / "empty").mkdir()
    assert ReplayClient(tmp_path / "empty").model == "replay"
    folder = tmp_path / "replays"
    (folder / "triage").mkdir(parents=True)
    (folder / "triage" / "0.json").write_text("not a reading", encoding="utf-8")
    for name, model in (("b", "subq-later"), ("a", "subq-first")):
        record = ReplayRecord(key=name, mail_id=name, run_id="r", content="{}", usage={}, model=model)
        (folder / f"{name}.json").write_text(record.model_dump_json(), encoding="utf-8")
    assert ReplayClient(folder).model == "subq-first"


def test_with_no_key_the_app_reads_from_the_recordings(tmp_path: Path, profile: Profile, data_dir: Path,
                                                        monkeypatch):
    run, mails = bench_run(tmp_path, profile)
    import_replays(run, mails, tmp_path / "replays")
    monkeypatch.setenv("SUB_QPERATOR_REPLAYS", str(tmp_path / "replays"))
    app = create_app(data_dir, start_threads=False)
    with TestClient(app) as api:
        assert api.get("/api/health").json()["llm"] == "replay"
        order_id = api.post("/api/mails", files={"file": ("dev-001.eml", (mails / "dev-001.eml").read_bytes())}).json()["order_id"]
        app.state.services.worker.drain()
        detail = api.get(f"/api/orders/{order_id}").json()
        assert detail["status"] == "review" and detail["usage"]["replayed"] is True
        assert api.get("/api/settings").json()["method"] == "keyed_rules"
        # the first reading and the order's, both answered from the one recording of the mail
        assert api.get("/api/usage").json()["replayed_calls"] == 2
        runs = [r for r in app.state.services.reader.runs.all() if r.order_id == order_id]
        assert len(runs) == 2 and all(r.replayed and r.ok for r in runs)
        assert api.get("/api/health").json()["budget"]["spent"] == 0


def test_a_recorded_triage_is_replayed_and_an_unrecorded_mail_is_read(tmp_path: Path):
    mail, _ = parse_mime(eml(subject="Our newsletter"))
    folder = tmp_path / "triage"
    folder.mkdir()
    recorded = Triage(decision="not_order", category="newsletter_or_marketing", confidence=0.9,
                      order_probability=0.02, reason="A newsletter.", model="subq-snap-1.3")
    (folder / f"{key_of(state_of(mail))}.json").write_text(recorded.model_dump_json(), encoding="utf-8")
    classifier = ReplayClassifier(folder)
    assert classifier.classify(mail) == recorded
    other, _ = parse_mime(eml(subject="An order"))
    assert classifier.classify(other).decision == "order"
