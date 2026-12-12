from __future__ import annotations

from datetime import date, time
from decimal import Decimal

from _support import field_answer, raw_answer, raw_json

from contextdesk.engine.prompt import build_messages
from contextdesk.engine.shape import cost_usd, shape


def _shape(profile, desk, mail, raw):
    return shape(profile, desk, mail, raw, build_messages(profile, desk, mail), effort="low")


def _codes(extraction, key: str) -> list[str]:
    return [f.code for f in extraction.evidence[key].flags]


def test_typed_values(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_json(
        profile,
        load_date=field_answer("2026-12-08", "mail", "08.12.2026"),
        load_time=field_answer("08:00", "mail", "from 08:00"),
        gross_weight_kg=field_answer("24000", "mail", "24.000 kg"),
        package_count=field_answer("33", "mail", "33 coils"),
        loading_meters=field_answer("13.6", "history", past_orders=["O-100"]),
    ))
    assert ex.error is None
    assert ex.values["load_date"] == "2026-12-08"
    assert ex.values["load_time"] == "08:00"
    assert ex.values["gross_weight_kg"] == 24000
    assert ex.values["package_count"] == 33
    typed = ex.typed(profile)
    assert typed.load_date == date(2026, 12, 8)
    assert typed.load_time == time(8, 0)
    assert typed.loading_meters == Decimal("13.6")
    assert _codes(ex, "load_date") == []
    assert _codes(ex, "gross_weight_kg") == []
    assert ex.summary == "Steel coils Genk to Milan."


def test_quote_span_points_into_the_mail(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_json(profile, gross_weight_kg=field_answer("24000", "mail", "24.000 KG")))
    start, end = ex.evidence["gross_weight_kg"].quote_span
    assert mail.text()[start:end] == "24.000 kg"


def test_reformatted_value_is_info(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_json(profile, gross_weight_kg=field_answer("24 t", "mail", "24.000 kg")))
    assert ex.values["gross_weight_kg"] == 24000
    assert _codes(ex, "gross_weight_kg") == ["reformatted"]
    assert all(f.level == "info" for f in ex.evidence["gross_weight_kg"].flags)


def test_code_rewritten_to_directory_spelling(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_json(profile, customer_code=field_answer("acme01", "directory", "jan@acme.be")))
    assert ex.values["customer_code"] == "ACME01"
    assert _codes(ex, "customer_code") == []


def test_unknown_code_kept_and_flagged(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_json(profile, load_site_code=field_answer("GENK99", "directory", "Genk plant")))
    assert ex.values["load_site_code"] == "GENK99"
    assert "unknown_code" in _codes(ex, "load_site_code")


def test_mail_only_date_from_history_is_dropped(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_json(profile, load_date=field_answer("2026-12-08", "history", past_orders=["O-100"])))
    assert ex.values["load_date"] is None
    assert "mail_only_from_history" in _codes(ex, "load_date")
    assert "required_empty" in _codes(ex, "load_date")
    assert ex.evidence["load_date"].raw == "2026-12-08"


def test_quote_not_found(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_json(profile, goods_description=field_answer("Steel coils", "mail", "hot rolled coils")))
    assert "quote_not_found" in _codes(ex, "goods_description")
    assert ex.evidence["goods_description"].quote_span is None


def test_quote_disagrees(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_json(profile, gross_weight_kg=field_answer("23000", "mail", "24.000 kg")))
    assert ex.values["gross_weight_kg"] == 23000
    assert "quote_disagrees" in _codes(ex, "gross_weight_kg")


def test_quote_missing(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_json(profile, goods_description=field_answer("Steel coils", "mail")))
    assert "quote_missing" in _codes(ex, "goods_description")


def test_history_without_cited_order(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_json(profile, office_code=field_answer("GNK", "history")))
    assert "no_evidence" in _codes(ex, "office_code")


def test_history_citing_unknown_order(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_json(profile, office_code=field_answer("GNK", "history", past_orders=["O-100", "NOPE"])))
    assert "unknown_order" in _codes(ex, "office_code")
    assert "orders_disagree" not in _codes(ex, "office_code")


def test_history_cited_orders_disagree(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_json(profile, office_code=field_answer("MIL", "history", past_orders=["O-100"])))
    assert "orders_disagree" in _codes(ex, "office_code")


def test_history_cited_order_agrees(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_json(profile, office_code=field_answer("GNK", "history", past_orders=["O-100", "O-101"])))
    assert _codes(ex, "office_code") == []


def test_reference_by_customer_rule_is_not_flagged(profile, desk, mail) -> None:
    # O-100's load reference is its own customer reference; this order follows that rule with another shape.
    ex = _shape(profile, desk, mail, raw_json(
        profile,
        customer_reference=field_answer("4500012345", "mail", "PO: 4500012345"),
        load_reference=field_answer("4500012345", "history", past_orders=["O-100"]),
    ))
    assert _codes(ex, "load_reference") == []


def test_reference_following_no_rule_is_flagged(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_json(
        profile,
        customer_reference=field_answer("4500012345", "mail", "PO: 4500012345"),
        load_reference=field_answer("LR77", "history", past_orders=["O-100"]),
    ))
    assert "orders_disagree" in _codes(ex, "load_reference")


def test_out_of_range(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_json(profile, package_count=field_answer("1000", "mail", "33 coils")))
    assert ex.values["package_count"] == 1000
    assert "out_of_range" in _codes(ex, "package_count")


def test_enum_outside_list_not_allowed(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_json(profile, load_indicator=field_answer("PARTIAL", "history", past_orders=["O-100"])))
    assert ex.values["load_indicator"] is None
    assert "not_allowed" in _codes(ex, "load_indicator")


def test_bad_format(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_json(profile, gross_weight_kg=field_answer("heavy", "mail", "steel coils")))
    assert ex.values["gross_weight_kg"] is None
    assert "bad_format" in _codes(ex, "gross_weight_kg")


def test_required_empty(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_json(profile))
    assert "required_empty" in _codes(ex, "goods_description")
    assert "required_empty" not in _codes(ex, "load_time")
    assert ex.flag_count == 14


def test_value_with_source_empty(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_json(profile, load_time=field_answer("08:00", "empty")))
    assert "no_source" in _codes(ex, "load_time")


def test_unparsable_answer_gives_error(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_answer('{"customer_code": "ACME01"}'))
    assert ex.values == {} and ex.evidence == {}
    assert ex.error.startswith("answer does not match the schema")
    assert ex.raw == '{"customer_code": "ACME01"}'


def test_not_json_gives_error(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_answer("Sure! Here is the order"))
    assert ex.values == {}
    assert ex.error is not None


def test_raw_error_passes_through(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_answer(None, error="HTTP 400: bad request"))
    assert ex.error == "HTTP 400: bad request"
    assert ex.values == {}


def test_no_content_without_error(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_answer(None))
    assert ex.error == "no answer (finish_reason stop)"


def test_impossible_date_is_flagged_not_raised(profile, desk, mail) -> None:
    ex = _shape(profile, desk, mail, raw_json(profile, unload_date=field_answer("2026-02-31", "mail", "10.12.2026")))
    assert "bad_format" in _codes(ex, "unload_date")


def test_cost_at_list_price() -> None:
    usage = {"prompt_tokens": 1_000_000, "cached_tokens": 400_000, "completion_tokens": 100_000}
    assert cost_usd(usage) == Decimal("0.114000")


def test_cost_caps_cached_at_prompt() -> None:
    assert cost_usd({"prompt_tokens": 1000, "cached_tokens": 5000}) == Decimal("0.000010")
    assert cost_usd({}) == Decimal(0)


def test_usage_and_meta_recorded(profile, desk, mail) -> None:
    raw = raw_answer(raw_json(profile).content, usage={"prompt_tokens": 2_000_000, "cached_tokens": 2_000_000,
                                                        "completion_tokens": 0, "reasoning_tokens": 5})
    ex = _shape(profile, desk, mail, raw)
    assert ex.usage.cost_usd == Decimal("0.02")
    assert ex.usage.reasoning_tokens == 5
    assert ex.request.effort == "low"
    assert ex.request.history_rows == 3
    assert ex.request.cache_key.startswith("cd-")
