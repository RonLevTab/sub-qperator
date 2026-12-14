"""full_keyed: the whole shared desk, with keyed search's rows (from the mail arm's reading) as the pointer."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from bench import iterations, report
from bench import run as bench_run
from bench.names import run_id
from bench.run import (
    ARMS,
    RETRIEVED,
    SHARED_PREFIX,
    Run,
    desk_for,
    keyed_rows,
    retrieved,
    shared_desk,
)
from sub_qperator.engine.pointer import POINTER_ROWS, Retriever
from sub_qperator.engine.prompt import build_messages, stable_block
from sub_qperator.profile import load_profile
from sub_qperator.types import Desk, Mail, Profile

ROOT = Path(__file__).resolve().parents[2]
KEYS = {"customer_code": "ACME01", "load_site_code": "GENK01", "unload_site_code": "MILAN02"}


@pytest.fixture(scope="module")
def profile() -> Profile:
    return load_profile(ROOT / "profiles" / "road-freight.yaml")


def _row(no: str, day: int, customer: str, load: str, unload: str) -> dict[str, Any]:
    return {"order_no": no, "order_date": date(2026, 1, 1) + timedelta(days=day), "customer_code": customer,
            "load_site_code": load, "unload_site_code": unload}


@pytest.fixture(scope="module")
def desk() -> Desk:
    # more rows on the keyed customer's sites than the pointer holds, so the cut shows
    history = [_row(f"L-{i:03d}", i, "ACME01", "GENK01", "MILAN02") for i in range(10)]
    history += [_row(f"O-{i:03d}", i, "ACME01", "GENK01", "ROME03") for i in range(5)]
    history += [_row(f"S-{i:03d}", i, "BETA02", "GENK01", "PARIS04") for i in range(300)]
    history += [_row(f"X-{i:03d}", i, "GAMMA03", "LYON05", "PARIS04") for i in range(20)]
    directories = {
        "customers": [
            {"code": "ACME01", "name": "Acme Steel", "email_domain": "acme.be"},
            {"code": "BETA02", "name": "Beta Foods", "email_domain": "beta.it"},
            {"code": "GAMMA03", "name": "Gamma Paper", "email_domain": "gamma.fr"},
        ],
        "sites": [{"code": c, "name": c.title()} for c in ("GENK01", "MILAN02", "ROME03", "PARIS04", "LYON05")],
    }
    return Desk(history=history, directories=directories)


@pytest.fixture
def mail() -> Mail:
    return Mail(id="m1", sender="Jan <jan@acme.be>", to=["orders@desk.example"], subject="Order",
                received_at=datetime(2026, 12, 1, 9, 0, tzinfo=UTC), body="Steel from Genk to Milan.")


def make_run(profile: Profile, desk: Desk, arm: str, tmp_path: Path) -> Run:
    args = argparse.Namespace(arm=arm, split="test", format="csv", effort="low", rep=1)
    shared = shared_desk(arm, desk)
    return Run(args=args, rid=run_id(arm, "test", "csv", "low", 1), data=tmp_path / "desk-v1", profile=profile,
               desk=desk, shared=shared,
               stable=stable_block(profile, shared, "csv") if shared is not None else None,
               retriever=Retriever(profile, desk) if arm in RETRIEVED else None)


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(bench_run, "ROOT", tmp_path)
    return tmp_path


def store_mail_reading(root: Path, mail_id: str, *orders: dict[str, str]) -> None:
    folder = root / "runs" / run_id("mail", "test", "csv", "low", 1)
    folder.mkdir(parents=True, exist_ok=True)
    record = {"reading": {"orders": [{"values": v} for v in orders]}}
    (folder / f"{mail_id}.json").write_text(json.dumps(record), encoding="utf-8")


def test_full_keyed_keeps_the_whole_desk_and_points_at_keyed_rows(profile, desk, mail, root):
    store_mail_reading(root, mail.id, KEYS)
    run = make_run(profile, desk, "full_keyed", root)
    view = desk_for(run, mail)
    assert view.history == desk.history and view.history_scope == run.shared.history_scope
    ranked = keyed_rows(run.retriever, [tuple(KEYS.values())], mail.text())
    assert len(ranked) > POINTER_ROWS
    assert view.pointer == ranked[:POINTER_ROWS]
    nos = [r["order_no"] for r in view.pointer]
    assert nos[:10] == [f"L-{i:03d}" for i in range(9, -1, -1)]  # the lane, newest first
    assert nos[10:15] == [f"O-{i:03d}" for i in range(4, -1, -1)]  # then the customer's other rows
    assert [r["code"] for r in view.sender_records] == ["ACME01"]


def test_full_keyed_shares_the_prefix_and_cache_key_with_full_focus(profile, desk, mail, root):
    store_mail_reading(root, mail.id, KEYS)
    keyed_run, focus_run = make_run(profile, desk, "full_keyed", root), make_run(profile, desk, "full_focus", root)
    assert keyed_run.stable == focus_run.stable
    a = build_messages(profile, desk_for(keyed_run, mail), mail, stable=keyed_run.stable)
    b = build_messages(profile, desk_for(focus_run, mail), mail, stable=focus_run.stable)
    assert a.cache_key == b.cache_key
    assert a.messages[:2] == b.messages[:2]


def test_full_keyed_without_the_mail_arms_reading_raises(profile, desk, mail, root):
    run = make_run(profile, desk, "full_keyed", root)
    with pytest.raises(FileNotFoundError):
        desk_for(run, mail)


def test_keyed_returns_the_rows_keyed_on_the_stored_reading(profile, desk, mail, root):
    other = {"customer_code": "GAMMA03", "load_site_code": "LYON05", "unload_site_code": "PARIS04"}
    store_mail_reading(root, mail.id, KEYS, other)
    run = make_run(profile, desk, "keyed", root)
    expected = keyed_rows(run.retriever, [tuple(KEYS.values()), tuple(other.values())], mail.text())
    assert retrieved(run, mail) == expected
    assert [r["order_no"] for r in expected[:2]] == ["L-009", "X-019"]  # each order's lane in turn


def test_the_arm_is_named_everywhere():
    assert "full_keyed" in ARMS and "full_keyed" in SHARED_PREFIX and "full_keyed" in RETRIEVED
    assert dict(report.ARMS)["full_keyed"] == "Whole desk + keyed pointer"
    assert iterations.ARMS["full_keyed"] == "whole desk + keyed pointer"
    assert set(ARMS) == set(dict(report.ARMS))  # every arm the runner knows has a label in the report
