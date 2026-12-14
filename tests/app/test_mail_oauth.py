"""Connect Outlook / Gmail: OAuth 2.0 with PKCE, the refresh token in secrets.env, an IMAP connector."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import httpx
import pytest
import yaml
from appkit import FakeClassifier, FakeClient
from fastapi import FastAPI
from fastapi.testclient import TestClient

from sub_qperator.app.container import Services
from sub_qperator.app.main import create_app
from sub_qperator.app.services.mail_oauth import STATE_TTL_S, SecretStore
from sub_qperator.types import ConnectorDef

REFRESH = "rt-very-secret-refresh"
CLIENT_SECRET = "cs-very-secret-client"
ENV = ("SUB_QPERATOR_MS_CLIENT_ID", "SUB_QPERATOR_MS_CLIENT_SECRET", "SUB_QPERATOR_MS_TENANT", "SUB_QPERATOR_GOOGLE_CLIENT_ID",
       "SUB_QPERATOR_GOOGLE_CLIENT_SECRET", "SUB_QPERATOR_OUTLOOK_REFRESH_TOKEN", "SUB_QPERATOR_GMAIL_REFRESH_TOKEN",
       "SUB_QPERATOR_PUBLIC_URL", "SUB_QPERATOR_STORE_TEST")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    # set then delete, so monkeypatch also removes whatever the code under test sets
    for name in ENV:
        monkeypatch.setenv(name, "x")
        monkeypatch.delenv(name)


def id_token(claims: dict[str, Any]) -> str:
    part = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    return f"eyJhbGciOiJub25lIn0.{part}.sig"


class TokenEndpoint:
    """The provider's token endpoint: records each form it gets, answers ``reply``."""

    def __init__(self) -> None:
        self.forms: list[dict[str, str]] = []
        self.urls: list[str] = []
        self.status = 200
        self.reply: dict[str, Any] = {"access_token": "at", "refresh_token": REFRESH,
                                      "id_token": id_token({"email": "desk@acme.example"})}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.urls.append(str(request.url))
        self.forms.append({k: v[0] for k, v in parse_qs(request.content.decode()).items()})
        return httpx.Response(self.status, json=self.reply)


@pytest.fixture
def token() -> TokenEndpoint:
    return TokenEndpoint()


@pytest.fixture
def services(app: FastAPI, token: TokenEndpoint) -> Services:
    svc: Services = app.state.services
    svc.mail_oauth.http = httpx.Client(transport=httpx.MockTransport(token))
    return svc


@pytest.fixture
def seen() -> list[str]:
    """Every response body and Location header, to check no secret leaks."""
    return []


def get(api: TestClient, seen: list[str], url: str) -> httpx.Response:
    r = api.get(url, follow_redirects=False)
    seen += [r.text, r.headers.get("location", "")]
    return r


def begin(api: TestClient, seen: list[str], provider: str = "microsoft") -> dict[str, str]:
    r = get(api, seen, f"/api/oauth/{provider}/start")
    assert r.status_code == 200, r.text
    url = r.json()["url"]
    return {"url": url, **{k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}}


def callback(api: TestClient, seen: list[str], provider: str, **query: str) -> str:
    r = get(api, seen, f"/api/oauth/{provider}/callback?" + "&".join(f"{k}={v}" for k, v in query.items()))
    assert r.status_code == 303
    return unquote(r.headers["location"])


def connectors(data: Path) -> list[dict[str, Any]]:
    path = data / "connectors.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8")) or [] if path.exists() else []


def signed_in(data: Path) -> list[dict[str, Any]]:
    return [c for c in connectors(data) if c.get("settings", {}).get("oauth_provider")]


def nothing_written(data: Path) -> None:
    assert signed_in(data) == []
    assert not (data / "secrets.env").exists()
    assert "SUB_QPERATOR_OUTLOOK_REFRESH_TOKEN" not in os.environ and "SUB_QPERATOR_GMAIL_REFRESH_TOKEN" not in os.environ


def no_leak(seen: list[str]) -> None:
    assert not any(REFRESH in s or CLIENT_SECRET in s for s in seen)


def test_accounts_follow_the_client_id_and_the_connection(api: TestClient, services: Services, seen: list[str],
                                                          monkeypatch: pytest.MonkeyPatch):
    listed = {a["provider"]: a for a in api.get("/api/oauth").json()}
    assert listed["microsoft"]["configured"] is False and listed["google"]["configured"] is False
    assert listed["microsoft"]["client_id_env"] == "SUB_QPERATOR_MS_CLIENT_ID"
    assert listed["google"]["client_id_env"] == "SUB_QPERATOR_GOOGLE_CLIENT_ID"

    monkeypatch.setenv("SUB_QPERATOR_MS_CLIENT_ID", "ms-app")
    listed = {a["provider"]: a for a in api.get("/api/oauth").json()}
    assert listed["microsoft"]["configured"] is True and listed["google"]["configured"] is False
    assert listed["microsoft"]["connected"] is False and listed["microsoft"]["address"] is None

    started = begin(api, seen)
    callback(api, seen, "microsoft", code="c1", state=started["state"])
    ms = next(a for a in api.get("/api/oauth").json() if a["provider"] == "microsoft")
    assert ms["connected"] is True and ms["address"] == "desk@acme.example" and ms["connector"] == "outlook"


def test_start_needs_a_client_id(api: TestClient, services: Services):
    r = api.get("/api/oauth/google/start")
    assert r.status_code == 422 and "SUB_QPERATOR_GOOGLE_CLIENT_ID" in r.text
    assert api.get("/api/oauth/yahoo/start").status_code == 422


def test_start_url_carries_pkce_state_scope_and_redirect(api: TestClient, services: Services, token: TokenEndpoint,
                                                         seen: list[str], monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SUB_QPERATOR_MS_CLIENT_ID", "ms-app")
    q = begin(api, seen)
    assert q["url"].startswith("https://login.microsoftonline.com/common/oauth2/v2.0/authorize?")
    assert q["client_id"] == "ms-app" and q["response_type"] == "code" and q["code_challenge_method"] == "S256"
    assert q["state"] and "IMAP.AccessAsUser.All" in q["scope"] and "offline_access" in q["scope"]
    assert q["redirect_uri"] == "http://testserver/api/oauth/microsoft/callback"
    assert "access_type" not in q

    callback(api, seen, "microsoft", code="c1", state=q["state"])
    verifier = token.forms[0]["code_verifier"]
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert q["code_challenge"] == expected
    assert token.forms[0]["redirect_uri"] == q["redirect_uri"]


def test_google_asks_for_offline_access_and_consent(api: TestClient, services: Services, seen: list[str],
                                                     monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SUB_QPERATOR_GOOGLE_CLIENT_ID", "g-app")
    q = begin(api, seen, "google")
    assert q["url"].startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    assert q["access_type"] == "offline" and q["prompt"] == "consent"
    assert "https://mail.google.com/" in q["scope"]


def test_public_url_and_tenant_change_the_urls(api: TestClient, services: Services, token: TokenEndpoint,
                                               seen: list[str], monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SUB_QPERATOR_MS_CLIENT_ID", "ms-app")
    monkeypatch.setenv("SUB_QPERATOR_MS_TENANT", "contoso.example")
    monkeypatch.setenv("SUB_QPERATOR_PUBLIC_URL", "https://desk.example/")
    q = begin(api, seen)
    assert q["url"].startswith("https://login.microsoftonline.com/contoso.example/oauth2/v2.0/authorize?")
    assert q["redirect_uri"] == "https://desk.example/api/oauth/microsoft/callback"
    callback(api, seen, "microsoft", code="c1", state=q["state"])
    assert token.urls == ["https://login.microsoftonline.com/contoso.example/oauth2/v2.0/token"]


def test_callback_writes_the_connector_and_the_secret(api: TestClient, services: Services, token: TokenEndpoint,
                                                      data_dir: Path, seen: list[str], monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SUB_QPERATOR_MS_CLIENT_ID", "ms-app")
    q = begin(api, seen)
    location = callback(api, seen, "microsoft", code="the-code", state=q["state"])
    assert location == "/settings/connectors?connected=desk@acme.example"
    assert token.forms[0]["code"] == "the-code" and token.forms[0]["grant_type"] == "authorization_code"
    assert "client_secret" not in token.forms[0]

    [conn] = signed_in(data_dir)
    assert conn["kind"] == "imap" and conn["name"] == "outlook"
    assert conn["settings"] == {
        "host": "outlook.office365.com", "username": "desk@acme.example", "oauth_provider": "microsoft",
        "oauth_token_url": "https://login.microsoftonline.com/common/oauth2/v2.0/token", "oauth_client_id": "ms-app",
        "oauth_scope": "https://outlook.office.com/IMAP.AccessAsUser.All offline_access"}
    assert conn["secret_env"] == {"oauth_refresh_token": "SUB_QPERATOR_OUTLOOK_REFRESH_TOKEN"}
    assert f"SUB_QPERATOR_OUTLOOK_REFRESH_TOKEN={REFRESH}" in (data_dir / "secrets.env").read_text(encoding="utf-8")
    assert os.environ["SUB_QPERATOR_OUTLOOK_REFRESH_TOKEN"] == REFRESH

    shown = next(c for c in api.get("/api/connectors").json() if c["name"] == "outlook")
    assert shown["secrets_set"] == {"oauth_refresh_token": True}
    seen.append(json.dumps(shown))

    built: list[ConnectorDef] = []

    class Quiet:
        def poll(self) -> list[Any]:
            return []

    def build(defn: ConnectorDef) -> Quiet:  # the IMAP poll itself would go to the network
        built.append(defn)
        assert os.environ[defn.secret_env["oauth_refresh_token"]] == REFRESH
        return Quiet()

    services.connections.build = build
    tested = api.post("/api/connectors/outlook/test")
    seen.append(tested.text)
    assert tested.json()["ok"] is True and built[0].name == "outlook"
    no_leak(seen)


def test_google_sends_the_client_secret_when_set(api: TestClient, services: Services, token: TokenEndpoint,
                                                 data_dir: Path, seen: list[str], monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SUB_QPERATOR_GOOGLE_CLIENT_ID", "g-app")
    monkeypatch.setenv("SUB_QPERATOR_GOOGLE_CLIENT_SECRET", CLIENT_SECRET)
    token.reply["id_token"] = id_token({"email": "orders@gmail.example"})
    q = begin(api, seen, "google")
    assert "client_secret" not in q
    assert callback(api, seen, "google", code="c", state=q["state"]).endswith("connected=orders@gmail.example")
    assert token.forms[0]["client_secret"] == CLIENT_SECRET and token.forms[0]["code_verifier"]

    [conn] = signed_in(data_dir)
    assert conn["name"] == "gmail" and conn["settings"]["host"] == "imap.gmail.com"
    assert "oauth_scope" not in conn["settings"]
    assert conn["secret_env"] == {"oauth_refresh_token": "SUB_QPERATOR_GMAIL_REFRESH_TOKEN",
                                  "oauth_client_secret": "SUB_QPERATOR_GOOGLE_CLIENT_SECRET"}
    assert CLIENT_SECRET not in (data_dir / "connectors.yaml").read_text(encoding="utf-8")
    seen.append(api.get("/api/connectors").text)
    seen.append(api.get("/api/oauth").text)
    no_leak(seen)


def test_a_state_is_used_once(api: TestClient, services: Services, token: TokenEndpoint, data_dir: Path,
                              seen: list[str], monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SUB_QPERATOR_MS_CLIENT_ID", "ms-app")
    q = begin(api, seen)
    callback(api, seen, "microsoft", code="c", state=q["state"])
    api.post("/api/oauth/microsoft/disconnect")
    assert "oauth_error=" in callback(api, seen, "microsoft", code="c", state=q["state"])
    assert len(token.forms) == 1
    assert signed_in(data_dir) == [] and "SUB_QPERATOR_OUTLOOK_REFRESH_TOKEN" not in os.environ


def test_an_expired_state_is_refused(api: TestClient, services: Services, token: TokenEndpoint, data_dir: Path,
                                     seen: list[str], monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SUB_QPERATOR_MS_CLIENT_ID", "ms-app")
    now = [1_000_000.0]
    services.mail_oauth.clock = lambda: now[0]
    q = begin(api, seen)
    now[0] += STATE_TTL_S
    assert "oauth_error=" in callback(api, seen, "microsoft", code="c", state=q["state"])
    assert token.forms == []
    nothing_written(data_dir)


def test_a_state_from_the_other_provider_is_refused(api: TestClient, services: Services, token: TokenEndpoint,
                                                    data_dir: Path, seen: list[str], monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SUB_QPERATOR_MS_CLIENT_ID", "ms-app")
    monkeypatch.setenv("SUB_QPERATOR_GOOGLE_CLIENT_ID", "g-app")
    q = begin(api, seen, "google")
    assert "oauth_error=" in callback(api, seen, "microsoft", code="c", state=q["state"])
    assert token.forms == []
    nothing_written(data_dir)


def test_an_error_from_the_provider_is_shown(api: TestClient, services: Services, token: TokenEndpoint,
                                             data_dir: Path, seen: list[str], monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SUB_QPERATOR_MS_CLIENT_ID", "ms-app")
    q = begin(api, seen)
    location = callback(api, seen, "microsoft", error="access_denied", error_description="The%20user%20said%20no",
                        state=q["state"])
    assert location == "/settings/connectors?oauth_error=The user said no"
    assert "oauth_error=" in callback(api, seen, "microsoft", state=q["state"])  # no code
    token.status = 400
    token.reply = {"error": "invalid_grant", "error_description": "bad code"}
    assert "invalid_grant" in callback(api, seen, "microsoft", code="c", state=begin(api, seen)["state"])
    nothing_written(data_dir)


@pytest.mark.parametrize("missing", ["refresh_token", "id_token"])
def test_a_token_without_refresh_or_address_writes_nothing(api: TestClient, services: Services, token: TokenEndpoint,
                                                           data_dir: Path, seen: list[str], missing: str,
                                                           monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SUB_QPERATOR_MS_CLIENT_ID", "ms-app")
    monkeypatch.setenv("SUB_QPERATOR_MS_CLIENT_SECRET", CLIENT_SECRET)
    del token.reply[missing]
    location = callback(api, seen, "microsoft", code="c", state=begin(api, seen)["state"])
    assert "oauth_error=" in location and "connected=" not in location
    nothing_written(data_dir)
    no_leak(seen)


def test_an_id_token_without_an_address_writes_nothing(api: TestClient, services: Services, token: TokenEndpoint,
                                                       data_dir: Path, seen: list[str], monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SUB_QPERATOR_MS_CLIENT_ID", "ms-app")
    token.reply["id_token"] = id_token({"sub": "123", "name": "Desk"})
    assert "oauth_error=" in callback(api, seen, "microsoft", code="c", state=begin(api, seen)["state"])
    nothing_written(data_dir)


def test_disconnect_removes_the_connector_and_the_secret(api: TestClient, services: Services, data_dir: Path,
                                                         seen: list[str], monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SUB_QPERATOR_MS_CLIENT_ID", "ms-app")
    callback(api, seen, "microsoft", code="c", state=begin(api, seen)["state"])
    r = api.post("/api/oauth/microsoft/disconnect")
    assert r.status_code == 200
    ms = next(a for a in r.json() if a["provider"] == "microsoft")
    assert ms["connected"] is False and ms["address"] is None
    before = connectors(data_dir)
    assert signed_in(data_dir) == [] and before and all(c["name"] != "outlook" for c in before)
    assert "SUB_QPERATOR_OUTLOOK_REFRESH_TOKEN" not in (data_dir / "secrets.env").read_text(encoding="utf-8")
    assert "SUB_QPERATOR_OUTLOOK_REFRESH_TOKEN" not in os.environ


def test_a_users_own_connector_of_the_same_name_survives(api: TestClient, services: Services, data_dir: Path,
                                                         seen: list[str], monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SUB_QPERATOR_MS_CLIENT_ID", "ms-app")
    own = ConnectorDef(kind="imap", name="outlook", settings={"host": "imap.own.example", "username": "me@own.example"},
                       secret_env={"password": "OWN_PASSWORD"})
    services.mail_oauth.files.save_connectors([own])

    callback(api, seen, "microsoft", code="c", state=begin(api, seen)["state"])
    names = {c["name"]: c for c in connectors(data_dir)}
    assert set(names) == {"outlook", "outlook-oauth"}
    assert names["outlook"]["settings"]["host"] == "imap.own.example"
    assert names["outlook-oauth"]["settings"]["oauth_provider"] == "microsoft"
    ms = next(a for a in api.get("/api/oauth").json() if a["provider"] == "microsoft")
    assert ms["connector"] == "outlook-oauth"

    api.post("/api/oauth/microsoft/disconnect")
    [left] = connectors(data_dir)
    assert left["name"] == "outlook" and left["settings"]["host"] == "imap.own.example"


def test_secret_store_load_keeps_what_the_environment_has(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    store = SecretStore(tmp_path / "secrets.env")
    store.put("SUB_QPERATOR_STORE_TEST", "from-file")
    monkeypatch.setenv("SUB_QPERATOR_STORE_TEST", "from-env")
    store.load()
    assert os.environ["SUB_QPERATOR_STORE_TEST"] == "from-env"
    monkeypatch.delenv("SUB_QPERATOR_STORE_TEST")
    store.load()
    assert os.environ["SUB_QPERATOR_STORE_TEST"] == "from-file"
    store.drop("SUB_QPERATOR_STORE_TEST")
    assert store.read() == {} and "SUB_QPERATOR_STORE_TEST" not in os.environ


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no owner-only file mode")
def test_secret_store_file_is_owner_only(tmp_path: Path):
    store = SecretStore(tmp_path / "secrets.env")
    store.put("SUB_QPERATOR_STORE_TEST", "v")
    assert (store.path.stat().st_mode & 0o777) == 0o600


@pytest.fixture
def started_app(data_dir: Path) -> Iterator[FastAPI]:
    (data_dir / "secrets.env").write_text(f"SUB_QPERATOR_GMAIL_REFRESH_TOKEN={REFRESH}\n", encoding="utf-8")
    yield create_app(data_dir, client=FakeClient(content="{}"), start_threads=False, classifier=FakeClassifier())


def test_the_app_loads_secrets_at_start(started_app: FastAPI):
    assert os.environ["SUB_QPERATOR_GMAIL_REFRESH_TOKEN"] == REFRESH
