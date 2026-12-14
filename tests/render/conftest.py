"""A made-up order on the road-freight profile, with its directories, for the renderer tests.

Every company is invented and writes from an .example domain. The order is LTL with no loading
metres, and its values carry what file formats must escape: & < > " ' , + : ? and a city with an
umlaut.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Any

import pytest

from sub_qperator.profile import load_profile
from sub_qperator.render import Context, build_context
from sub_qperator.types import Evidence, Mail, Profile

ROOT = Path(__file__).resolve().parents[2]

DIRECTORIES: dict[str, list[dict[str, Any]]] = {
    "customers": [
        {"code": "ACME01", "name": 'Acme Coatings & Sons "Benelux" Distribution N.V.', "street": "Havenlaan 12",
         "postcode": "2030", "city": "Antwerpen", "country": "BE", "email_domain": "acme-coatings.example"},
        {"code": "ACMEHQ", "name": "Acme Group Holding GmbH", "street": "Hohenzollernring 1", "postcode": "50672",
         "city": "Köln", "country": "DE", "email_domain": "acme-group.example"},
    ],
    "sites": [
        {"code": "S-ANR-01", "name": "Acme Warehouse Antwerp", "street": "Kaai 730", "postcode": "2030",
         "city": "Antwerpen", "country": "BE", "active": "true"},
        {"code": "S-CGN-07", "name": "Lager Süd <Tor 3>", "street": "Industriestraße 12", "postcode": "50829",
         "city": "Köln", "country": "DE", "active": "true"},
    ],
    "offices": [{"code": "ANR", "name": "Antwerp"}],
    "departments": [{"code": "ROAD-EXP", "name": "Road export"}],
}  # fmt: skip

ORDER: dict[str, Any] = {
    "customer_code": "ACME01",
    "invoice_party_code": "ACMEHQ",
    "customer_reference": "PO+4711:A?B'C",
    "office_code": "ANR",
    "department_code": "ROAD-EXP",
    "load_indicator": "LTL",
    "equipment_type": "13.6 TAUTLINER",
    "load_site_code": "S-ANR-01",
    "load_date": date(2026, 12, 14),
    "load_time": time(8, 30),
    "load_reference": "LOAD 77/12",
    "unload_site_code": "S-CGN-07",
    "unload_date": date(2026, 12, 16),
    "unload_time": None,
    "unload_reference": None,
    "goods_description": 'Paint & primer <grade A>, "Rapid" drums, it\'s 5+1: mixed lot',
    "product_group": "CHEMICALS",
    "package_type": "DRUM",
    "package_count": 24,
    "gross_weight_kg": 4800,
    "loading_meters": None,
}

EVIDENCE = {
    "customer_code": Evidence(source="directory", raw="ACME01", quote="Acme Coatings"),
    "load_date": Evidence(source="mail", raw="14.12.2026", quote="loading Mon 14.12."),
    "office_code": Evidence(source="history", raw="ANR", past_orders=["CD-000101", "CD-000099"]),
}

MAIL = Mail(
    id="m-4711",
    message_id="<order-4711@acme-coatings.example>",
    sender="Planning <planning@acme-coatings.example>",
    subject="Transport order PO+4711",
    received_at=datetime(2026, 12, 11, 16, 5, tzinfo=UTC),
    body="Please collect 24 drums on Mon 14.12. at 08:30.",
)

NOW = datetime(2026, 12, 12, 9, 30, tzinfo=UTC)


@pytest.fixture
def templates() -> Path:
    return ROOT / "templates"


@pytest.fixture
def profile() -> Profile:
    return load_profile(ROOT / "profiles" / "road-freight.yaml")


@pytest.fixture
def roleless_profile(profile: Profile) -> Profile:
    """The road-freight profile with two fields that have no role."""
    data = profile.model_dump()
    data["fields"] += [
        {"key": "incoterm", "label": "Incoterm", "type": "enum", "values": ["EXW", "FCA", "DAP", "DDP"]},
        {"key": "driver_note", "label": "Driver note", "type": "text"},
    ]
    return Profile.model_validate(data)


@pytest.fixture
def order() -> dict[str, Any]:
    return dict(ORDER)


@pytest.fixture
def make_context(profile: Profile) -> Callable[..., Context]:
    """A context for these values (the sample order by default), on this profile (road-freight by default)."""

    def make(values: Any = None, *, on: Profile | None = None, **settings: Any) -> Context:
        settings = {"directories": DIRECTORIES, "order_no": "CD-000123", "mail": MAIL, "evidence": EVIDENCE,
                    "now": NOW, **settings}  # fmt: skip
        return build_context(on or profile, ORDER if values is None else values, **settings)

    return make


@pytest.fixture
def context(make_context: Callable[..., Context]) -> Context:
    return make_context()
