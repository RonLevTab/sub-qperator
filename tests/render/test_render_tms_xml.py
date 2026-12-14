"""The generic transport order XML."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from decimal import Decimal

import pytest

from sub_qperator.render import build_context, render
from sub_qperator.types import OutputDef, Profile

NS = "{urn:sub-qperator:transport-order:1}"


def xml_of(context, templates, **options):
    file = render(OutputDef(name="xml", kind="tms_xml", options=options), context, templates_dir=templates)
    return file, ET.fromstring(file.content.encode("utf-8"))


def assert_nothing_empty(file, root):
    """Every element holds text, children or attributes, and no line of the file is blank."""
    for element in root.iter():
        assert (element.text or "").strip() or len(element) or element.attrib, element.tag
    assert all(line.strip() for line in file.content.splitlines())


def test_parses_with_its_namespace_and_version(context, templates):
    file, root = xml_of(context, templates)
    assert (file.filename, file.media_type) == ("CD-000123.xml", "application/xml")
    assert file.content.startswith('<?xml version="1.0" encoding="UTF-8"?>\n<TransportOrder ')
    assert root.tag == f"{NS}TransportOrder" and root.get("schemaVersion") == "1"


def test_no_element_is_empty(context, templates):
    assert_nothing_empty(*xml_of(context, templates, provenance="true"))


@pytest.mark.parametrize(
    "values",
    [
        {},
        {"unload_site_code": "S-NOWHERE", "load_date": "2026-12-14", "gross_weight_kg": 900},
        {"customer_code": "ACME01", "load_reference": "L1", "unload_time": "07:00", "loading_meters": "4.8"},
    ],
)
def test_a_sparse_order_leaves_nothing_empty(make_context, templates, values):
    file, root = xml_of(make_context(values), templates, provenance="true")
    assert_nothing_empty(file, root)
    assert [e.tag.removeprefix(NS) for e in root.find(f"{NS}Header")][:2] == ["OrderNumber", "CreatedAt"]


def test_values_by_role_and_parties_from_the_directory(context, order, templates):
    _, root = xml_of(context, templates)
    header = root.find(f"{NS}Header")
    assert header.findtext(f"{NS}OrderNumber") == "CD-000123"
    assert header.findtext(f"{NS}CreatedAt") == "2026-12-12T09:30:00+00:00"
    assert header.findtext(f"{NS}CustomerReference") == "PO+4711:A?B'C"
    assert header.find(f"{NS}Office").attrib == {"code": "ANR"}
    assert header.find(f"{NS}Department").attrib == {"code": "ROAD-EXP"}
    assert [header.findtext(f"{NS}{tag}") for tag in ("LoadIndicator", "Equipment", "TransportMode")] == [
        "LTL", "13.6 TAUTLINER", "ROAD"
    ]  # fmt: skip
    customer = root.find(f"{NS}Customer")
    assert customer.get("code") == "ACME01"
    assert customer.findtext(f"{NS}Name") == 'Acme Coatings & Sons "Benelux" Distribution N.V.'
    assert [e.tag.removeprefix(NS) for e in customer.find(f"{NS}Address")] == [
        "Street",
        "PostalCode",
        "City",
        "CountryCode",
    ]
    assert root.find(f"{NS}InvoiceParty").findtext(f"{NS}Address/{NS}City") == "Köln"
    pickup, delivery = root.findall(f"{NS}Stops/{NS}Stop")
    assert pickup.attrib == {"sequence": "1", "type": "PICKUP"}
    assert pickup.find(f"{NS}Location").get("code") == "S-ANR-01"
    assert [pickup.findtext(f"{NS}{tag}") for tag in ("Date", "Time", "Reference")] == [
        "2026-12-14",
        "08:30",
        "LOAD 77/12",
    ]
    assert delivery.attrib == {"sequence": "2", "type": "DELIVERY"}
    assert delivery.findtext(f"{NS}Location/{NS}Name") == "Lager Süd <Tor 3>"
    assert delivery.findtext(f"{NS}Date") == "2026-12-16"
    assert delivery.find(f"{NS}Time") is None and delivery.find(f"{NS}Reference") is None
    item = root.find(f"{NS}Goods/{NS}Item")
    assert item.get("line") == "1"
    assert item.findtext(f"{NS}Description") == order["goods_description"]
    assert item.findtext(f"{NS}PackageCount") == "24"
    weight = item.find(f"{NS}GrossWeight")
    assert (weight.text, weight.attrib) == ("4800", {"unit": "KGM"})
    assert item.find(f"{NS}LoadingMeters") is None  # LTL, no loading metres
    assert root.find(f"{NS}Extra") is None and root.find(f"{NS}Provenance") is None


def test_values_are_escaped(context, templates):
    file, _ = xml_of(context, templates)
    assert "Paint &amp; primer &lt;grade A&gt;, &#34;Rapid&#34; drums, it&#39;s 5+1: mixed lot" in file.content
    assert "<grade" not in file.content and "<Tor" not in file.content


def test_loading_metres_when_there_are_some(make_context, order, templates):
    _, root = xml_of(make_context({**order, "load_indicator": "FTL", "loading_meters": Decimal("13.6")}), templates)
    metres = root.find(f"{NS}Goods/{NS}Item/{NS}LoadingMeters")
    assert (metres.text, metres.attrib) == ("13.6", {"unit": "MTR"})


def test_extra_holds_the_fields_without_a_role(make_context, roleless_profile, order, templates):
    _, root = xml_of(make_context({**order, "incoterm": "DAP", "driver_note": None}, on=roleless_profile), templates)
    assert [(v.get("key"), v.text) for v in root.findall(f"{NS}Extra/{NS}Value")] == [("incoterm", "DAP")]


def test_provenance_on_request(context, templates):
    _, root = xml_of(context, templates, provenance="true")
    fields = {f.get("key"): f for f in root.findall(f"{NS}Provenance/{NS}Field")}
    assert list(fields) == ["customer_code", "office_code", "load_date"]
    assert fields["office_code"].attrib == {
        "key": "office_code",
        "source": "history",
        "pastOrders": "CD-000101 CD-000099",
    }
    assert fields["load_date"].text == "loading Mon 14.12." and "pastOrders" not in fields["load_date"].attrib


def test_a_party_without_its_record_keeps_its_code(make_context, order, templates):
    _, root = xml_of(make_context({**order, "unload_site_code": "S-NOWHERE", "invoice_party_code": None}), templates)
    location = root.find(f"{NS}Stops/{NS}Stop[@type='DELIVERY']/{NS}Location")
    assert location.attrib == {"code": "S-NOWHERE"} and len(location) == 0
    assert root.find(f"{NS}InvoiceParty") is None


def test_a_profile_with_other_keys_maps_by_role(templates):
    profile = Profile.model_validate(
        {
            "name": "mini",
            "tables": [],
            "fields": [
                {"key": "ref_client", "label": "Ref", "type": "reference", "role": "customer_reference"},
                {"key": "pick_day", "label": "Pick-up", "type": "date", "role": "pickup.date"},
                {"key": "kilos", "label": "Kilos", "type": "weight", "role": "goods.gross_weight_kg"},
                {"key": "note", "label": "Note", "type": "text"},
            ],
        }
    )
    values = {"ref_client": "R & 1", "pick_day": "2027-01-04", "kilos": 1200, "note": "fragile"}
    _, root = xml_of(build_context(profile, values, directories={}, order_no="X-1"), templates)
    assert root.findtext(f"{NS}Header/{NS}CustomerReference") == "R & 1"
    stops = root.findall(f"{NS}Stops/{NS}Stop")
    assert len(stops) == 1 and stops[0].findtext(f"{NS}Date") == "2027-01-04"
    assert root.findtext(f"{NS}Goods/{NS}Item/{NS}GrossWeight") == "1200"
    assert root.find(f"{NS}Customer") is None
    assert [(v.get("key"), v.text) for v in root.findall(f"{NS}Extra/{NS}Value")] == [("note", "fragile")]


def test_characters_xml_cannot_carry_are_dropped(make_context, order, templates):
    _, root = xml_of(make_context({**order, "load_reference": "LOAD\x01 77\x0b/12"}), templates)
    assert root.findtext(f"{NS}Stops/{NS}Stop/{NS}Reference") == "LOAD 77/12"
