"""Connect a mailbox in one click: sign in to Microsoft (Outlook, Microsoft 365) or Google (Gmail) with OAuth 2.0
and PKCE, then read it over IMAP with XOAUTH2. The refresh token stays in the data folder's secrets file."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode

import httpx

from sub_qperator.app.repositories.files import SetupFiles
from sub_qperator.app.schemas import MailAccount, MailProvider
from sub_qperator.app.shared.errors import Invalid, NotFound, Unreachable
from sub_qperator.files import write_atomic
from sub_qperator.types import ConnectorDef

STATE_TTL_S = 600
TOKEN_TIMEOUT_S = 20


@dataclass(frozen=True)
class Provider:
    name: MailProvider
    label: str
    connector: str
    authorize: str
    token: str
    scope: str
    refresh_scope: str | None
    imap_host: str
    client_id_env: str
    client_secret_env: str
    refresh_env: str
    params: dict[str, str]


def providers() -> dict[str, Provider]:
    tenant = os.environ.get("SUB_QPERATOR_MS_TENANT") or "common"
    ms = f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0"
    imap = "https://outlook.office.com/IMAP.AccessAsUser.All offline_access"
    return {
        "microsoft": Provider("microsoft", "Outlook", "outlook", f"{ms}/authorize", f"{ms}/token",
                              f"{imap} openid email", imap, "outlook.office365.com", "SUB_QPERATOR_MS_CLIENT_ID",
                              "SUB_QPERATOR_MS_CLIENT_SECRET", "SUB_QPERATOR_OUTLOOK_REFRESH_TOKEN",
                              {"prompt": "select_account"}),
        "google": Provider("google", "Gmail", "gmail", "https://accounts.google.com/o/oauth2/v2/auth",
                           "https://oauth2.googleapis.com/token", "https://mail.google.com/ openid email", None,
                           "imap.gmail.com", "SUB_QPERATOR_GOOGLE_CLIENT_ID", "SUB_QPERATOR_GOOGLE_CLIENT_SECRET",
                           "SUB_QPERATOR_GMAIL_REFRESH_TOKEN", {"access_type": "offline", "prompt": "consent"}),
    }


class SecretStore:
    """``secrets.env`` in the data folder, NAME=value per line, readable by its owner only; loaded into the
    environment at start, so connectors still name their secrets by environment variable."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def read(self) -> dict[str, str]:
        if not self.path.exists():
            return {}
        pairs = (line.split("=", 1) for line in self.path.read_text(encoding="utf-8").splitlines() if "=" in line)
        return {k.strip(): v.strip() for k, v in pairs if k.strip()}

    def load(self) -> None:
        for name, value in self.read().items():
            os.environ.setdefault(name, value)

    def put(self, name: str, value: str) -> None:
        self._write({**self.read(), name: value})
        os.environ[name] = value

    def drop(self, name: str) -> None:
        items = self.read()
        if items.pop(name, None) is not None:
            self._write(items)
        os.environ.pop(name, None)

    def _write(self, items: dict[str, str]) -> None:
        write_atomic(self.path, "".join(f"{k}={v}\n" for k, v in items.items()).encode("utf-8"))
        os.chmod(self.path, 0o600)


def _challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")


def _address(id_token: str | None) -> str | None:
    """The signed-in address from the ID token the token endpoint returned (read, not verified: it came over TLS
    from the provider itself, and it only names the mailbox)."""
    try:
        payload = (id_token or "").split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (IndexError, ValueError):
        return None
    value = claims.get("email") or claims.get("preferred_username") or claims.get("upn")
    return str(value) if value and "@" in str(value) else None


class MailOAuth:
    def __init__(self, *, files: SetupFiles, store: SecretStore, http: httpx.Client | None = None,
                 clock: Callable[[], float] = time.time) -> None:
        self.files = files
        self.store = store
        self.http = http
        self.clock = clock
        self._pending: dict[str, tuple[str, str, str, float]] = {}  # state: provider, verifier, redirect, started
        self._lock = threading.Lock()

    def accounts(self) -> list[MailAccount]:
        connectors = self.files.connectors()
        out = []
        for p in providers().values():
            defn = next((c for c in connectors if c.settings.get("oauth_provider") == p.name), None)
            out.append(MailAccount(provider=p.name, label=p.label, configured=bool(os.environ.get(p.client_id_env)),
                                   client_id_env=p.client_id_env, connected=defn is not None,
                                   address=str(defn.settings.get("username")) if defn else None,
                                   connector=defn.name if defn else None))
        return out

    def start(self, provider: str, redirect_uri: str) -> str:
        """The provider's sign-in page for this app, with a fresh state and PKCE challenge."""
        p = _provider(provider)
        client_id = os.environ.get(p.client_id_env)
        if not client_id:
            raise Invalid(f"{p.label} is not set up: put your app's client id in {p.client_id_env} "
                          "(docs/connect-mail.md).")
        state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
        now = self.clock()
        with self._lock:
            self._pending = {k: v for k, v in self._pending.items() if now - v[3] < STATE_TTL_S}
            self._pending[state] = (p.name, verifier, redirect_uri, now)
        query = {"client_id": client_id, "response_type": "code", "redirect_uri": redirect_uri, "scope": p.scope,
                 "state": state, "code_challenge": _challenge(verifier), "code_challenge_method": "S256", **p.params}
        return f"{p.authorize}?{urlencode(query)}"

    def finish(self, provider: str, state: str, code: str) -> MailAccount:
        """Redeem the code, keep the refresh token, and set up the IMAP connector for the signed-in mailbox."""
        p = _provider(provider)
        with self._lock:
            pending = self._pending.pop(state, None)
        if pending is None or pending[0] != p.name or self.clock() - pending[3] >= STATE_TTL_S:
            raise Invalid("This sign-in expired or was not started here: press Connect again.")
        _, verifier, redirect_uri, _ = pending
        client_id = os.environ.get(p.client_id_env, "")
        secret = os.environ.get(p.client_secret_env)
        form = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
                "client_id": client_id, "code_verifier": verifier}
        if secret:
            form["client_secret"] = secret
        data = self._token(p, form)
        refresh, address = data.get("refresh_token"), _address(data.get("id_token"))
        if not refresh:
            raise Unreachable(f"{p.label} gave no refresh token: the app must allow offline access.")
        if not address:
            raise Unreachable(f"{p.label} did not say which mailbox signed in.")
        self.store.put(p.refresh_env, str(refresh))
        settings: dict[str, str | int | bool] = {"host": p.imap_host, "username": address, "oauth_provider": p.name,
                                                 "oauth_token_url": p.token, "oauth_client_id": client_id}
        if p.refresh_scope:
            settings["oauth_scope"] = p.refresh_scope
        secret_env = {"oauth_refresh_token": p.refresh_env}
        if secret:
            secret_env["oauth_client_secret"] = p.client_secret_env
        others = [c for c in self.files.connectors() if c.settings.get("oauth_provider") != p.name]
        name = p.connector if all(c.name != p.connector for c in others) else f"{p.connector}-oauth"
        self.files.save_connectors([*others, ConnectorDef(kind="imap", name=name, settings=settings,
                                                          secret_env=secret_env)])
        return next(a for a in self.accounts() if a.provider == p.name)

    def disconnect(self, provider: str) -> list[MailAccount]:
        p = _provider(provider)
        self.files.save_connectors([c for c in self.files.connectors() if c.settings.get("oauth_provider") != p.name])
        self.store.drop(p.refresh_env)
        return self.accounts()

    def _token(self, p: Provider, form: dict[str, str]) -> dict[str, object]:
        owned = self.http is None
        http = self.http or httpx.Client(timeout=TOKEN_TIMEOUT_S)
        try:
            response = http.post(p.token, data=form, headers={"Accept": "application/json"})
        except httpx.HTTPError as exc:
            raise Unreachable(f"{p.label}'s sign-in could not be reached: {type(exc).__name__}.") from None
        finally:
            if owned:
                http.close()
        try:
            data = response.json()
        except ValueError:
            data = {}
        if response.status_code != 200 or not isinstance(data, dict):
            reason = " ".join(str(data.get(k, "")) for k in ("error", "error_description")) if isinstance(data, dict) else ""
            raise Unreachable(f"{p.label} refused the sign-in: HTTP {response.status_code} {reason.strip()[:200]}".strip())
        return data


def _provider(name: str) -> Provider:
    p = providers().get(name)
    if p is None:
        raise NotFound(f"No mail provider named {name!r}: microsoft or google.")
    return p
