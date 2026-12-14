"""Planted defects: each planter changes one answer when it applies, and the app's checks flag what it planted."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from bench import planted
from bench.planted import Context
from sub_qperator.engine.checks import Basis
from sub_qperator.engine.shape import shape_field
from sub_qperator.profile import load_profile
from sub_qperator.types import Desk, FieldAnswer, Profile

ROOT = Path(__file__).resolve().parents[2]
MAIL = "Please collect at Genk on 08.12.2026, 24000 kg, PO 4500012345."


@pytest.fixture(scope="module")
def profile() -> Profile:
    return load_profile(ROOT / "profiles" / "road-freight.yaml")


@pytest.fixture
def ctx(profile: Profile) -> Context:
    history = [
        {"order_no": "O-1", "order_date": date(2026, 9, 1), "customer_code": "ACME01", "department_code": "ROAD"},
        {"order_no": "O-2", "order_date": date(2026, 10, 1), "customer_code": "ACME01", "department_code": "BULK"},
        {"order_no": "O-3", "order_date": date(2026, 10, 2), "customer_code": "BETA02", "department_code": "SEA"},
    ]
    directories = {"customers": [{"code": "ACME01"}, {"code": "BETA02"}], "sites": [{"code": "GENK01"}],
                   "offices": [{"code": "GNK"}],
                   "departments": [{"code": "ROAD"}, {"code": "BULK"}, {"code": "SEA"}]}
    return Context(profile, Desk(history=history, directories=directories))


def basis(ctx: Context) -> Basis:
    return Basis(mail_text=MAIL, mail_date=date(2026, 12, 1), codes=ctx.codes, orders=ctx.orders)


def answer(value: str, source: str = "mail", quote: str = "", past_orders: list[str] | None = None) -> FieldAnswer:
    return FieldAnswer(value=value, source=source, quote=quote, past_orders=past_orders or [], note="")


def new_flags(profile: Profile, ctx: Context, key: str, before: FieldAnswer, after: FieldAnswer) -> set[str]:
    f = profile.field(key)
    old = {fl.code for fl in shape_field(f, before, basis(ctx))[1].flags}
    return {fl.code for fl in shape_field(f, after, basis(ctx))[1].flags} - old


HABIT = answer("ROAD", "history", past_orders=["O-1"])
WEIGHT = answer("24000", "mail", "24000 kg")
CUSTOMER = answer("ACME01", "history", past_orders=["O-1"])


@pytest.mark.parametrize(("planter", "key", "original", "expected"), [
    (planted.fake_quote, "gross_weight_kg", WEIGHT, "quote_not_found"),
    (planted.changed_value_same_quote, "gross_weight_kg", WEIGHT, "quote_disagrees"),
    (planted.unknown_code, "customer_code", CUSTOMER, "unknown_code"),
    (planted.code_from_another_directory, "customer_code", CUSTOMER, "unknown_code"),
    (planted.uncited, "department_code", HABIT, "no_evidence"),
    (planted.invented_order, "department_code", HABIT, "unknown_order"),
    (planted.value_no_cited_order_carries, "department_code", HABIT, "orders_disagree"),
    (planted.date_from_history, "load_date", answer("2026-12-08", "mail", "08.12.2026"), "mail_only_from_history"),
    (planted.value_without_source, "gross_weight_kg", WEIGHT, "no_source"),
    (planted.unreadable, "gross_weight_kg", WEIGHT, "bad_format"),
])
def test_a_planted_defect_raises_its_flag(profile, ctx, planter, key, original, expected):
    assert not {fl.code for fl in shape_field(profile.field(key), original, basis(ctx))[1].flags} - {"reformatted"}
    changed = planter(profile.field(key), original, ctx)
    assert changed is not None and changed != original
    assert expected in new_flags(profile, ctx, key, original, changed)


@pytest.mark.parametrize(("planter", "key", "original"), [
    (planted.fake_quote, "department_code", HABIT),
    (planted.changed_value_same_quote, "goods_description", answer("STEEL", "mail", "steel")),
    (planted.unknown_code, "gross_weight_kg", WEIGHT),
    (planted.uncited, "gross_weight_kg", WEIGHT),
    (planted.invented_order, "department_code", answer("", "empty")),
    (planted.date_from_history, "load_time", answer("08:00", "mail", "08:00")),
    (planted.value_without_source, "department_code", answer("", "empty")),
    (planted.unreadable, "goods_description", answer("STEEL", "mail", "steel")),
    (planted.plausible_habit, "department_code", answer("SEA", "history", past_orders=["O-3"])),
    (planted.plausible_habit, "department_code", answer("ROAD", "history", past_orders=["O-404"])),
])
def test_a_planter_that_does_not_apply_returns_none(profile, ctx, planter, key, original):
    assert planter(profile.field(key), original, ctx) is None


def test_a_plausible_habit_cites_an_order_of_the_same_customer_that_carries_it(profile, ctx):
    changed = planted.plausible_habit(profile.field("department_code"), HABIT, ctx)
    assert changed.value == "BULK" and changed.past_orders == ["O-2"]
    row = ctx.orders[changed.past_orders[0]]
    assert row["customer_code"] == "ACME01" and row["department_code"] == changed.value
    assert not new_flags(profile, ctx, "department_code", HABIT, changed)


def test_every_defect_names_its_planter_and_only_the_habit_expects_no_flag():
    assert [name for name, (_, codes) in planted.DEFECTS.items() if not codes] == ["a plausible habit of the same customer"]
