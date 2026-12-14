from __future__ import annotations

import json
from datetime import date, time
from decimal import Decimal

from _support import LABEL, SUMMARY, field_answer, order_dict, raw_answer, raw_json, raw_orders

from sub_qperator.engine import read
from sub_qperator.engine.limits import MAX_OUTPUT_TOKENS, cost_usd
from sub_qperator.engine.prompt import build_messages
from sub_qperator.engine.shape import shape
from sub_qperator.types import Attachment


def _read(profile, desk, mail, raw):
    return shape(profile, desk, mail, raw, build_messages(profile, desk, mail), effort="low")


def _shape(profile, desk, mail, raw):
    # the one order of a one-order answer
    reading = _read(profile, desk, mail, raw)
    assert reading.error is None and len(reading.orders) == 1
    return reading.orders[0]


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
    assert ex.summary == LABEL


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


def test_a_quote_from_an_unread_file_is_a_note_not_counted(profile, desk, mail) -> None:
    files = [Attachment(filename="plan.pdf", content_type="application/pdf", size=1, sha256="a", to_model=True),
             Attachment(filename="plan.xlsx", content_type="application/vnd.ms-excel", size=1, sha256="b",
                        text="read here", to_model=True),
             Attachment(filename="logo.png", content_type="image/png", size=1, sha256="c")]
    with_pdf = mail.model_copy(update={"attachments": files})
    raw = raw_json(profile, goods_description=field_answer("Steel coils", "mail", "hot rolled coils"))
    plain = _shape(profile, desk, mail, raw)
    reading = shape(profile, desk, with_pdf, raw, build_messages(profile, desk, mail), effort="low")
    ex = reading.orders[0]
    [flag] = [f for f in ex.evidence["goods_description"].flags if f.code == "quote_in_file"]
    assert flag.level == "info" and "plan.pdf" in flag.message and "xlsx" not in flag.message
    assert "logo.png" not in flag.message and "quote_not_found" not in _codes(ex, "goods_description")
    assert ex.flag_count == plain.flag_count - 1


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
    reading = _read(profile, desk, mail, raw_answer('{"customer_code": "ACME01"}'))
    assert reading.orders == []
    assert reading.error.startswith("answer does not match the schema")
    assert reading.raw == '{"customer_code": "ACME01"}'


def test_old_single_order_shape_is_a_schema_error(profile, desk, mail) -> None:
    flat = order_dict(profile)
    flat["summary"] = flat.pop("label")
    reading = _read(profile, desk, mail, raw_answer(json.dumps(flat)))
    assert reading.orders == []
    assert reading.error.startswith("answer does not match the schema")


def test_not_json_gives_error(profile, desk, mail) -> None:
    reading = _read(profile, desk, mail, raw_answer("Sure! Here is the order"))
    assert reading.orders == []
    assert reading.error is not None


def test_raw_error_passes_through(profile, desk, mail) -> None:
    reading = _read(profile, desk, mail, raw_answer(None, error="HTTP 400: bad request"))
    assert reading.error == "HTTP 400: bad request"
    assert reading.orders == []


def test_no_content_without_error(profile, desk, mail) -> None:
    reading = _read(profile, desk, mail, raw_answer(None))
    assert reading.error == "no answer (finish_reason stop)"


def test_no_orders_gives_error(profile, desk, mail) -> None:
    raw = raw_answer(json.dumps({"summary": "A newsletter.", "orders": []}))
    reading = _read(profile, desk, mail, raw)
    assert reading.orders == []
    assert reading.summary == "A newsletter."
    assert reading.error == "the answer holds no order"
    [ex] = reading.extractions()
    assert ex.values == {} and ex.summary == "A newsletter." and ex.error == reading.error


def test_error_reading_gives_one_empty_extraction(profile, desk, mail) -> None:
    reading = _read(profile, desk, mail, raw_answer("not json"))
    [ex] = reading.extractions()
    assert ex.values == {} and ex.evidence == {}
    assert ex.error == reading.error
    assert ex.raw == "not json"
    assert ex.request == reading.request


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
    ex = _read(profile, desk, mail, raw)
    assert ex.usage.cost_usd == Decimal("0.02")
    assert ex.usage.reasoning_tokens == 5
    assert ex.request.effort == "low"
    assert ex.request.history_rows == 3
    assert ex.request.cache_key.startswith("cd-")


def _two_loads(profile):
    return raw_orders(
        profile,
        order_dict(profile, "Genk to Milan, 08.12",
                   load_date=field_answer("2026-12-08", "mail", "08.12.2026"),
                   gross_weight_kg=field_answer("24000", "mail", "24.000 kg")),
        order_dict(profile, "Genk to Milan, 10.12",
                   load_date=field_answer("2026-12-10", "history", past_orders=["O-100"]),
                   gross_weight_kg=field_answer("heavy", "mail", "steel coils")),
    )


def test_two_orders_shaped_in_order_with_their_own_flags(profile, desk, mail) -> None:
    reading = _read(profile, desk, mail, _two_loads(profile))
    assert reading.error is None
    assert reading.summary == SUMMARY
    first, second = reading.orders
    assert [first.summary, second.summary] == ["Genk to Milan, 08.12", "Genk to Milan, 10.12"]
    assert first.values["load_date"] == "2026-12-08"
    assert first.values["gross_weight_kg"] == 24000
    assert _codes(first, "load_date") == [] and _codes(first, "gross_weight_kg") == []
    assert second.values["load_date"] is None
    assert "mail_only_from_history" in _codes(second, "load_date")
    assert second.values["gross_weight_kg"] is None
    assert "bad_format" in _codes(second, "gross_weight_kg")


def test_extractions_carry_the_call_and_their_place(profile, desk, mail) -> None:
    raw = _two_loads(profile)
    raw.usage = {"prompt_tokens": 1000, "completion_tokens": 10}
    reading = _read(profile, desk, mail, raw)
    exs = reading.extractions()
    assert [(e.order_index, e.order_count) for e in exs] == [(0, 2), (1, 2)]
    assert [e.summary for e in exs] == ["Genk to Milan, 08.12", "Genk to Milan, 10.12"]
    for e in exs:
        assert e.request == reading.request and e.usage == reading.usage
        assert e.usage.prompt_tokens == 1000
        assert e.raw == reading.raw and e.error is None
    assert reading.orders[1].order_index == 0  # the reading's own orders are left as they are


class _FakeClient:
    def __init__(self, raw) -> None:
        self.raw, self.calls = raw, []

    def complete(self, messages, **kw):
        self.calls.append(kw)
        return self.raw


def test_read_returns_reading_raw_and_request(profile, desk, mail) -> None:
    client = _FakeClient(_two_loads(profile))
    reading, raw, request = read(profile, desk, mail, client, effort="low")
    assert len(reading.orders) == 2 and raw is client.raw
    assert reading.request.cache_key == request.cache_key
    [kw] = client.calls
    assert kw["max_tokens"] == MAX_OUTPUT_TOKENS
    assert kw["response_format"]["json_schema"]["name"] == "orders"
