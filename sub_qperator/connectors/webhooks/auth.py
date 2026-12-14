"""Who may post a webhook: a shared secret checked in constant time, or Mailgun's HMAC signature."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import math
import time
from collections.abc import Mapping
from typing import Any

from sub_qperator.connectors.base import ConnectorConfigError, int_setting, secret, text_setting
from sub_qperator.connectors.webhooks.payload import media_type, read_form
from sub_qperator.connectors.webhooks.readers import valid_unicode
from sub_qperator.types import ConnectorDef

_SIGNED = ("timestamp", "token", "signature")


def shared_secret(defn: ConnectorDef, headers: dict[str, str], form: dict[str, str] | None) -> bool:
    """Whether the request offers secret ``auth`` or ``token``; every pair is compared, in constant time."""
    expected = [secret(defn, key) for key in ("auth", "token") if key in defn.secret_env]
    if not expected:
        raise ConnectorConfigError(
            f"webhook {defn.name!r} needs secret_env.auth (an Authorization header value, user:password "
            "or a bearer token) or secret_env.token (a token in a header or the URL)"
        )
    offered = _offered(defn, headers, form)
    matched = False
    for want in expected:
        for value in offered:
            matched |= hmac.compare_digest(value.encode("utf-8"), want.encode("utf-8"))
    return matched


def _offered(defn: ConnectorDef, headers: dict[str, str], form: dict[str, str] | None) -> list[str]:
    """What the request offers: the Authorization header, the token header, the token URL parameter."""
    offered = _authorization(headers.get("authorization", "").strip())
    header = (text_setting(defn, "token_header") or "X-Sub-Qperator-Token").lower()
    if headers.get(header):
        offered.append(headers[header].strip())
    param = text_setting(defn, "token_param") or "token"
    if form and form.get(param):
        offered.append(str(form[param]))
    return offered


def _authorization(value: str) -> list[str]:
    """The header's value as sent, and the credentials a Basic or Bearer scheme carries."""
    if not value:
        return []
    offered = [value]
    scheme, _, credentials = value.partition(" ")
    credentials = credentials.strip()
    if scheme.lower() == "basic":
        try:
            offered.append(base64.b64decode(credentials, validate=True).decode("utf-8"))
        except (binascii.Error, ValueError):
            pass
    elif scheme.lower() == "bearer" and credentials:
        offered.append(credentials)
    return offered


def mailgun_signed(defn: ConnectorDef, headers: dict[str, str], body: bytes, form: dict[str, str] | None) -> bool:
    """Whether Mailgun signed the request: HMAC-SHA256 of timestamp + token with secret ``signing_key``."""
    key = secret(defn, "signing_key")
    fields = _signed_fields(headers, body, form)
    timestamp, token, signature = (fields[k].strip() for k in _SIGNED)
    if not (timestamp and token and signature):
        return False
    if not _recent(timestamp, int_setting(defn, "max_age", 900)):
        return False
    expected = hmac.new(key.encode("utf-8"), (timestamp + token).encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), signature.lower().encode("utf-8"))


def _signed_fields(headers: dict[str, str], body: bytes, form: dict[str, str] | None) -> dict[str, str]:
    """The signed fields from the form the app read, else from the body: a form, or JSON's ``signature``."""
    fields = _picked(form or {})
    if fields["signature"]:
        return fields
    content_type = headers.get("content-type", "")
    if media_type(content_type) == "application/json":
        signed = _json_signature(body)
        return _picked(signed) if signed is not None else fields
    if body:
        parsed = read_form(body, content_type, None, None)
        return {k: parsed.text(k) or "" for k in _SIGNED}
    return fields


def _picked(values: Mapping[str, object]) -> dict[str, str]:
    return {k: valid_unicode(str(values.get(k) or "")) for k in _SIGNED}


def _json_signature(body: bytes) -> dict[str, Any] | None:
    try:
        data = json.loads(body)
    except ValueError:
        return None
    signed = data.get("signature") if isinstance(data, dict) else None
    return signed if isinstance(signed, dict) else None


def _recent(timestamp: str, max_age: int) -> bool:
    """Whether the timestamp is within ``max_age`` seconds of now; 0 accepts any."""
    if not max_age:
        return True
    try:
        sent = float(timestamp)
    except ValueError:
        return False
    return math.isfinite(sent) and abs(time.time() - sent) <= max_age
