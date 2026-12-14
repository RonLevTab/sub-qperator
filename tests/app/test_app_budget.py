"""The budget holds a reading back before the call, and lets it go when the cap is raised."""

from __future__ import annotations

from appkit import PASTED, FakeClient
from fastapi.testclient import TestClient

from sub_qperator.app.container import Services


def test_a_cap_of_zero_holds_the_order_and_raising_it_reads_it(api: TestClient, services: Services, fake: FakeClient):
    settings = api.get("/api/settings").json()
    assert settings["budget_cap_usd"] == 5.0
    api.put("/api/settings", json={**settings, "budget_cap_usd": 0})
    order_id = api.post("/api/mails", json={"text": PASTED}).json()["order_id"]
    services.worker.drain()
    detail = api.get(f"/api/orders/{order_id}").json()
    assert detail["status"] == "held" and "budget" in detail["status_reason"]
    assert fake.calls == []

    api.put("/api/settings", json={**settings, "budget_cap_usd": 5})
    assert api.get(f"/api/orders/{order_id}").json()["status"] == "queued"
    services.worker.drain()
    assert api.get(f"/api/orders/{order_id}").json()["status"] == "review"
    assert api.get("/api/health").json()["budget"]["spent"] > 0


def test_invalid_settings_are_refused(api: TestClient):
    answer = api.put("/api/settings", json={"effort": "extreme"})
    assert answer.status_code == 422
    assert answer.json()["detail"][0]["loc"] == ["body", "effort"]
