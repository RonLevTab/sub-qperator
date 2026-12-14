"""OAuth2 access tokens for XOAUTH2 logins (IMAP and SMTP): how Microsoft 365 and Google Workspace sign in.

Three ways, by what the connector names in ``secret_env``:

- ``oauth_token``: an access token kept fresh by something else (it expires within the hour).
- ``oauth_refresh_token``: exchanged for access tokens at ``oauth_token_url`` (settings ``oauth_client_id``,
  optional ``oauth_scope``; secret ``oauth_client_secret`` for a confidential client). A rotated refresh
  token is kept in memory for the next exchange.
- setting ``oauth_grant: client_credentials`` with secret ``oauth_client_secret``: an app-only token
  (Microsoft 365 IMAP for a service principal, scope ``https://outlook.office365.com/.default``).

Microsoft 365: host outlook.office365.com (IMAP 993, SMTP smtp.office365.com 587), token URL
``https://login.microsoftonline.com/<tenant>/oauth2/v2.0/token``, delegated scope
``https://outlook.office.com/IMAP.AccessAsUser.All https://outlook.office.com/SMTP.Send offline_access``.
Google Workspace: host imap.gmail.com (SMTP smtp.gmail.com 587), token URL
``https://oauth2.googleapis.com/token``, scope ``https://mail.google.com/``.
"""

from __future__ import annotations

import hashlib
import threading
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from sub_qperator.connectors.base import (
    ConnectorConfigError,
    ConnectorError,
    optional_secret,
    required_text,
    text_setting,
)
from sub_qperator.types import ConnectorDef

REFRESH_MARGIN_S = 300
TOKEN_TIMEOUT_S = 20


@dataclass
class _Token:
    access: str
    expires_at: float
    refresh: str | None


_CACHE: dict[str, _Token] = {}
_LOCK = threading.Lock()


def uses_oauth(defn: ConnectorDef) -> bool:
    return (
        "oauth_token" in defn.secret_env
        or "oauth_refresh_token" in defn.secret_env
        or text_setting(defn, "oauth_grant") == "client_credentials"
    )


def xoauth2(username: str, token: str) -> str:
    """The SASL XOAUTH2 initial response (before base64, which imaplib and smtplib add)."""
    return f"user={username}\x01auth=Bearer {token}\x01\x01"


def access_token(defn: ConnectorDef, *, client: httpx.Client | None = None) -> str | None:
    """A bearer token for XOAUTH2, or None when the connector signs in with a password."""
    static = optional_secret(defn, "oauth_token")
    if static:
        return static
    if not uses_oauth(defn):
        return None
    grant = text_setting(defn, "oauth_grant") or "refresh_token"
    if grant not in ("refresh_token", "client_credentials"):
        raise ConnectorConfigError(f"connector {defn.name!r}: oauth_grant is refresh_token or client_credentials")
    token_url = required_text(defn, "oauth_token_url")
    if urlsplit(token_url).scheme != "https":
        raise ConnectorConfigError(f"connector {defn.name!r}: oauth_token_url must be https")
    client_id = required_text(defn, "oauth_client_id")
    client_secret = optional_secret(defn, "oauth_client_secret")
    refresh = optional_secret(defn, "oauth_refresh_token") if grant == "refresh_token" else None
    if grant == "refresh_token" and not refresh:
        raise ConnectorConfigError(f"connector {defn.name!r}: the refresh_token grant needs secret oauth_refresh_token")
    if grant == "client_credentials" and not client_secret:
        raise ConnectorConfigError(f"connector {defn.name!r}: client_credentials needs secret oauth_client_secret")
    scope = text_setting(defn, "oauth_scope")
    key = hashlib.sha256("\x00".join([token_url, client_id, grant, refresh or "", scope or ""]).encode()).hexdigest()
    with _LOCK:
        cached = _CACHE.get(key)
        if cached and cached.expires_at - REFRESH_MARGIN_S > time.time():
            return cached.access
        form = {"grant_type": grant, "client_id": client_id}
        if client_secret:
            form["client_secret"] = client_secret
        if scope:
            form["scope"] = scope
        tries = [cached.refresh, refresh] if cached and cached.refresh and cached.refresh != refresh else [refresh]
        error = ""
        for current in tries:
            if grant == "refresh_token":
                form["refresh_token"] = current or ""
            data, error = _request(token_url, form, client)
            if data is not None:
                expires_in = data.get("expires_in", 3600)
                seconds = int(expires_in) if str(expires_in).isdigit() else 3600
                rotated = data.get("refresh_token")
                _CACHE[key] = _Token(
                    access=str(data["access_token"]),
                    expires_at=time.time() + seconds,
                    refresh=str(rotated) if isinstance(rotated, str) and rotated else current,
                )
                return _CACHE[key].access
        raise ConnectorError(
            f"connector {defn.name!r}: OAuth token request to {urlsplit(token_url).netloc} failed: {error}"
        )


def _request(url: str, form: dict[str, str], client: httpx.Client | None) -> tuple[dict | None, str]:
    owned = client is None
    http = client or httpx.Client(timeout=TOKEN_TIMEOUT_S)
    try:
        response = http.post(url, data=form, headers={"Accept": "application/json"})
    except httpx.HTTPError as exc:
        return None, type(exc).__name__
    finally:
        if owned:
            http.close()
    try:
        data = response.json()
    except ValueError:
        data = None
    if response.status_code == 200 and isinstance(data, dict) and data.get("access_token"):
        return data, ""
    reason = ""
    if isinstance(data, dict):
        reason = " ".join(str(data.get(k, "")) for k in ("error", "error_description")).strip()[:300]
    return None, f"HTTP {response.status_code} {reason}".strip()


def clear_cache() -> None:
    with _LOCK:
        _CACHE.clear()
