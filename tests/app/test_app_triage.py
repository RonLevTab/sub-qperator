"""Triage: a mail that is not an order is set aside before the whole-desk read, and can be read anyway."""

from __future__ import annotations

from appkit import FakeClassifier, FakeClient, eml
from fastapi.testclient import TestClient

from sub_qperator.app.container import Services


def upload(api: TestClient, subject: str, message_id: str) -> int:
    raw = eml(subject=subject, message_id=message_id)
    return api.post("/api/mails", files={"file": ("mail.eml", raw)}).json()["order_id"]


def test_a_newsletter_is_not_read_until_an_operator_says_so(api: TestClient, services: Services, fake: FakeClient):
    order_id = upload(api, "Our December newsletter", "<news@acme.example>")
    services.worker.drain()
    detail = api.get(f"/api/orders/{order_id}").json()
    assert detail["status"] == "not_order" and detail["triage"]["category"] == "newsletter_or_marketing"
    assert fake.calls == []
    item = api.get("/api/orders", params={"status": "not_order"}).json()["items"][0]
    assert (item["triage_reason"], item["triage_category"]) == ("A newsletter.", "newsletter_or_marketing")

    assert api.post(f"/api/orders/{order_id}/read-anyway").json() == {"id": order_id, "status": "queued"}
    services.worker.drain()
    assert api.get(f"/api/orders/{order_id}").json()["status"] == "review"
    from sub_qperator.engine.rulebook import SYSTEM as NOTICES
    assert len([c for c in fake.calls if c.messages[0]["content"] != NOTICES]) == 2  # keyed_rules: two calls
    assert api.post(f"/api/orders/{order_id}/read-anyway").status_code == 409


def test_a_failing_classifier_never_drops_a_mail(api: TestClient, services: Services, classifier: FakeClassifier):
    classifier.fail = True
    order_id = upload(api, "Our December newsletter", "<news@acme.example>")
    services.worker.drain()
    detail = api.get(f"/api/orders/{order_id}").json()
    assert detail["status"] == "review"
    assert detail["triage"]["decision"] == "order" and "Triage failed" in detail["triage"]["reason"]


def test_with_triage_off_every_mail_is_read(api: TestClient, services: Services, classifier: FakeClassifier):
    settings = api.get("/api/settings").json()
    api.put("/api/settings", json={**settings, "triage_enabled": False})
    order_id = upload(api, "Our December newsletter", "<news@acme.example>")
    services.worker.drain()
    assert api.get(f"/api/orders/{order_id}").json()["status"] == "review"
    assert classifier.seen == []
