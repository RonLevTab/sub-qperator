"""Delivery of an approved order: the outbox writes atomically, the HTTP post is signed and retried."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from datetime import date
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from sub_qperator.connectors import ConnectorConfigError, DeliveryResult, deliver, outbound, send_reply
from sub_qperator.render import RenderedFile
from sub_qperator.types import ConnectorDef

XML = '<?xml version="1.0"?><order><no>CD-0042</no><city>Köln</city></order>'
FILES = [
    RenderedFile(filename="CD-0042.xml", media_type="application/xml", content=XML),
    RenderedFile(filename="CD-0042.csv", media_type="text/csv", content="order_no,weight\nCD-0042,18400\n"),
]
SIGNING_KEY = "whsec-test-5f1e2d3c"


def outbox(path: Path, **settings: object) -> ConnectorDef:
    return ConnectorDef(kind="outbox", name="tms-drop", settings={"path": str(path), **settings})


def test_outbox_writes_every_file(tmp_path: Path) -> None:
    result = deliver(outbox(tmp_path), FILES, order_no="CD-0042", payload={})
    assert result == DeliveryResult(
        True, str(tmp_path), "wrote 2 file(s)", [str(tmp_path / "CD-0042.xml"), str(tmp_path / "CD-0042.csv")]
    )
    assert (tmp_path / "CD-0042.xml").read_text(encoding="utf-8") == XML
    assert sorted(p.name for p in tmp_path.iterdir()) == ["CD-0042.csv", "CD-0042.xml"]  # no .tmp left behind


def test_outbox_one_folder_per_order_and_safe_names(tmp_path: Path) -> None:
    files = [
        RenderedFile(filename="../../escape.xml", media_type="application/xml", content=XML),
        RenderedFile(filename="CON", media_type="text/plain", content="x"),
        RenderedFile(filename="a:b*c?.json", media_type="application/json", content="{}"),
        RenderedFile(filename="a:b*c?.json", media_type="application/json", content="[]"),
    ]
    result = deliver(outbox(tmp_path, per_order=True), files, order_no="CD/0042", payload={})
    folder = tmp_path / "CD_0042"
    assert result.ok and result.target == str(folder)
    assert sorted(p.name for p in folder.iterdir()) == ["_.._escape.xml", "_CON", "a_b_c_-2.json", "a_b_c_.json"]
    assert not (tmp_path.parent / "escape.xml").exists()


def test_outbox_replaces_an_earlier_delivery(tmp_path: Path) -> None:
    (tmp_path / "CD-0042.xml").write_text("old", encoding="utf-8")
    deliver(outbox(tmp_path), FILES[:1], order_no="CD-0042", payload={})
    assert (tmp_path / "CD-0042.xml").read_text(encoding="utf-8") == XML


def test_outbox_failure_leaves_no_half_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken_replace(src: str, dst: str) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "replace", broken_replace)
    result = deliver(outbox(tmp_path), FILES, order_no="CD-0042", payload={})
    assert not result.ok
    assert "CD-0042.xml" in result.detail and "No space left" in result.detail
    assert list(tmp_path.iterdir()) == []


def test_outbox_needs_a_path() -> None:
    with pytest.raises(ConnectorConfigError, match="path"):
        deliver(ConnectorDef(kind="outbox", name="x"), FILES, order_no="CD-1", payload={})


# --- http -------------------------------------------------------------------------------------------------


@pytest.fixture
def http_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CD_TEST_SIGNING_KEY", SIGNING_KEY)
    monkeypatch.setenv("CD_TEST_TMS_TOKEN", "tms-bearer-99")


def endpoint(**settings: object) -> ConnectorDef:
    return ConnectorDef(
        kind="http",
        name="tms-api",
        settings={"url": "https://tms.example/api/orders?key=hidden", **settings},
        secret_env={"signing_key": "CD_TEST_SIGNING_KEY", "token": "CD_TEST_TMS_TOKEN"},
    )


def mock(monkeypatch: pytest.MonkeyPatch, answers: list[int | Exception]) -> tuple[list[httpx.Request], list[float]]:
    """The endpoint answers in turn (the last answer repeats); returns the requests and the waits."""
    seen: list[httpx.Request] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        answer = answers[min(len(seen), len(answers)) - 1]
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer, text="busy" if answer >= 500 else "ok")

    monkeypatch.setattr(
        outbound, "_new_client", lambda timeout: httpx.Client(transport=httpx.MockTransport(handler), timeout=timeout)
    )
    monkeypatch.setattr(outbound, "_sleep", sleeps.append)
    return seen, sleeps


@pytest.mark.usefixtures("http_secrets")
def test_http_posts_a_signed_order(monkeypatch: pytest.MonkeyPatch) -> None:
    seen, _ = mock(monkeypatch, [200])
    payload = {"customer_code": "ACME01", "load_date": date(2026, 12, 10), "weight": Decimal(18400)}
    result = deliver(endpoint(), FILES, order_no="CD-0042", payload=payload)
    assert result == DeliveryResult(True, "https://tms.example/api/orders", "HTTP 200", [])
    [request] = seen
    body = request.content
    expected = "sha256=" + hmac.new(SIGNING_KEY.encode(), body, hashlib.sha256).hexdigest()
    assert request.headers["X-Sub-Qperator-Signature"] == expected
    assert request.headers["Authorization"] == "Bearer tms-bearer-99"
    assert request.headers["X-Sub-Qperator-Event"] == "order.approved"
    document = json.loads(body)
    assert document["event"] == "order.approved" and document["order_no"] == "CD-0042"
    assert document["values"] == {"customer_code": "ACME01", "load_date": "2026-12-10", "weight": 18400.0}
    first = document["files"][0]
    assert (first["filename"], first["media_type"]) == ("CD-0042.xml", "application/xml")
    assert base64.b64decode(first["content_base64"]).decode("utf-8") == XML


@pytest.mark.usefixtures("http_secrets")
def test_http_retries_server_errors_with_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    seen, sleeps = mock(monkeypatch, [503, 502, 201])
    result = deliver(endpoint(), FILES, order_no="CD-0042", payload={})
    assert result.ok and result.detail == "HTTP 201"
    assert len(seen) == 3
    assert sleeps == [1.0, 2.0]
    assert len({r.headers["X-Sub-Qperator-Delivery"] for r in seen}) == 1


@pytest.mark.usefixtures("http_secrets")
def test_http_does_not_retry_a_refusal(monkeypatch: pytest.MonkeyPatch) -> None:
    seen, _ = mock(monkeypatch, [422])
    result = deliver(endpoint(), FILES, order_no="CD-0042", payload={})
    assert not result.ok and result.detail.startswith("HTTP 422")
    assert len(seen) == 1


@pytest.mark.usefixtures("http_secrets")
def test_http_gives_up_after_the_attempts(monkeypatch: pytest.MonkeyPatch) -> None:
    seen, _ = mock(monkeypatch, [httpx.ConnectError("refused")])
    result = deliver(endpoint(), FILES, order_no="CD-0042", payload={})
    assert not result.ok
    assert result.detail == "ConnectError (no response), after 3 attempt(s)"
    assert len(seen) == 3
    assert "hidden" not in result.target


def test_http_needs_its_signing_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CD_TEST_SIGNING_KEY", raising=False)
    with pytest.raises(ConnectorConfigError, match="CD_TEST_SIGNING_KEY"):
        deliver(endpoint(), FILES, order_no="CD-0042", payload={})


def test_http_needs_a_web_address(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CD_TEST_SIGNING_KEY", SIGNING_KEY)
    monkeypatch.setenv("CD_TEST_TMS_TOKEN", "x")
    with pytest.raises(ConnectorConfigError, match="http"):
        deliver(endpoint(url="file:///etc/passwd"), FILES, order_no="CD-0042", payload={})


def test_deliver_and_reply_check_the_kind() -> None:
    with pytest.raises(ConnectorConfigError):
        deliver(ConnectorDef(kind="smtp", name="mail"), FILES, order_no="CD-1", payload={})
    with pytest.raises(ConnectorConfigError):
        send_reply(ConnectorDef(kind="outbox", name="drop"), to="a@b.example", subject="s", text="t", in_reply_to=None)


def test_reply_refuses_a_password_in_clear_text_to_a_remote_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CD_TEST_SMTP_PASSWORD", "pw")
    defn = ConnectorDef(
        kind="smtp",
        name="reply",
        settings={
            "host": "smtp.acme.example",
            "port": 25,
            "security": "none",
            "username": "orders",
            "from": "orders@desk.example",
        },
        secret_env={"password": "CD_TEST_SMTP_PASSWORD"},
    )
    with pytest.raises(ConnectorConfigError, match="without TLS"):
        send_reply(defn, to="customer@acme.example", subject="Re: order", text="ok", in_reply_to=None)


def test_reply_refuses_a_header_injection() -> None:
    defn = ConnectorDef(kind="smtp", name="reply", settings={"host": "localhost", "from": "orders@desk.example"})
    with pytest.raises(ValueError):
        send_reply(defn, to="customer@acme.example\r\nBcc: x@y.example", subject="s", text="t", in_reply_to=None)
