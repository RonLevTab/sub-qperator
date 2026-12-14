"""keyed_search and keyed_mailbox: the same keyed past orders and sites, a searched mailbox against the whole one."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from bench import run as bench_run
from bench.names import run_id
from bench.run import ARMS, MAILBOX_ARMS, RETRIEVED, Run, desk_for, keys_folder, lane_sites, searched_mails
from sub_qperator.engine.pointer import BM25, Retriever, words
from sub_qperator.engine.prompt import mailbox_block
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


def _site(code: str, street: str, city: str) -> dict[str, str]:
    return {"code": code, "name": f"{code.title()} depot", "street": street, "postcode": "1000", "city": city, "country": "BE"}


@pytest.fixture(scope="module")
def desk() -> Desk:
    history = [_row(f"L-{i:03d}", i, "ACME01", "GENK01", "MILAN02") for i in range(8)]
    history += [_row(f"X-{i:03d}", i, "BETA02", "LYON05", "PARIS04") for i in range(8)]
    sites = [_site("GENK01", "Kanaalweg 5", "Genk"), _site("MILAN02", "Via Roma 1", "Milano")]
    sites += [_site(f"OTHER{i:02d}", f"Steelstraat {i}", "Steelburg") for i in range(30)]
    sites += [_site("LYON05", "Rue A", "Lyon"), _site("PARIS04", "Rue B", "Paris")]
    directories = {
        "customers": [{"code": "ACME01", "name": "Acme Steel", "email_domain": "acme.be"},
                      {"code": "BETA02", "name": "Beta Foods", "email_domain": "beta.it"}],
        "sites": sites,
    }
    return Desk(history=history, directories=directories)


def _box() -> list[dict[str, Any]]:
    filler = [{"date": f"2026-11-{10 + i:02d}T09:00", "from": "Carrier <c@carrier.example>", "subject": f"Steel delay {i}",
               "text": "steel truck delayed " + "x" * 200} for i in range(10)]
    keyed = {"date": "2026-11-01T08:00", "from": "Site <s@site.example>", "subject": "Docks",
             "text": "From 1 December only mega trailers at Kanaalweg."}
    noise = {"date": "2026-10-01T08:00", "from": "Bank <b@bank.example>", "subject": "Statement", "text": "Your statement."}
    return sorted([*filler, keyed, noise], key=lambda m: m["date"])


@pytest.fixture
def mail() -> Mail:
    return Mail(id="m1", sender="Jan <jan@acme.be>", to=["orders@desk.example"], subject="Order",
                received_at=datetime(2026, 12, 1, 9, 0, tzinfo=UTC), body="Steel from our plant to Milano, steel coils.")


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(bench_run, "ROOT", tmp_path)
    folder = tmp_path / "runs" / "keys-run"
    folder.mkdir(parents=True)
    (folder / "m1.json").write_text(json.dumps({"reading": {"orders": [{"values": KEYS}]}}), encoding="utf-8")
    return tmp_path


def make_run(profile: Profile, desk: Desk, arm: str, root: Path, box: list[dict[str, Any]] | None = None) -> Run:
    box = _box() if box is None else box
    args = argparse.Namespace(arm=arm, split="test", format="csv", effort="low", rep=1, keys_run="keys-run")
    return Run(args=args, rid=run_id(arm, "test", "csv", "low", 1), data=root / "desk-v2n", profile=profile, desk=desk,
               shared=None, stable=None, retriever=Retriever(profile, desk), mailbox=box,
               mail_index=BM25([words(f"{m['from']} {m['subject']} {m['text']}") for m in box]),
               site_index=BM25([words(" ".join(str(v) for v in s.values())) for s in desk.directories["sites"]]))


def test_the_arms_are_named() -> None:
    assert MAILBOX_ARMS == {"keyed_search", "keyed_mailbox"}
    assert MAILBOX_ARMS <= set(ARMS) and MAILBOX_ARMS <= RETRIEVED


def test_the_two_arms_differ_only_in_the_mailbox(profile, desk, mail, root, monkeypatch) -> None:
    monkeypatch.setattr(bench_run, "SEARCHED_MAIL_CHARS", 1200)
    search = desk_for(make_run(profile, desk, "keyed_search", root), mail)
    whole = desk_for(make_run(profile, desk, "keyed_mailbox", root), mail)
    assert search.history == whole.history and search.history
    assert search.directories == whole.directories
    assert search.history_scope == whole.history_scope
    assert whole.mailbox == _box()
    assert 0 < len(search.mailbox) < len(whole.mailbox)
    assert {r["order_no"] for r in search.history} >= {f"L-{i:03d}" for i in range(8)}


def test_searched_mails_fit_the_room_by_date_with_the_keyed_site(profile, desk, mail, root) -> None:
    run = make_run(profile, desk, "keyed_search", root)
    room = 1000
    found = searched_mails(run, mail, [tuple(KEYS.values())], room)
    assert sum(len(mailbox_block([m])) for m in found) <= room
    assert [m["date"] for m in found] == sorted(m["date"] for m in found)
    assert any("Kanaalweg" in m["text"] for m in found)  # named by the key's record, not by the mail
    assert not any(m["subject"] == "Statement" for m in found)  # no word in common, never found
    assert "Kanaalweg" not in mail.text()


def test_a_mail_too_big_is_skipped_and_the_next_tried(profile, desk, mail, root) -> None:
    big = {"date": "2026-11-30T08:00", "from": "Acme <a@acme.be>", "subject": "Steel steel Milano",
           "text": "steel Milano Kanaalweg " * 200}
    small = {"date": "2026-11-29T08:00", "from": "Acme <a@acme.be>", "subject": "Steel", "text": "steel coils"}
    run = make_run(profile, desk, "keyed_search", root, [big, small])
    found = searched_mails(run, mail, [tuple(KEYS.values())], len(mailbox_block([small])) + 10)
    assert found == [small]


def test_lane_sites_keyed_first_then_matches_up_to_the_cap(profile, desk, mail, root, monkeypatch) -> None:
    monkeypatch.setattr(bench_run, "SITE_ROWS", 5)
    run = make_run(profile, desk, "keyed_search", root)
    rows = [_row("B-1", 1, "BETA02", "LYON05", "PARIS04")]
    view = lane_sites(run, mail, [tuple(KEYS.values())], rows)
    codes = [s["code"] for s in view.directories["sites"]]
    assert len(codes) == 5 and len(set(codes)) == 5
    assert set(codes[:4]) == {"GENK01", "MILAN02", "LYON05", "PARIS04"}  # the rows' and the keys' sites
    assert view.directories["customers"] == desk.directories["customers"]
    assert view.history == desk.history


def test_lane_sites_fills_from_word_matches(profile, desk, mail, root, monkeypatch) -> None:
    monkeypatch.setattr(bench_run, "SITE_ROWS", 6)
    run = make_run(profile, desk, "keyed_search", root)
    codes = [s["code"] for s in lane_sites(run, mail, [(None, None, None)], []).directories["sites"]]
    assert len(codes) == 6
    assert "MILAN02" in codes  # "Milano" in the mail


def test_keys_folder_without_keys_run(profile, desk, root) -> None:
    run = make_run(profile, desk, "keyed_search", root)
    assert keys_folder(run) == root / "runs" / "keys-run"
    run.args = argparse.Namespace(arm="keyed_search", split="test", format="csv", effort="low", rep=1)
    assert keys_folder(run) == root / "runs" / run_id("mail", "test", "csv", "low", 1, "desk-v2n")


def test_lane_sites_keeps_every_keyed_site_past_the_cap(profile, desk, mail, root, monkeypatch) -> None:
    # documents the current behaviour: the cap limits the word matches, never the keyed sites
    monkeypatch.setattr(bench_run, "SITE_ROWS", 2)
    run = make_run(profile, desk, "keyed_search", root)
    rows = [_row("B-1", 1, "BETA02", "LYON05", "PARIS04")]
    codes = {s["code"] for s in lane_sites(run, mail, [tuple(KEYS.values())], rows).directories["sites"]}
    assert codes == {"GENK01", "MILAN02", "LYON05", "PARIS04"}
