"""bench.rulebook's scoring against the notices the desk was sent, and the bench's rule arms."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from bench import run as bench_run
from bench.names import run_id
from bench.rulebook import folder, matches, narrowed, score
from bench.run import ARMS, LEAN_ARMS, RULE_ARMS, Run, desk_for, parse_args, prepare
from sub_qperator.engine.pointer import BM25, Retriever, words
from sub_qperator.profile import load_profile
from sub_qperator.types import Desk, Flag, Mail, Profile, Rule, Rulebook

ROOT = Path(__file__).resolve().parents[2]
DAY = "2026-12-01"


def notice(name: str, kind: str, new: str, *, in_force: bool = True, since: str = DAY, **covered: Any) -> dict[str, Any]:
    return {"name": name, "kind": kind, "new": new, "in_force": in_force, "since": since, **covered}


NOTICES = [
    notice("dock", "dock", "13.6 MEGA", site="SITE2"),
    notice("invoice", "invoice", "ACME02", customers=["ACME01"]),
    notice("office", "office", "GNT", in_force=False, countries=["GB"]),
    notice("key_account", "key_account", "KA1", in_force=False, customers=["ACME01"]),
    notice("goods", "goods", "NEW NAME", customers=["ACME01"]),
]


def rule(rid: str, field: str, covered: str, codes: list[str], value: str, starts: str = DAY, **kw: Any) -> Rule:
    return Rule(id=rid, field=field, covers=covered, codes=codes, value=value, starts=date.fromisoformat(starts), **kw)


@pytest.fixture
def data(tmp_path: Path) -> Path:
    (tmp_path / "latent").mkdir()
    (tmp_path / "latent" / "notices.json").write_text(json.dumps({"rules": NOTICES}), encoding="utf-8")
    return tmp_path


def test_matches_needs_field_code_and_value() -> None:
    dock = rule("R1", "equipment_type", "sites", ["SITE2"], "13.6 mega ")
    assert matches(dock, NOTICES[0])  # case and spacing of the value do not matter
    assert not matches(rule("R1", "equipment_type", "sites", ["SITE9"], "13.6 MEGA"), NOTICES[0])
    assert not matches(rule("R1", "office_code", "sites", ["SITE2"], "13.6 MEGA"), NOTICES[0])
    assert not matches(rule("R1", "equipment_type", "sites", ["SITE2"], "13.6 REEFER"), NOTICES[0])
    assert matches(rule("R3", "office_code", "countries", ["GB"], "GNT"), NOTICES[2])


def test_score_counts_right_found_and_false(data) -> None:
    book = Rulebook(rules=[
        rule("R1", "equipment_type", "sites", ["SITE2"], "13.6 MEGA"),  # right
        rule("R2", "invoice_party_code", "customers", ["ACME01"], "ACME02", starts="2026-12-02"),  # wrong day
        rule("R3", "office_code", "countries", ["GB"], "GNT", state="postponed"),  # postponed, not in force: right
        rule("R4", "department_code", "customers", ["ACME01"], "KA1"),  # postponed notice kept in force: wrong
        rule("R5", "office_code", "all", [], "XYZ"),  # in force and matches nothing: false
        rule("R6", "office_code", "all", [], "ABC", flags=[Flag(code="quote_not_found", message="x")]),  # unverified
    ])
    out = score(book, data)
    assert out["notices_right"] == "2 of 5"
    assert out["notices_found"] == "4 of 5"
    assert out["false_rules"] == 1 and out["false"][0].startswith("R5 office_code all")
    assert out["verified"] == 5 and out["rules"] == 6
    assert out["unverified"] == ["R6 ['quote_not_found']"]
    by = {r["notice"]: r for r in out["by_notice"]}
    assert by["dock"]["right"] and by["office"]["right"]
    assert not by["invoice"]["right"] and by["invoice"]["found"]
    assert not by["key_account"]["right"] and not by["goods"]["found"]


def test_an_unverified_rule_for_a_postponed_notice_is_not_shown(data) -> None:
    book = Rulebook(rules=[rule("R4", "department_code", "customers", ["ACME01"], "KA1",
                                flags=[Flag(code="unknown_code", message="x")])])
    by = {r["notice"]: r for r in score(book, data)["by_notice"]}
    assert by["key_account"]["found"] and by["key_account"]["right"]


def test_narrowed_keeps_the_named_sites_then_the_best_matches() -> None:
    sites = [{"code": f"S{i}", "name": f"Depot {i}", "city": city}
             for i, city in enumerate(["Genk", "Milano", "Lyon", "Paris", "Gent"])]
    desk = Desk(history=[{"order_no": "x"}], directories={"sites": sites, "customers": [{"code": "C1"}]})
    found = [{"e_codes": ["S3"], "b_quote": "mega trailers at Milano", "a_mail": "2026-11-01 | From: a | Subject: b"}]
    view = narrowed(desk, found, rows=2)
    assert [s["code"] for s in view.directories["sites"]] == ["S3", "S1"]
    assert view.directories["customers"] == [{"code": "C1"}] and view.history == []


def test_folder_name() -> None:
    assert folder(Path("data/desk-v2n"), "chunked", "high", True).name == "rulebook-v2n-chunked-history-high"
    assert folder(Path("data/desk-v2r"), "whole", "low", False).name == "rulebook-v2r-whole-low"


# --- the rule arms --------------------------------------------------------------------------------


KEYS = {"customer_code": "ACME01", "load_site_code": "GENK01", "unload_site_code": "MILAN02"}


@pytest.fixture(scope="module")
def profile() -> Profile:
    return load_profile(ROOT / "profiles" / "road-freight.yaml")


@pytest.fixture(scope="module")
def desk() -> Desk:
    history = [{"order_no": f"L-{i:03d}", "order_date": date(2026, 1, 1) + timedelta(days=i), "customer_code": "ACME01",
                "load_site_code": "GENK01", "unload_site_code": "MILAN02"} for i in range(6)]
    sites = [{"code": c, "name": f"{c} depot", "street": "Weg 1", "postcode": "1000", "city": city, "country": "BE"}
             for c, city in [("GENK01", "Genk"), ("MILAN02", "Milano"), ("LYON05", "Lyon")]]
    directories = {"customers": [{"code": "ACME01", "name": "Acme Steel", "email_domain": "acme.be"}], "sites": sites}
    return Desk(history=history, directories=directories)


@pytest.fixture
def mail() -> Mail:
    return Mail(id="m1", sender="Jan <jan@acme.be>", to=["orders@desk.example"], subject="Order",
                received_at=datetime(2026, 12, 10, 9, 0, tzinfo=UTC), body="Steel coils from Genk to Milano.")


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(bench_run, "ROOT", tmp_path)
    keys = tmp_path / "runs" / "keys-run"
    keys.mkdir(parents=True)
    (keys / "m1.json").write_text(json.dumps({"reading": {"orders": [{"values": KEYS}]}}), encoding="utf-8")
    return tmp_path


BOOK = [
    rule("live", "equipment_type", "sites", ["GENK01"], "13.6 MEGA"),
    rule("later", "office_code", "all", [], "GNK", starts="2027-01-01"),
    rule("ended", "office_code", "all", [], "MIL", ends=date(2026, 12, 9)),
    rule("postponed", "department_code", "all", [], "ROAD", state="postponed"),
    rule("unverified", "department_code", "all", [], "BULK", flags=[Flag(code="unknown_code", message="x")]),
]


def make_run(profile: Profile, desk: Desk, arm: str, root: Path, rules: list[Rule] | None = None) -> Run:
    args = argparse.Namespace(arm=arm, split="test", format="csv", effort="low", rep=1, keys_run="keys-run")
    return Run(args=args, rid=run_id(arm, "test", "csv", "low", 1), data=root / "desk", profile=profile, desk=desk,
               shared=None, stable=None, retriever=Retriever(profile, desk), mailbox=[{"date": "x", "from": "a",
               "subject": "s", "text": "t"}], rules=list(rules or []),
               site_index=BM25([words(" ".join(str(v) for v in s.values())) for s in desk.directories["sites"]]))


def test_the_rule_arms_are_lean_arms() -> None:
    assert RULE_ARMS == {"keyed_rules_whole", "keyed_rules_chunked"}
    assert {"keyed_nomail", *RULE_ARMS} <= LEAN_ARMS <= set(ARMS)


def test_keyed_nomail_has_no_mailbox_and_no_rules(profile, desk, mail, root) -> None:
    view = desk_for(make_run(profile, desk, "keyed_nomail", root, BOOK), mail)
    assert view.mailbox == [] and view.rules == []
    assert view.history


@pytest.mark.parametrize("arm", sorted(RULE_ARMS))
def test_a_rule_arm_sees_the_rules_in_force_on_the_mail_day(profile, desk, mail, root, arm) -> None:
    view = desk_for(make_run(profile, desk, arm, root, BOOK), mail)
    assert [r.id for r in view.rules] == ["live", "later"]
    assert view.mailbox == []
    bare = desk_for(make_run(profile, desk, "keyed_nomail", root, BOOK), mail)
    assert view.history == bare.history and view.directories == bare.directories  # the rules are the one difference


def test_parse_args_takes_a_rulebook() -> None:
    args = parse_args(["--arm", "keyed_rules_chunked", "--rulebook", "runs/x/rulebook.json"])
    assert args.rulebook == "runs/x/rulebook.json"


def _args(arm: str, rulebook: str | None) -> argparse.Namespace:
    return argparse.Namespace(arm=arm, split="test", format="csv", effort="low", rep=1, data="data/desk-v2n",
                              rulebook=rulebook)


def test_a_rule_arm_without_a_rulebook_exits(profile, desk, monkeypatch) -> None:
    monkeypatch.setattr(bench_run, "load_desk", lambda *a, **k: desk)
    with pytest.raises(SystemExit, match="needs --rulebook"):
        prepare(_args("keyed_rules_whole", None))


def test_prepare_reads_the_rulebook_for_rule_arms_only(profile, desk, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(bench_run, "load_desk", lambda *a, **k: desk)
    path = tmp_path / "rulebook.json"
    path.write_text(Rulebook(rules=BOOK).model_dump_json(), encoding="utf-8")
    run = prepare(_args("keyed_rules_chunked", str(path)))
    assert [r.id for r in run.rules] == [r.id for r in BOOK]
    assert run.mailbox == [] and run.site_index is not None and run.retriever is not None
    assert prepare(_args("keyed_nomail", str(path))).rules == []


# --- groups ---------------------------------------------------------------------------------------


def test_score_counts_each_group(tmp_path: Path) -> None:
    (tmp_path / "latent").mkdir()
    grouped = [NOTICES[0] | {"group": "single"}, NOTICES[1] | {"group": "linked"}]
    (tmp_path / "latent" / "notices.json").write_text(json.dumps({"rules": grouped}), encoding="utf-8")
    out = score(Rulebook(rules=[rule("R1", "equipment_type", "sites", ["SITE2"], "13.6 MEGA")]), tmp_path)
    assert [(r["notice"], r["group"], r["right"]) for r in out["by_notice"]] == [
        ("dock", "single", True), ("invoice", "linked", False)]
    assert out["by_group"] == {"linked": "0 of 1", "single": "1 of 1"}


def test_notices_without_a_group_are_single(data) -> None:
    out = score(Rulebook(rules=[rule("R1", "equipment_type", "sites", ["SITE2"], "13.6 MEGA")]), data)
    assert {r["group"] for r in out["by_notice"]} == {"single"}
    assert out["by_group"] == {"single": "3 of 5"}  # dock, and the two postponed notices with no rule in force
