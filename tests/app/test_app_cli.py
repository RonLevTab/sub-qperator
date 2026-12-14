"""The command line runs the same services: estimate the desk, extract one mail, export the static demo."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from appkit import PASTED, FakeClient, bench_run, eml
from fastapi.testclient import TestClient

from sub_qperator import cli
from sub_qperator.app.container import Services
from sub_qperator.types import Profile


@pytest.fixture(autouse=True)
def no_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "load_env", lambda path: None)


def test_export_static_writes_every_page_and_the_order_files(api: TestClient, services: Services, data_dir: Path,
                                                             tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    order_id = api.post("/api/mails", json={"text": PASTED}).json()["order_id"]
    services.worker.drain()
    api.post(f"/api/orders/{order_id}/approve", json={"values": {}})
    out = tmp_path / "demo"
    cli.main(["export-static", "--out", str(out), "--data", str(data_dir)])

    index = json.loads((out / "index.json").read_text(encoding="utf-8"))
    for page in ("/api/health", "/api/orders", f"/api/orders/{order_id}", "/api/profile", "/api/profile.yaml",
                 "/api/tables", "/api/tables/orders/rows", "/api/connectors", "/api/outputs", "/api/templates",
                 "/api/templates/tms-order.xml.j2", "/api/settings", "/api/usage", "/api/results"):
        assert (out / index[page]).exists(), page
    assert index["/api/profile.yaml"] == "api/profile.yaml"  # where web/src/api/static.ts looks for it
    assert (out / "api" / "profile.yaml").read_text(encoding="utf-8") == api.get("/api/profile.yaml").text
    detail = json.loads((out / index[f"/api/orders/{order_id}"]).read_text(encoding="utf-8"))
    assert detail["order_no"] == "CD-1001" and detail["siblings"][0]["id"] == order_id
    assert "CD-1001" in (out / index[f"/api/orders/{order_id}/outputs/json"]).read_text(encoding="utf-8")
    assert "Wrote" in capsys.readouterr().out

    pages = "".join(p.read_text(encoding="utf-8") for p in out.rglob("*.json"))
    assert str(data_dir) not in pages and json.dumps(str(data_dir))[1:-1] not in pages
    connectors = json.loads((out / index["/api/connectors"]).read_text(encoding="utf-8"))
    assert {c["name"]: c["settings"]["path"] for c in connectors} == {
        "inbox": str(Path("data") / "inbox"), "outbox": str(Path("data") / "outbox")}


def test_import_replays_records_a_run_for_the_app(tmp_path: Path, profile: Profile,
                                                  capsys: pytest.CaptureFixture[str]):
    run, mails = bench_run(tmp_path, profile)
    cli.main(["import-replays", "--run", str(run), "--mails", str(mails), "--out", str(tmp_path / "replays")])
    assert "1 readings recorded" in capsys.readouterr().out
    assert len(list((tmp_path / "replays").glob("*.json"))) == 1


def test_estimate_prints_the_desk_size(data_dir: Path, capsys: pytest.CaptureFixture[str]):
    cli.main(["estimate", "--data", str(data_dir)])
    printed = capsys.readouterr().out
    assert "orders" in printed and "30 rows" in printed and "tokens before the mail" in printed


def test_extract_prints_the_typed_fields_with_their_sources(data_dir: Path, tmp_path: Path, fake: FakeClient,
                                                            monkeypatch: pytest.MonkeyPatch,
                                                            capsys: pytest.CaptureFixture[str]):
    monkeypatch.setattr("sub_qperator.app.main.choose_client", lambda config, client: ("live", fake))
    mail = tmp_path / "order.eml"
    mail.write_bytes(eml())
    cli.main(["extract", str(mail), "--data", str(data_dir)])
    printed = capsys.readouterr().out
    assert "load_date" in printed and "2026-12-08" in printed and '"08.12.2026"' in printed
    assert "no_evidence" in printed and "61,000 prompt tokens" in printed
    assert len(fake.calls) == 2  # the default, keyed_rules: the mail alone, then the order
