"""bench.notices: what each rule does to a true order, the order's day, and the mail around the notices."""

from __future__ import annotations

import random
from datetime import date
from typing import Any

import pytest

from bench.notices import MEGA, TAUT, Rule, apply, decoys, dress, mail, notices, order_day, routine

COUNTRIES = {"ACME01": "GB", "BETA02": "ES", "DUTCH03": "NL"}


def cell(expected: str, stated: bool = False, basis: str = "habit") -> dict[str, Any]:
    return {"expected": expected, "basis": basis, "stated": stated}


def truth(load_date: str = "2026-12-02", unload_date: str = "", customer: str = "ACME01", **cells: dict[str, Any]) -> dict[str, Any]:
    fields = {
        "load_date": cell(load_date, stated=True, basis="mail"),
        "unload_date": cell(unload_date, stated=bool(unload_date), basis="mail"),
        "load_site_code": cell("SITE1"),
        "unload_site_code": cell("SITE2"),
        "equipment_type": cell(TAUT),
        "office_code": cell("ANR"),
        "invoice_party_code": cell(customer),
        "goods_description": cell("OLD NAME"),
        "department_code": cell("EXP"),
    }
    fields.update(cells)
    return {"customer_code": customer, "received_at": "2026-11-28T09:00:00+00:00", "fields": fields}


RULES = {
    "dock": Rule("dock", "dock", date(2026, 12, 1), site="SITE2", old=TAUT, new=MEGA),
    "office": Rule("office", "office", date(2026, 12, 1), countries=("GB",), old="ANR", new="GNT"),
    "invoice": Rule("invoice", "invoice", date(2026, 12, 1), customers=("ACME01",), new="ACME02"),
    "goods": Rule("goods", "goods", date(2026, 12, 1), customers=("ACME01",), old="OLD NAME", new="NEW NAME"),
    "key_account": Rule("key_account", "key_account", date(2026, 12, 1), customers=("ACME01",), new="KA1"),
}
CELL = {"dock": "equipment_type", "office": "office_code", "invoice": "invoice_party_code",
        "goods": "goods_description", "key_account": "department_code"}
NEW = {"dock": MEGA, "office": "GNT", "invoice": "ACME02", "goods": "NEW NAME", "key_account": "KA1"}


@pytest.mark.parametrize("kind", list(RULES))
@pytest.mark.parametrize("day", ["2026-12-01", "2026-12-09"])
def test_each_rule_changes_its_cell_on_and_after_its_day(kind, day) -> None:
    # the dock rule looks at the unload leg's day, which is empty here, so it falls back to the load day
    t = truth(load_date=day)
    before = {k: dict(v) for k, v in t["fields"].items()}
    assert apply([RULES[kind]], t, COUNTRIES) == [(kind, True)]
    key = CELL[kind]
    assert t["fields"][key] == {**before[key], "expected": NEW[kind], "basis": "notice"}
    assert {k: v for k, v in t["fields"].items() if k != key} == {k: v for k, v in before.items() if k != key}


@pytest.mark.parametrize("kind", list(RULES))
def test_before_its_day_a_rule_marks_and_keeps(kind) -> None:
    t = truth(load_date="2026-11-30")
    old = t["fields"][CELL[kind]]["expected"]
    assert apply([RULES[kind]], t, COUNTRIES) == [(kind, False)]
    assert t["fields"][CELL[kind]] == {"expected": old, "basis": "notice", "stated": False}


@pytest.mark.parametrize("kind", list(RULES))
def test_a_stated_cell_is_never_touched(kind) -> None:
    key = CELL[kind]
    t = truth(**{key: cell(truth()["fields"][key]["expected"], stated=True, basis="mail")})
    before = dict(t["fields"][key])
    assert apply([RULES[kind]], t, COUNTRIES) == []
    assert t["fields"][key] == before


def test_a_postponed_rule_marks_but_keeps() -> None:
    r = Rule("late", "dock", date(2026, 12, 1), in_force=False, site="SITE1", old=TAUT, new=MEGA)
    t = truth(load_date="2026-12-15")
    assert apply([r], t, COUNTRIES) == [("late", False)]
    assert t["fields"]["equipment_type"] == {"expected": TAUT, "basis": "notice", "stated": False}


def test_rules_leave_orders_they_do_not_concern() -> None:
    t = truth(customer="BETA02", invoice_party_code=cell("BETA02"))  # Spain, another customer
    t["fields"]["load_site_code"] = cell("ELSE1")
    t["fields"]["unload_site_code"] = cell("ELSE2")
    before = {k: dict(v) for k, v in t["fields"].items()}
    assert apply(list(RULES.values()), t, COUNTRIES) == []
    assert t["fields"] == before


def test_dock_rule_needs_the_old_equipment_and_reads_the_legs_day() -> None:
    dock = RULES["dock"]
    box = truth(equipment_type=cell("13.6 BOX"))
    assert apply([dock], box, COUNTRIES) == []
    # the unload site's leg: the unload day decides, not the load day
    t = truth(load_date="2026-11-28", unload_date="2026-12-01")
    assert apply([dock], t, COUNTRIES) == [("dock", True)]
    t = truth(load_date="2026-12-03", unload_date="2026-11-30")
    assert apply([dock], t, COUNTRIES) == [("dock", False)]


def test_key_account_leaves_a_department_already_ka1() -> None:
    t = truth(department_code=cell("KA1"))
    assert apply([RULES["key_account"]], t, COUNTRIES) == []
    assert t["fields"]["department_code"]["basis"] == "habit"


def test_order_day_falls_back_leg_then_load_then_received() -> None:
    assert order_day(truth(load_date="2026-12-02", unload_date="2026-12-04"), "unload") == date(2026, 12, 4)
    assert order_day(truth(load_date="2026-12-02"), "unload") == date(2026, 12, 2)
    assert order_day(truth(load_date="2026-12-02", unload_date="2026-12-04")) == date(2026, 12, 2)
    assert order_day(truth(load_date="")) == date(2026, 11, 28)
    assert order_day(truth(load_date="not a day"), "unload") == date(2026, 11, 28)


def test_dress_adds_a_signature_after_the_original_text() -> None:
    m = mail(date(2026, 11, 5), "Marco Bianchi <marco.bianchi@torani.example>", "Name", "Body of the notice.", random.Random(1))
    dress(m, random.Random(2), quotes=[])
    assert m["text"].startswith("Body of the notice.\n\n--\nMarco Bianchi\n")
    assert "www.torani.example" in m["text"]
    assert "-----Original Message-----" not in m["text"]


def test_dress_may_quote_an_earlier_mail_below_the_text() -> None:
    q = {"from": "X <x@y.example>", "date": "2026-11-01T08:00", "subject": "Old", "text": "line one\nline two"}
    for seed in range(40):
        m = {"from": "A B <a.b@c.example>", "text": "Top."}
        dress(m, random.Random(seed), quotes=[q])
        if "-----Original Message-----" in m["text"]:
            assert m["text"].startswith("Top.")
            assert "> line one\n> line two" in m["text"]
            return
    pytest.fail("no seed quoted the earlier mail")


def _sites(n: int) -> dict[str, dict[str, str]]:
    return {f"S{i:02d}": {"code": f"S{i:02d}", "name": f"Site{i:02d} Warehouse", "street": f"Street {i}",
                          "postcode": f"{1000 + i}", "city": f"City{i:02d}", "country": "BE"} for i in range(n)}


def _customers(n: int) -> dict[str, dict[str, str]]:
    return {f"C{i:02d}": {"code": f"C{i:02d}", "name": f"Customer{i:02d} NV", "street": f"Road {i}", "postcode": f"{2000 + i}",
                          "city": f"Town{i:02d}", "country": "BE", "email_domain": f"cust{i:02d}.example"} for i in range(n)}


def test_decoys_never_name_a_used_site_or_customer() -> None:
    sites, customers = _sites(60), _customers(30)
    used_sites, used_customers = {f"S{i:02d}" for i in range(0, 60, 3)}, {f"C{i:02d}" for i in range(0, 30, 3)}
    out = decoys(sites, customers, used_sites, used_customers, random.Random(5))
    assert len(out) == 25 + 15 + 12
    text = "\n".join(f"{m['from']} {m['subject']} {m['text']}" for m in out)
    for code in used_sites:
        assert sites[code]["name"] not in text and sites[code]["street"] + "," not in text
    for code in used_customers:
        assert customers[code]["name"] not in text and customers[code]["email_domain"] not in text


def test_routine_mails_stay_in_the_window_and_name_their_order() -> None:
    sites, customers = _sites(4), _customers(2)
    orders = [{"order_no": f"O-{i}", "order_date": "2026-11-10", "customer_code": "C00", "load_site_code": "S00",
               "unload_site_code": "S01", "customer_reference": "", "unload_date": "", "load_date": "2026-11-12",
               "goods_description": "STEEL", "equipment_type": TAUT, "package_count": "2", "package_type": "PLT"}
              for i in range(3)]
    orders.append({**orders[0], "order_no": "OLD", "order_date": "2026-01-01"})
    out = routine(orders, sites, customers, random.Random(3), 60)
    assert len(out) == 60
    assert all("2026-09-01" <= m["date"][:10] <= "2026-12-03" for m in out)
    assert not any("OLD" in m["subject"] or "OLD" in m["text"] for m in out)  # only recent orders


def test_notices_builds_every_rule_with_its_mails() -> None:
    codes = ["BEANR015", "BELOM007", "DEDTM004", "BEANR022", "BEHSL002"]
    sites = {c: {"code": c, "name": f"{c} Logistics NV", "street": "Kaai 1", "postcode": "2000", "city": "Antwerpen",
                 "country": "BE"} for c in codes}
    customers = {c: {"code": c, "name": f"{c} SA", "street": "Rue 1", "postcode": "1000", "city": "Lyon", "country": "FR",
                     "email_domain": f"{c.lower()}.example"}
                 for c in ["FONIGAGRRHE01", "EDERHCONHAM01", "TORANCHEPDV01", "MERSTPAPAAL01", "FONRIAUTCRL01",
                           "KEMLACHELOM01", "ADANICHENVR01"]}
    rules, new_customers = notices(sites, customers, random.Random(13))
    assert {r.kind for r in rules} == {"dock", "office", "invoice", "goods", "key_account"}
    assert all(r.mails for r in rules if r.name != "office_spain")  # the Spain rule rides on the UK mail
    assert [r.name for r in rules if not r.in_force] == ["dock_velvliet_postponed"]
    assert len(next(r for r in rules if not r.in_force).mails) == 2
    assert {c["code"] for c in new_customers} == {"FONIGAGRRHE02", "EDERHCONHAM02", "ADANICHENVR02"}
    assert "FONIGAGRRHE02" not in customers  # the input directory is not changed
