"""What an operator adds by hand: a document on its own, a pasted text, an order typed into the form."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from appkit import PASTED, FakeClassifier, FakeClient, eml, text_of
from fastapi.testclient import TestClient

from sub_qperator.app.container import Services
from sub_qperator.app.services.ingest import typed_text
from sub_qperator.app.shared.errors import Invalid
from sub_qperator.types import Profile

PDF = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n"
CSV = b"order,load_date,weight_kg\nPO-77,08.12.2026,24000\n"


def upload(api: TestClient, name: str, data: bytes) -> dict:
    answer = api.post("/api/mails", files={"file": (name, data)})
    assert answer.status_code == 200, answer.text
    return answer.json()


def detail(api: TestClient, order_id: int) -> dict:
    return api.get(f"/api/orders/{order_id}").json()


def test_a_pdf_on_its_own_becomes_one_order_savant_reads(api: TestClient, services: Services, fake: FakeClient):
    created = upload(api, "order.pdf", PDF)
    stored = services.ingest.mails.get(created["mail_id"])
    assert stored.mail.connector == "document" and stored.ref == "order.pdf"
    mail = detail(api, created["order_id"])["mail"]
    assert mail["subject"] == "order.pdf"
    assert [(a["filename"], a["to_model"]) for a in mail["attachments"]] == [("order.pdf", True)]
    services.worker.drain()
    parts = fake.calls[-1].messages[-1]["content"]
    assert any(p.get("type") == "file" and p["filename"] == "order.pdf" for p in parts)

    again = upload(api, "order.pdf", PDF)
    assert again["duplicate"] is True and again["order_id"] == created["order_id"]


def test_a_csv_on_its_own_is_read_as_text(api: TestClient):
    created = upload(api, "plan.csv", CSV)
    mail = detail(api, created["order_id"])["mail"]
    assert [(a["filename"], a["to_model"]) for a in mail["attachments"]] == [("plan.csv", False)]
    assert "=== Attachment: plan.csv ===" in mail["text"] and "PO-77,08.12.2026,24000" in mail["text"]


@pytest.mark.parametrize("add", [
    lambda api: upload(api, "order.pdf", PDF),
    lambda api: api.post("/api/mails", json={"text": PASTED}).json(),
    lambda api: api.post("/api/mails/typed", json={"values": {"customer_reference": "PO-77"}}).json(),
])
def test_what_an_operator_adds_skips_triage(add, api: TestClient, services: Services, classifier: FakeClassifier):
    order_id = add(api)["order_id"]
    assert services.worker.run_once()
    got = detail(api, order_id)
    assert got["status"] == "queued" and got["triage"] is None
    assert classifier.seen == []


def test_an_uploaded_eml_is_still_triaged(api: TestClient, services: Services, classifier: FakeClassifier):
    order_id = upload(api, "mail.eml", eml())["order_id"]
    services.worker.run_once()
    assert classifier.seen == ["Transport order PO 4500012345"]
    assert detail(api, order_id)["triage"]["decision"] == "order"


def test_a_typed_order_is_the_mail_savant_reads(api: TestClient, services: Services, fake: FakeClient):
    body = {"values": {"load_date": "08.12.2026", "customer_reference": "PO-77"}, "note": "Call before loading."}
    created = api.post("/api/mails/typed", json=body)
    assert created.status_code == 200, created.text
    mail = detail(api, created.json()["order_id"])["mail"]
    assert mail["sender"] == "Operator"
    assert "Customer reference: PO-77\nLoad date: 08.12.2026\n\nCall before loading." in mail["text"]
    services.worker.drain()
    request = "\n".join(text_of(m) for m in fake.calls[-1].messages)
    assert "Customer reference: PO-77\nLoad date: 08.12.2026" in request and "Call before loading." in request


@pytest.mark.parametrize("body", [{"values": {}, "note": "  "}, {"values": {"customer_reference": " "}}, {"values": {"colour": "red"}}])
def test_a_typed_order_with_nothing_or_an_unknown_field_is_refused(body, api: TestClient):
    assert api.post("/api/mails/typed", json=body).status_code == 422


def test_typed_text_skips_blanks_and_strips(profile: Profile):
    at = datetime(2026, 12, 7, 9, 0, tzinfo=UTC)
    text = typed_text(profile, {"load_reference": "  R-1 ", "customer_reference": "", "office_code": "   "}, "", at)
    assert text.splitlines()[-1] == "Load reference: R-1"
    assert "Customer reference" not in text and "Office" not in text
    with pytest.raises(Invalid):
        typed_text(profile, {"customer_reference": " "}, " ", at)
