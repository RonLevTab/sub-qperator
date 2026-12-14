"""Building sources from connector definitions, secrets from the environment, and OAuth2 tokens."""

from __future__ import annotations

import time

import httpx
import pytest

from sub_qperator.connectors import ConnectorConfigError, ConnectorError, MailSource, build_source, oauth
from sub_qperator.connectors.base import secret
from sub_qperator.connectors.folder import FolderSource
from sub_qperator.connectors.imap import ImapSource, mailbox_name
from sub_qperator.types import ConnectorDef


def imap(**settings: object) -> ConnectorDef:
    base = {"host": "imap.acme.example", "username": "orders@acme.example"}
    return ConnectorDef(
        kind="imap", name="inbox", settings={**base, **settings}, secret_env={"password": "CD_TEST_IMAP_PW"}
    )


def test_build_source_by_kind(tmp_path) -> None:
    box = build_source(imap())
    assert isinstance(box, ImapSource) and isinstance(box, MailSource)
    assert (box.port, box.ssl, box.folder, box.search, box.limit) == (993, True, "INBOX", "UNSEEN", 50)
    assert isinstance(
        build_source(ConnectorDef(kind="folder", name="drop", settings={"path": str(tmp_path)})), FolderSource
    )


@pytest.mark.parametrize("kind", ["graph", "gmail"])
def test_native_apis_are_not_built_yet(kind: str) -> None:
    with pytest.raises(NotImplementedError, match="configure IMAP with OAuth2 .* forwarding rule"):
        build_source(ConnectorDef(kind=kind, name="native"))


@pytest.mark.parametrize("kind", ["webhook", "smtp", "outbox", "http"])
def test_other_kinds_are_no_mail_source(kind: str) -> None:
    with pytest.raises(ConnectorConfigError):
        build_source(ConnectorDef(kind=kind, name="x"))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"host": ""}, "host"),
        ({"port": "imap"}, "whole number"),
        ({"limit": 500}, "between 1 and 50"),
        ({"ssl": "maybe"}, "true or false"),
        ({"search": "ALL"}, "UNSEEN"),
        ({"search": "UNSEEN\r\nA1 DELETE INBOX"}, "ASCII"),
        ({"ssl": False, "starttls": False}, "without TLS"),
        ({"done_folder": "Done\nX"}, "folder name"),
    ],
)
def test_imap_settings_are_checked_when_built(change: dict, message: str) -> None:
    with pytest.raises(ConnectorConfigError, match=message):
        build_source(imap(**change))


def test_imap_settings_that_work() -> None:
    assert build_source(imap(search="ALL", done_folder="Processed")).search == "ALL"
    assert build_source(imap(ssl=False, starttls=False, host="127.0.0.1")).port == 143
    assert build_source(imap(ssl=False, starttls=False, allow_plaintext=True)).starttls is False
    assert build_source(imap(ssl="false")).starttls is True


def test_imap_needs_a_credential() -> None:
    with pytest.raises(ConnectorConfigError, match="password, oauth_token"):
        build_source(ConnectorDef(kind="imap", name="inbox", settings={"host": "h.example", "username": "u"}))


def test_a_secret_is_read_when_used_and_never_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    defn = imap()
    monkeypatch.delenv("CD_TEST_IMAP_PW", raising=False)
    build_source(defn)  # building reads no secret
    with pytest.raises(ConnectorConfigError, match="CD_TEST_IMAP_PW") as missing:
        secret(defn, "password")
    assert "password" in str(missing.value)
    monkeypatch.setenv("CD_TEST_IMAP_PW", "hunter2-very-secret")
    assert secret(defn, "password") == "hunter2-very-secret"
    with pytest.raises(ConnectorConfigError, match="oauth_token") as unnamed:
        secret(defn, "oauth_token")
    assert "hunter2" not in str(unnamed.value)


def test_imap_reports_a_server_it_cannot_reach(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CD_TEST_IMAP_PW", "x")
    box = build_source(imap(host="127.0.0.1", port=9, ssl=False, starttls=False, timeout=2))
    with pytest.raises(ConnectorError, match="IMAP 127.0.0.1"):
        box.poll()


@pytest.mark.parametrize(
    ("name", "wire"),
    [
        ("INBOX", '"INBOX"'),
        ("Entwürfe", '"Entw&APw-rfe"'),
        ("Orders & Quotes", '"Orders &- Quotes"'),
        ('Say "hi"', '"Say \\"hi\\""'),
        ("台北", '"&U,BTFw-"'),
    ],
)
def test_folder_names_in_modified_utf7(name: str, wire: str) -> None:
    assert mailbox_name(name) == wire


# --- OAuth2 -------------------------------------------------------------------------------------------


def oauth_imap(**settings: object) -> ConnectorDef:
    return ConnectorDef(
        kind="imap",
        name="m365",
        settings={
            "host": "outlook.office365.com",
            "username": "orders@desk.example",
            "oauth_token_url": "https://login.microsoftonline.com/tenant-id/oauth2/v2.0/token",
            "oauth_client_id": "client-123",
            "oauth_scope": "https://outlook.office.com/IMAP.AccessAsUser.All offline_access",
            **settings,
        },
        secret_env={"oauth_refresh_token": "CD_TEST_REFRESH", "oauth_client_secret": "CD_TEST_CLIENT_SECRET"},
    )


@pytest.fixture(autouse=True)
def _fresh_token_cache() -> None:
    oauth.clear_cache()


def token_endpoint(answers: list[dict | int]) -> tuple[httpx.Client, list[dict[str, str]]]:
    forms: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        forms.append(dict(httpx.QueryParams(request.content.decode())))
        answer = answers[len(forms) - 1]
        if isinstance(answer, int):
            return httpx.Response(answer, json={"error": "invalid_grant", "error_description": "AADSTS70008: expired"})
        return httpx.Response(200, json=answer)

    return httpx.Client(transport=httpx.MockTransport(handler)), forms


def test_xoauth2_answer() -> None:
    assert oauth.xoauth2("orders@desk.example", "tok") == "user=orders@desk.example\x01auth=Bearer tok\x01\x01"


def test_a_static_token_is_used_as_it_is(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CD_TEST_ACCESS", "eyJ0eXAi.static")
    defn = ConnectorDef(
        kind="imap",
        name="g",
        settings={"host": "imap.gmail.com", "username": "u"},
        secret_env={"oauth_token": "CD_TEST_ACCESS"},
    )
    assert oauth.access_token(defn) == "eyJ0eXAi.static"
    assert oauth.access_token(imap()) is None  # a password connector


def test_a_refresh_token_is_exchanged_and_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CD_TEST_REFRESH", "refresh-1")
    monkeypatch.setenv("CD_TEST_CLIENT_SECRET", "client-secret")
    client, forms = token_endpoint(
        [
            {"access_token": "access-1", "expires_in": 3599, "refresh_token": "refresh-2"},
            {"access_token": "access-2", "expires_in": 3599},
        ]
    )
    defn = oauth_imap()
    assert oauth.access_token(defn, client=client) == "access-1"
    assert oauth.access_token(defn, client=client) == "access-1"  # cached, no second request
    assert forms == [
        {
            "grant_type": "refresh_token",
            "client_id": "client-123",
            "client_secret": "client-secret",
            "scope": "https://outlook.office.com/IMAP.AccessAsUser.All offline_access",
            "refresh_token": "refresh-1",
        }
    ]
    for token in oauth._CACHE.values():
        token.expires_at = time.time() + 10  # inside the refresh margin
    assert oauth.access_token(defn, client=client) == "access-2"
    assert forms[1]["refresh_token"] == "refresh-2"  # the rotated one


def test_client_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CD_TEST_CLIENT_SECRET", "client-secret")
    client, forms = token_endpoint([{"access_token": "app-token", "expires_in": 3600}])
    defn = ConnectorDef(
        kind="imap",
        name="m365-app",
        settings={
            "host": "outlook.office365.com",
            "username": "orders@desk.example",
            "oauth_grant": "client_credentials",
            "oauth_token_url": "https://login.microsoftonline.com/t/oauth2/v2.0/token",
            "oauth_client_id": "app",
            "oauth_scope": "https://outlook.office365.com/.default",
        },
        secret_env={"oauth_client_secret": "CD_TEST_CLIENT_SECRET"},
    )
    build_source(defn)
    assert oauth.access_token(defn, client=client) == "app-token"
    assert forms[0]["grant_type"] == "client_credentials" and "refresh_token" not in forms[0]


def test_a_refused_refresh_is_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CD_TEST_REFRESH", "refresh-1")
    monkeypatch.setenv("CD_TEST_CLIENT_SECRET", "client-secret")
    client, _ = token_endpoint([400])
    with pytest.raises(ConnectorError, match="login.microsoftonline.com failed: HTTP 400 invalid_grant") as error:
        oauth.access_token(oauth_imap(), client=client)
    assert "refresh-1" not in str(error.value) and "client-secret" not in str(error.value)


def test_oauth_needs_https_and_a_client_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CD_TEST_REFRESH", "r")
    monkeypatch.setenv("CD_TEST_CLIENT_SECRET", "s")
    with pytest.raises(ConnectorConfigError, match="https"):
        oauth.access_token(oauth_imap(oauth_token_url="http://login.example/token"))
    with pytest.raises(ConnectorConfigError, match="oauth_client_id"):
        oauth.access_token(oauth_imap(oauth_client_id=""))
