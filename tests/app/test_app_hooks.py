"""Inbound webhooks: found by the connector's name, checked against its secret, the mail queued."""

from __future__ import annotations

import pytest
from appkit import eml
from fastapi.testclient import TestClient

from sub_qperator.app.container import Services

HOOK = {"kind": "webhook", "name": "inbound", "settings": {"provider": "raw"}, "secret_env": {"token": "CD_TEST_HOOK"}}


@pytest.fixture
def hook(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv("CD_TEST_HOOK", "s3cret-token")
    saved = api.put("/api/connectors", json=[HOOK])
    assert saved.status_code == 200, saved.text
    assert saved.json()[0]["hook_path"] == "/api/hooks/inbound" and saved.json()[0]["secrets_set"] == {"token": True}
    return "/api/hooks/inbound"


def post(api: TestClient, path: str, token: str) -> int:
    headers = {"Content-Type": "message/rfc822", "X-Sub-Qperator-Token": token}
    return api.post(path, content=eml(), headers=headers).status_code


def test_an_unknown_webhook_is_not_found(api: TestClient, hook: str):
    assert post(api, "/api/hooks/nobody", "s3cret-token") == 404


def test_a_wrong_secret_is_refused(api: TestClient, hook: str, services: Services):
    assert post(api, hook, "guess") == 401
    assert api.get("/api/orders").json()["total"] == 0


def test_a_signed_mail_is_queued_once(api: TestClient, hook: str, services: Services):
    answer = api.post(hook, content=eml(), headers={"Content-Type": "message/rfc822", "X-Sub-Qperator-Token": "s3cret-token"})
    assert answer.status_code == 202, answer.text
    assert answer.json()["duplicate"] is False
    assert post(api, hook, "s3cret-token") == 202
    assert api.get("/api/orders").json()["total"] == 1
    services.worker.drain()
    assert api.get(f"/api/orders/{answer.json()['order_id']}").json()["status"] == "review"


def test_the_token_may_come_in_the_url(api: TestClient, hook: str):
    answer = api.post(f"{hook}?token=s3cret-token", content=eml(), headers={"Content-Type": "message/rfc822"})
    assert answer.status_code == 202
