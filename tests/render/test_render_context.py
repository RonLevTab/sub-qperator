"""build_context: what every output reads, gathered once."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from pydantic import ValidationError

from sub_qperator.render import build_context


def test_typed_values_canonical_strings_and_roles(context):
    assert context["order"]["load_date"] == date(2026, 12, 14)
    assert context["values"]["load_date"] == "2026-12-14"
    assert context["values"]["load_time"] == "08:30"
    assert context["values"]["gross_weight_kg"] == "4800"
    assert context["values"]["unload_time"] == ""
    assert context["by_role"]["pickup.date"] == date(2026, 12, 14)
    assert context["by_role"]["goods.gross_weight_kg"] == 4800
    assert context["roles"]["delivery.site"] == "unload_site_code"
    assert context["order_no"] == "CD-000123"
    assert context["profile"] == {"name": "road-freight", "version": 1}
    assert list(context["order"]) == list(context["values"])


def test_master_is_the_directory_record_under_the_fill_names(context):
    assert context["master"]["invoice_party_code"] == {
        "name": "Acme Group Holding GmbH",
        "street": "Hohenzollernring 1",
        "postcode": "50672",
        "city": "Köln",
        "country": "DE",
    }
    # office and department are codes without a fill
    assert set(context["master"]) == {"customer_code", "invoice_party_code", "load_site_code", "unload_site_code"}


def test_a_missing_record_is_an_empty_dict_and_the_code_case_is_forgiven(make_context, order):
    context = make_context({**order, "load_site_code": "S-NOWHERE", "unload_site_code": "s-cgn-07"})
    assert context["master"]["load_site_code"] == {}
    assert context["master"]["unload_site_code"]["city"] == "Köln"


def test_fields_carry_the_evidence_the_role_and_the_fill(context):
    fields = context["fields"]
    assert fields["office_code"]["source"] == "history"
    assert fields["office_code"]["past_orders"] == ["CD-000101", "CD-000099"]
    assert fields["load_date"]["quote"] == "loading Mon 14.12."
    assert fields["load_time"] == {
        "label": "Load from",
        "group": "Load",
        "type": "time",
        "role": "pickup.time",
        "fill": [],
        "source": None,
        "quote": "",
        "past_orders": [],
    }
    assert fields["customer_code"]["fill"] == ["name", "street", "postcode", "city", "country"]


def test_extra_lists_the_fields_without_a_role(make_context, roleless_profile, order, context):
    assert context["extra"] == []
    extended = make_context({**order, "incoterm": "DAP"}, on=roleless_profile)
    assert extended["extra"] == [("incoterm", "Incoterm", "DAP"), ("driver_note", "Driver note", "")]


def test_the_json_form_and_a_typed_model_give_the_same_order(profile, make_context, context):
    model = profile.order_model().model_validate(context["order"])
    assert make_context(model.model_dump(mode="json"))["order"] == context["order"]
    assert make_context(model)["order"] == context["order"]


def test_mail_and_the_defaults(profile, order, context):
    assert context["mail"] == {
        "sender": "Planning <planning@acme-coatings.example>",
        "subject": "Transport order PO+4711",
        "received_at": datetime(2026, 12, 11, 16, 5, tzinfo=UTC),
        "message_id": "<order-4711@acme-coatings.example>",
    }
    bare = build_context(profile, order, directories={}, order_no="CD-1")
    assert bare["mail"] is None
    assert bare["now"].utcoffset() == timedelta(0)
    assert bare["master"]["customer_code"] == {}
    assert all(f["source"] is None for f in bare["fields"].values())


def test_refuses_a_naive_moment_an_empty_number_and_unknown_keys(profile, order):
    with pytest.raises(ValueError, match="time zone"):
        build_context(profile, order, directories={}, order_no="CD-1", now=datetime(2026, 12, 12, 9, 30))
    with pytest.raises(ValueError, match="number"):
        build_context(profile, order, directories={}, order_no="")
    with pytest.raises(ValidationError):
        build_context(profile, {**order, "not_a_field": "x"}, directories={}, order_no="CD-1")
