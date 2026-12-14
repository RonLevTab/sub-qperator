from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from sub_qperator.engine.client import RawAnswer
from sub_qperator.profile import load_profile
from sub_qperator.types import Desk, Mail, Profile

ROOT = Path(__file__).resolve().parents[2]

MAIL_BODY = (
    "Dear desk,\n"
    "Please collect 24.000 kg steel coils at our Genk plant on 08.12.2026 from 08:00.\n"
    "Our PO: 4500012345\n"
    "Deliver to Milan on 10.12.2026.\n"
    "33 coils."
)


@pytest.fixture(scope="session")
def profile() -> Profile:
    return load_profile(ROOT / "profiles" / "road-freight.yaml")


def history_row(order_no: str, day: date, customer: str, **values: Any) -> dict[str, Any]:
    return {"order_no": order_no, "order_date": day, "customer_code": customer, **values}


@pytest.fixture
def desk() -> Desk:
    history = [
        history_row(
            "O-100", date(2026, 11, 2), "ACME01",
            office_code="GNK", department_code="ROAD", load_indicator="FTL",
            customer_reference="PO-1234", load_reference="PO-1234", gross_weight_kg=24000,
        ),
        history_row(
            "O-101", date(2026, 11, 9), "ACME01",
            office_code="GNK", department_code="ROAD", load_indicator="FTL",
            customer_reference="PO-1301", load_reference="PO-1301", gross_weight_kg=24000,
        ),
        history_row("O-050", date(2026, 10, 1), "BETA02", office_code="MIL", department_code="BULK"),
    ]
    directories = {
        "customers": [
            {"code": "ACME01", "name": "Acme Steel", "email_domain": "acme.be"},
            {"code": "BETA02", "name": "Beta Foods", "email_domain": "beta.it"},
        ],
        "sites": [{"code": "GENK01", "name": "Acme Genk"}, {"code": "MILAN02", "name": "Milan hub"}],
        "offices": [{"code": "GNK", "name": "Genk"}, {"code": "MIL", "name": "Milan"}],
        "departments": [{"code": "ROAD", "name": "Road"}, {"code": "BULK", "name": "Bulk"}],
    }
    return Desk(history=history, directories=directories)


def make_mail(body: str = MAIL_BODY, **kw: Any) -> Mail:
    data: dict[str, Any] = {
        "id": "m1",
        "sender": "Jan Peeters <jan@acme.be>",
        "to": ["orders@desk.example"],
        "subject": "Transport order",
        "received_at": datetime(2026, 12, 1, 9, 0, tzinfo=UTC),
        "body": body,
    }
    data.update(kw)
    return Mail(**data)


@pytest.fixture
def mail() -> Mail:
    return make_mail()


def field_answer(value: str = "", source: str = "empty", quote: str = "", past_orders: list[str] | None = None, note: str = "") -> dict[str, Any]:
    return {"value": value, "source": source, "quote": quote, "past_orders": past_orders or [], "note": note}


SUMMARY = "Steel coils Genk to Milan."
LABEL = "Genk to Milan, 08.12.2026"


def order_dict(profile: Profile, label: str = LABEL, **fields: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {k: field_answer() for k in profile.keys}
    out.update(fields)
    out["label"] = label
    return out


def answer_dict(profile: Profile, *orders: dict[str, Any], summary: str = SUMMARY, loads: int | None = None,
                **fields: dict[str, Any]) -> dict[str, Any]:
    """The wire answer; with no orders given, one order built from ``fields``. ``loads`` defaults to the order count."""
    listed = list(orders) if orders else [order_dict(profile, **fields)]
    return {"summary": summary, "loads": len(listed) if loads is None else loads, "orders": listed}


def raw_answer(content: str | None, *, usage: dict[str, int] | None = None, error: str | None = None) -> RawAnswer:
    return RawAnswer(
        content=content, reasoning=None, finish_reason="stop", usage=usage or {},
        latency_ms=12, attempts=1, model="subq-savant-1.4", error=error,
    )


def raw_json(profile: Profile, **fields: dict[str, Any]) -> RawAnswer:
    return raw_answer(json.dumps(answer_dict(profile, **fields)))


def raw_orders(profile: Profile, *orders: dict[str, Any], summary: str = SUMMARY) -> RawAnswer:
    return raw_answer(json.dumps(answer_dict(profile, *orders, summary=summary)))
