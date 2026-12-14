from __future__ import annotations

from datetime import date, time
from decimal import Decimal
from typing import get_args

import pytest

from sub_qperator.fieldtypes import (
    TYPES,
    Unreadable,
    canonical,
    parse,
    read_date,
    read_decimal,
    read_integer,
    read_surface,
    read_time,
    read_weight,
)
from sub_qperator.types import FieldType

REF = date(2026, 12, 1)


def test_every_field_type_has_one_entry_in_the_registry() -> None:
    assert list(TYPES) == list(get_args(FieldType))
    assert all(spec.form.endswith(".") for spec in TYPES.values())


@pytest.mark.parametrize(
    ("text", "kg"),
    [
        ("24.000 kg", 24000),
        ("24,000 kg", 24000),
        ("24 000 kg", 24000),
        ("24 000 kg", 24000),
        ("24 000 kg", 24000),
        ("24 t", 24000),
        ("24to", 24000),
        ("ca. 23,8 t", 23800),
        ("2.500 t", 2500),
        ("1.5 t", 1500),
        ("27,500 KG", 27500),
        ("24000", 24000),
        ("1.234.567 kg", 1234567),
        ("0.5 t", 500),
        ("2 pallets 800 kg", 800),
        ("22 pallets", 22),  # one number and no unit is taken as kilograms
    ],
)
def test_read_weight(text: str, kg: int) -> None:
    assert read_weight(text) == kg


@pytest.mark.parametrize("text", ["2 pallets 800", "no weight", ""])
def test_read_weight_unreadable(text: str) -> None:
    with pytest.raises(Unreadable):
        read_weight(text)


def test_read_weight_two_bare_numbers_split_by_space_is_unreadable() -> None:
    with pytest.raises(Unreadable):
        read_weight("12 34")


@pytest.mark.parametrize(
    ("text", "ref", "want"),
    [
        ("2026-12-08", None, date(2026, 12, 8)),
        ("2026-12-08T10:00", None, date(2026, 12, 8)),
        ("08.12.2026", None, date(2026, 12, 8)),
        ("8/12", REF, date(2026, 12, 8)),
        ("08-12-26", None, date(2026, 12, 8)),
        ("8 December 2026", None, date(2026, 12, 8)),
        ("December 8, 2026", None, date(2026, 12, 8)),
        ("Tue 8 Dec", REF, date(2026, 12, 8)),
        ("8 maart 2026", None, date(2026, 3, 8)),
        ("8. Dezember", REF, date(2026, 12, 8)),
        ("1er décembre", REF, date(2026, 12, 1)),
        ("8 décembre 2026", None, date(2026, 12, 8)),
        ("8 dicembre", REF, date(2026, 12, 8)),
        ("3 jan", date(2026, 12, 20), date(2027, 1, 3)),
        ("28 dec", date(2027, 1, 3), date(2026, 12, 28)),
        ("8 mei", REF, date(2027, 5, 8)),
    ],
)
def test_read_date(text: str, ref: date | None, want: date) -> None:
    assert read_date(text, ref) == want


@pytest.mark.parametrize(("text", "ref"), [("31.02.2026", None), ("31.02", REF), ("8/12", None), ("soon", REF)])
def test_read_date_unreadable(text: str, ref: date | None) -> None:
    with pytest.raises(Unreadable):
        read_date(text, ref)


def test_read_date_month_needs_word_boundary() -> None:
    assert read_date("12 Decks, ETA 08.12.2026", REF) == date(2026, 12, 8)


@pytest.mark.parametrize(
    ("text", "want"),
    [("08:30", time(8, 30)), ("8:30", time(8, 30)), ("0830", time(8, 30)), ("8h30", time(8, 30)),
     ("8u30", time(8, 30)), ("14.15", time(14, 15)), ("14 uhr", time(14, 0)), ("8h", time(8, 0))],
)
def test_read_time(text: str, want: time) -> None:
    assert read_time(text) == want


@pytest.mark.parametrize("text", ["25:00", "9", "12:75", "morning"])
def test_read_time_unreadable(text: str) -> None:
    with pytest.raises(Unreadable):
        read_time(text)


def test_read_time_capitalised_uhr() -> None:
    assert read_time("14 Uhr") == time(14, 0)


@pytest.mark.parametrize(("text", "want"), [("33", 33), ("33 pallets", 33), ("1.000", 1000), ("0", 0)])
def test_read_integer(text: str, want: int) -> None:
    assert read_integer(text) == want


@pytest.mark.parametrize("text", ["1,5", "3 x 4", "none"])
def test_read_integer_unreadable(text: str) -> None:
    with pytest.raises(Unreadable):
        read_integer(text)


@pytest.mark.parametrize(
    ("text", "want"),
    [("13,6", Decimal("13.6")), ("13.6 ldm", Decimal("13.6")), ("13.60", Decimal("13.6")), ("0.333", Decimal("0.33"))],
)
def test_read_decimal(text: str, want: Decimal) -> None:
    assert read_decimal(text) == want


def test_read_decimal_two_numbers_unreadable() -> None:
    with pytest.raises(Unreadable):
        read_decimal("2 x 3")


@pytest.mark.parametrize(
    ("key", "raw", "value", "reformatted"),
    [
        ("load_date", "2026-12-08", date(2026, 12, 8), False),
        ("load_date", "08.12.2026", date(2026, 12, 8), True),
        ("load_time", "08:30", time(8, 30), False),
        ("load_time", "8h30", time(8, 30), True),
        ("package_count", "33", 33, False),
        ("package_count", "33 coils", 33, True),
        ("gross_weight_kg", "24000", 24000, False),
        ("gross_weight_kg", "24 t", 24000, True),
        ("loading_meters", "13.6", Decimal("13.6"), False),
        ("loading_meters", "13,6", Decimal("13.6"), True),
        ("load_indicator", "FTL", "FTL", False),
        ("load_indicator", "ftl", "FTL", True),
        ("goods_description", "Steel coils", "Steel coils", False),
        ("goods_description", "Steel   coils\n", "Steel coils", True),
        ("customer_reference", "PO-1", "PO-1", False),
        ("customer_code", "ACME01", "ACME01", False),
    ],
)
def test_parse(profile, key: str, raw: str, value, reformatted: bool) -> None:
    parsed = parse(profile.field(key), raw, ref=REF)
    assert parsed.value == value
    assert parsed.reformatted is reformatted


@pytest.mark.parametrize("key", ["load_date", "load_time", "package_count", "load_indicator", "goods_description"])
def test_parse_blank_is_none(profile, key: str) -> None:
    assert parse(profile.field(key), "  ").value is None


def test_parse_enum_outside_list(profile) -> None:
    with pytest.raises(Unreadable):
        parse(profile.field("load_indicator"), "PARTIAL")


def test_parse_impossible_canonical_date_is_unreadable(profile) -> None:
    with pytest.raises(Unreadable):
        parse(profile.field("load_date"), "2026-02-31")


def test_parse_impossible_canonical_time_is_unreadable(profile) -> None:
    with pytest.raises(Unreadable):
        parse(profile.field("load_time"), "25:00")


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (None, ""),
        (date(2026, 12, 8), "2026-12-08"),
        (time(8, 5), "08:05"),
        (Decimal("13.60"), "13.6"),
        (Decimal(100), "100"),
        (Decimal("1E+1"), "10"),
        (24000, "24000"),
        ("ACME01", "ACME01"),
    ],
)
def test_canonical(value, text: str) -> None:
    assert canonical(value) == text


@pytest.mark.parametrize(
    ("key", "value"),
    [("load_date", date(2026, 12, 8)), ("load_time", time(8, 5)), ("loading_meters", Decimal("13.6")),
     ("package_count", 33), ("gross_weight_kg", 24000)],
)
def test_canonical_round_trip(profile, key: str, value) -> None:
    parsed = parse(profile.field(key), canonical(value))
    assert parsed.value == value
    assert parsed.reformatted is False


def test_read_surface(profile) -> None:
    assert read_surface(profile.field("gross_weight_kg"), "24.000 kg") == 24000
    assert read_surface(profile.field("load_date"), "on 08.12.2026", REF) == date(2026, 12, 8)
    assert read_surface(profile.field("gross_weight_kg"), "heavy") is None
    assert read_surface(profile.field("goods_description"), "coils") is None
    assert read_surface(profile.field("load_date"), "  ") is None
