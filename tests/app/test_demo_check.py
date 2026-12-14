"""The judge's check: recorded answers read again with no key, and recordings that keep their request's key."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest
from appkit import TABLES, bench_run

from sub_qperator.app.replay import ReplayClient, ReplayRecord, import_replays, key_of
from sub_qperator.demo_check import demo_check
from sub_qperator.mail import parse_mime
from sub_qperator.types import Profile

REPO = Path(__file__).resolve().parents[2]


def test_a_record_keeps_its_cache_key_and_prompt_version():
    record = ReplayRecord(key="k", mail_id="m", run_id="r", content="{}", usage={}, model="x",
                          cache_key="cd-abc", prompt_version="v6")
    again = ReplayRecord.model_validate_json(record.model_dump_json())
    assert (again.cache_key, again.prompt_version) == ("cd-abc", "v6")


def test_an_older_record_without_them_still_loads():
    old = {"key": "k", "mail_id": "m", "run_id": "r", "content": "{}", "usage": {}, "model": "x"}
    record = ReplayRecord.model_validate_json(json.dumps(old))
    assert record.cache_key is None and record.prompt_version is None


def test_record_for_finds_the_recording_of_a_text(tmp_path: Path):
    record = ReplayRecord(key=key_of("hello"), mail_id="m", run_id="r", content="{}", usage={}, model="x")
    (tmp_path / f"{key_of('hello')}.json").write_text(record.model_dump_json(), encoding="utf-8")
    client = ReplayClient(tmp_path)
    assert client.record_for("hello") == record
    assert client.record_for("other") is None


def test_import_copies_the_requests_cache_key_and_prompt_version(tmp_path: Path, profile: Profile):
    run, mails = bench_run(tmp_path, profile)
    stored = json.loads((run / "dev-001.json").read_text(encoding="utf-8"))
    stored["reading"]["request"] |= {"cache_key": "cd-123", "prompt_version": "orders-6"}
    (run / "dev-001.json").write_text(json.dumps(stored), encoding="utf-8")
    import_replays(run, mails, tmp_path / "replays")
    mail, _ = parse_mime((mails / "dev-001.eml").read_bytes())
    record = ReplayClient(tmp_path / "replays").record_for(mail.text())
    assert (record.cache_key, record.prompt_version) == ("cd-123", "orders-6")


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "profiles").mkdir()
    shutil.copy(REPO / "profiles" / "road-freight.yaml", tmp_path / "profiles")
    shutil.copytree(TABLES, tmp_path / "data" / "demo-desk" / "tables")
    (tmp_path / "bench").mkdir()
    return tmp_path


def test_a_recorded_mail_reads_again_with_no_key(root: Path, profile: Profile, monkeypatch, capsys):
    run, mails = bench_run(root / "bench", profile)
    import_replays(run, mails, root / "replays")
    (mails / "dev-002.eml").unlink()
    monkeypatch.setenv("SUBQ_API_KEY", "must-not-be-used")
    assert demo_check(root, root / "replays", mails, desk_name="demo-desk")
    out = capsys.readouterr().out
    assert "SUBQ_API_KEY" not in os.environ
    assert "dev-001: 1 order(s)" in out and "recorded before cache keys were kept" in out
    assert out.rstrip().endswith("DEMO OK")


def test_with_no_recordings_the_demo_fails(root: Path, profile: Profile, capsys):
    _, mails = bench_run(root / "bench", profile)
    assert not demo_check(root, root / "no-replays", mails, desk_name="demo-desk")
    out = capsys.readouterr().out
    assert "dev-001: no recorded reading" in out and out.rstrip().endswith("DEMO FAILED")
