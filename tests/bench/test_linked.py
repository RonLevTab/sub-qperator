"""Desk v2x: the v2r mailbox plus mail chains whose notices need two mails a part apart."""

from __future__ import annotations

import csv
import json
import random
import shutil
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from bench import linked
from sub_qperator.engine.rulebook import parts
from sub_qperator.profile import load_profile

ROOT = Path(__file__).resolve().parents[2]
V2R, V2X = ROOT / "data" / "desk-v2r", ROOT / "data" / "desk-v2x"
QUOTE = "-----Original Message-----"
NICKNAMES = {"Halle Nord": "linked_halle_nord", "Rheinhafen": "linked_rheinhafen", "Hal Oost": "linked_hal_oost",
             "Arvenne": "linked_arvenne", "Valcasa": "linked_valcasa", "Kestrel": "linked_kestrel_bialmax",
             "Delta-klanten": "linked_delta_beauois"}


def jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def codes(name: str) -> set[str]:
    with (V2X / "tables" / f"{name}.csv").open(encoding="utf-8", newline="") as f:
        return {r["code"] for r in csv.DictReader(f)}


def key(m: dict[str, Any]) -> tuple[str, ...]:
    return m["date"], m["from"], m["subject"], m["text"]


@pytest.fixture(scope="module")
def box() -> list[dict[str, Any]]:
    return jsonl(V2X / "mailbox" / "mailbox.jsonl")


@pytest.fixture(scope="module")
def notices() -> list[dict[str, Any]]:
    return json.loads((V2X / "latent" / "notices.json").read_text(encoding="utf-8"))["rules"]


@pytest.fixture(scope="module")
def chains(box, notices) -> list[list[dict[str, Any]]]:
    by_id = {m["id"]: m for m in box}
    ids = {tuple(n["mails"]) for n in notices if n["group"] == "linked"}
    return [sorted((by_id[i] for i in c), key=lambda m: m["date"]) for c in sorted(ids)]


def text(m: dict[str, Any]) -> str:
    return f"{m['subject']}\n{m['text']}"


def test_the_mailbox_is_v2r_plus_21_in_date_order(box) -> None:
    old = jsonl(V2R / "mailbox" / "mailbox.jsonl")
    assert len(box) == len(old) + 21
    assert not Counter(map(key, old)) - Counter(map(key, box))
    assert [m["date"] for m in box] == sorted(m["date"] for m in box)
    assert [m["id"] for m in box] == [f"r{i:05d}" for i in range(1, len(box) + 1)]


def test_single_notices_keep_their_mails_under_new_ids(box, notices) -> None:
    old_box = {m["id"]: key(m) for m in jsonl(V2R / "mailbox" / "mailbox.jsonl")}
    old = json.loads((V2R / "latent" / "notices.json").read_text(encoding="utf-8"))["rules"]
    new = {m["id"]: key(m) for m in box}
    single = [n for n in notices if n["group"] == "single"]
    assert [n["name"] for n in single] == [n["name"] for n in old]
    for was, now in zip(old, single, strict=True):
        assert [old_box[i] for i in was["mails"]] == [new[i] for i in now["mails"]]


def test_14_single_and_13_linked_notices_on_real_mails(box, notices) -> None:
    assert Counter(n["group"] for n in notices) == {"single": 14, "linked": 13}
    ids = {m["id"] for m in box}
    for n in notices:
        if n["group"] == "linked":
            assert len(n["mails"]) >= 2 and set(n["mails"]) <= ids, n["name"]


def test_linked_notices_name_known_codes_and_allowed_values(notices) -> None:
    sites, customers, offices = codes("sites"), codes("customers"), codes("offices")
    equipment = load_profile(ROOT / "profiles" / "road-freight.yaml").field("equipment_type").values
    allowed = {"dock": set(equipment), "invoice": customers, "office": offices}
    for n in (n for n in notices if n["group"] == "linked"):
        assert not n["site"] or n["site"] in sites, n["name"]
        assert set(n["customers"]) <= customers, n["name"]
        assert n["site"] or n["customers"], n["name"]
        assert n["new"] in allowed[n["kind"]], n["name"]


def test_every_chain_spans_two_parts(box, chains) -> None:
    where = {m["id"]: i for i, p in enumerate(parts(box, 330_000)) for m in p}
    assert len(chains) == 10
    for chain in chains:
        assert len({where[m["id"]] for m in chain}) >= 2, [m["subject"] for m in chain]


def test_no_later_mail_quotes_its_earlier_one(chains) -> None:
    for chain in chains:
        for i, later in enumerate(chain):
            quoted = later["text"].split(QUOTE, 1)[1] if QUOTE in later["text"] else ""
            for earlier in chain[:i]:
                assert earlier["subject"] not in quoted
                own = earlier["text"].split("\n\n--\n", 1)[0]  # the message, before its signature and footer
                assert max(own.splitlines(), key=len) not in later["text"]


@pytest.mark.parametrize("word", sorted(NICKNAMES))
def test_a_nickname_is_in_its_chain_only(box, notices, word) -> None:
    chain = set(next(n["mails"] for n in notices if n["name"] == NICKNAMES[word]))
    holding = {m["id"] for m in box if word in text(m)}
    assert holding and holding <= chain


def _strip(mails: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: v for k, v in m.items() if k not in ("id", "chain")} for m in mails]


def test_chains_are_deterministic_and_match_the_committed_mails(box, notices) -> None:
    sites, customers = linked.rows("sites"), linked.rows("customers")
    a, rules_a = linked.chains(sites, customers, random.Random(7))
    b, rules_b = linked.chains(sites, customers, random.Random(7))
    assert a == b and rules_a == rules_b and len(a) == 21 and len(rules_a) == 13
    seeded, _ = linked.chains(sites, customers, random.Random(linked.SEED))
    ids = {i for n in notices if n["group"] == "linked" for i in n["mails"]}
    committed = sorted((m for m in box if m["id"] in ids), key=lambda m: m["date"])
    assert _strip(sorted(seeded, key=lambda m: m["date"])) == _strip(committed)


def test_build_in_a_copy_gives_the_committed_desk(tmp_path, monkeypatch) -> None:
    src = tmp_path / "desk-v2r"
    shutil.copytree(V2R, src, ignore=shutil.ignore_patterns("mails", "truth"))
    monkeypatch.setattr(linked, "SRC", src)
    monkeypatch.setattr(linked, "DST", tmp_path / "desk-v2x")
    linked.build()
    for name in ("mailbox/mailbox.jsonl", "latent/notices.json", "tables/sites.csv"):
        new, old = (tmp_path / "desk-v2x" / name).read_bytes(), (V2X / name).read_bytes()
        if sys.platform != "win32":  # the committed desk was built on Windows (CRLF); elsewhere a rebuild writes LF
            new, old = new.replace(b"\r\n", b"\n"), old.replace(b"\r\n", b"\n")
        assert new == old, name
    assert not (tmp_path / "desk-v2x" / "truth").exists()
