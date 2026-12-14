from __future__ import annotations

from datetime import date
from decimal import Decimal

from _support import field_answer

from sub_qperator.engine.checks import Basis, cited, known_code, mail_only, parsed, quote, required, value_flags
from sub_qperator.types import FieldAnswer

CODES = {"sites": {"genk01": "GENK01"}}


def _answer(**kw) -> FieldAnswer:
    return FieldAnswer.model_validate(field_answer(**kw))


def test_a_code_comes_back_in_its_directorys_spelling(profile) -> None:
    site = profile.field("load_site_code")
    assert known_code(site, "genk01", CODES) == ("GENK01", None)
    value, flag = known_code(site, "NOPE", CODES)
    assert value == "NOPE" and flag.code == "unknown_code" and flag.message == "NOPE is not a code in sites."
    assert known_code(profile.field("goods_description"), "genk01", CODES) == ("genk01", None)


def test_value_flags_are_the_range_and_the_length(profile) -> None:
    _, [flag] = value_flags(profile.field("package_count"), 1000, CODES)
    assert (flag.code, flag.message) == ("out_of_range", "1000 is outside 1 to 999.")
    _, [flag] = value_flags(profile.field("customer_reference"), "x" * 51, CODES)
    assert (flag.code, flag.message) == ("too_long", "Longer than 50 characters.")
    assert value_flags(profile.field("package_count"), None, CODES) == (None, [])


def test_required_flags_only_an_empty_mandatory_field(profile) -> None:
    assert required(profile.field("goods_description"), None).code == "required_empty"
    assert required(profile.field("goods_description"), "PASTA") is None
    assert required(profile.field("load_time"), None) is None


def test_parsed_says_a_near_form_and_flags_what_is_not_the_type(profile) -> None:
    weight = profile.field("gross_weight_kg")
    value, flag = parsed(weight, "24 t", date(2026, 12, 1))
    assert value == 24000 and (flag.code, flag.level) == ("reformatted", "info")
    assert parsed(weight, "heavy", date(2026, 12, 1))[1].code == "bad_format"
    assert parsed(profile.field("load_indicator"), "PARTIAL", date(2026, 12, 1))[1].code == "not_allowed"
    assert parsed(weight, "  ", date(2026, 12, 1)) == (None, None)


def test_a_mail_only_value_from_the_history_is_dropped(profile) -> None:
    day = profile.field("load_date")
    value, flag = mail_only(day, _answer(value="2026-12-08", source="history"), date(2026, 12, 8))
    assert value is None and flag.code == "mail_only_from_history"
    assert mail_only(day, _answer(value="2026-12-08", source="mail"), date(2026, 12, 8)) == (date(2026, 12, 8), None)


def test_quote_flags(profile) -> None:
    weight, day = profile.field("gross_weight_kg"), date(2026, 12, 1)
    assert quote(weight, _answer(value="24000", source="mail"), 24000, None, day).code == "quote_missing"
    assert quote(weight, _answer(source="mail", quote="x"), None, None, day).code == "quote_not_found"
    disagrees = quote(weight, _answer(value="23000", source="mail", quote="24.000 kg"), 23000, (0, 9), day)
    assert disagrees.message == "The mail says 24000; the value is 23000."
    assert quote(weight, _answer(value="24000", source="mail", quote="24.000 kg"), 24000, (0, 9), day) is None


def test_a_quote_not_in_the_text_is_a_note_when_a_file_went_unread(profile) -> None:
    weight, day = profile.field("gross_weight_kg"), date(2026, 12, 1)
    for source in ("mail", "directory"):
        flag = quote(weight, _answer(source=source, quote="x"), None, None, day, ("plan.pdf", "scan.png"))
        assert (flag.code, flag.level) == ("quote_in_file", "info")
        assert "plan.pdf, scan.png" in flag.message
    assert quote(weight, _answer(source="mail", quote="x"), None, None, day, ()).code == "quote_not_found"
    assert quote(weight, _answer(source="history", quote="x"), None, None, day, ("plan.pdf",)) is None
    assert quote(weight, _answer(source="history", quote="x"), None, None, day) is None


def test_cited_orders(profile) -> None:
    basis = Basis(mail_text="", mail_date=date(2026, 12, 1), codes={}, orders={"O-1": {"office_code": "GNK"}})
    office = profile.field("office_code")
    assert cited(office, _answer(value="GNK", source="history"), "GNK", basis).code == "no_evidence"
    assert cited(office, _answer(source="history", past_orders=["O-9"]), "GNK", basis).code == "unknown_order"
    assert cited(office, _answer(source="history", past_orders=["O-1"]), "MIL", basis).code == "orders_disagree"
    assert cited(office, _answer(source="history", past_orders=["O-1"]), "gnk", basis) is None
    assert cited(office, _answer(source="mail"), Decimal(1), basis) is None
