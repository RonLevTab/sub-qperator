"""The webhook functions behind a real FastAPI route, the way the app calls them.

The route reads the body first, then the form Starlette parses from it; the URL's query parameters go
in ``form`` under the form's own fields (Mailgun posts a ``token`` field of its own).
"""

from __future__ import annotations

import base64
import json

import pytest
from connector_samples import PDF_NAME, SUBJECT, as_framework, canonical_raw, mailgun_fields, multipart, postmark_json
from fastapi import FastAPI, Request, Response
from fastapi.testclient import TestClient
from starlette.datastructures import UploadFile

from sub_qperator.connectors import ConnectorConfigError, WebhookError, verify_webhook, webhook_to_mime
from sub_qperator.mail import parse_mime
from sub_qperator.types import ConnectorDef

MAILGUN_KEY = "key-3ax6xnjp29jd6fds4gc373sgvjxteol0"
CONNECTORS = {
    "mailgun": ConnectorDef(
        kind="webhook", name="mg", settings={"provider": "mailgun"}, secret_env={"signing_key": "CD_TEST_FA_MAILGUN"}
    ),
    "sendgrid": ConnectorDef(
        kind="webhook", name="sg", settings={"provider": "sendgrid"}, secret_env={"token": "CD_TEST_FA_TOKEN"}
    ),
    "postmark": ConnectorDef(
        kind="webhook", name="pm", settings={"provider": "postmark"}, secret_env={"auth": "CD_TEST_FA_AUTH"}
    ),
}


def make_app() -> FastAPI:
    app = FastAPI()

    @app.post("/webhooks/{provider}")
    async def inbound(provider: str, request: Request) -> Response:
        body = await request.body()
        content_type = request.headers.get("content-type", "")
        fields: dict[str, str] = {}
        files: dict[str, tuple[str, str, bytes]] = {}
        if content_type.startswith(("multipart/form-data", "application/x-www-form-urlencoded")):
            data = await request.form()
            for key, value in data.multi_items():
                if isinstance(value, UploadFile):
                    files[key] = (value.filename or "", value.content_type or "", await value.read())
                else:
                    fields[key] = value
        form = {**request.query_params, **fields}
        try:
            if not verify_webhook(provider, CONNECTORS[provider], headers=dict(request.headers), body=body, form=form):
                return Response(status_code=401)
            raw = webhook_to_mime(provider, body=body, content_type=content_type, form=form, files=files)
        except WebhookError as exc:
            return Response(str(exc), status_code=400)
        except ConnectorConfigError:
            return Response(status_code=503)
        mail, _ = parse_mime(raw, CONNECTORS[provider].name)
        return Response(
            json.dumps({"subject": mail.subject, "files": [a.filename for a in mail.attachments]}),
            media_type="application/json",
        )

    return app


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("CD_TEST_FA_MAILGUN", MAILGUN_KEY)
    monkeypatch.setenv("CD_TEST_FA_TOKEN", "tok-sendgrid-1")
    monkeypatch.setenv("CD_TEST_FA_AUTH", "inbound:pw-postmark")
    return TestClient(make_app())


def test_mailgun_parsed_route(client: TestClient) -> None:
    fields, files = mailgun_fields(MAILGUN_KEY)
    body, content_type = multipart(fields, files)
    answer = client.post("/webhooks/mailgun", content=body, headers={"Content-Type": content_type})
    assert answer.status_code == 200, answer.text
    assert answer.json() == {"subject": SUBJECT, "files": [PDF_NAME]}


def test_mailgun_refuses_a_forged_post(client: TestClient) -> None:
    fields, files = mailgun_fields("not-the-key")
    form, _ = as_framework(fields, files)
    assert client.post("/webhooks/mailgun", data=form).status_code == 401


def test_sendgrid_raw_with_the_token_in_the_url(client: TestClient) -> None:
    body, content_type = multipart([("to", "orders@desk.example"), ("email", canonical_raw())])
    answer = client.post(
        "/webhooks/sendgrid?token=tok-sendgrid-1", content=body, headers={"Content-Type": content_type}
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["subject"] == SUBJECT
    refused = client.post("/webhooks/sendgrid?token=wrong", content=body, headers={"Content-Type": content_type})
    assert refused.status_code == 401


def test_postmark_with_basic_auth(client: TestClient) -> None:
    auth = "Basic " + base64.b64encode(b"inbound:pw-postmark").decode()
    answer = client.post(
        "/webhooks/postmark",
        content=json.dumps(postmark_json()),
        headers={"Content-Type": "application/json", "Authorization": auth},
    )
    assert answer.status_code == 200, answer.text
    assert answer.json() == {"subject": SUBJECT, "files": [PDF_NAME]}
    assert (
        client.post(
            "/webhooks/postmark", content=b"[]", headers={"Content-Type": "application/json", "Authorization": auth}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/webhooks/postmark", content=json.dumps(postmark_json()), headers={"Content-Type": "application/json"}
        ).status_code
        == 401
    )
