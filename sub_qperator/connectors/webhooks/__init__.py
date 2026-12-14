"""Inbound mail webhooks: each provider's request checked, and its mail turned into raw RFC 5322 bytes."""

from __future__ import annotations

import logging
from collections.abc import Callable

from sub_qperator.connectors.base import (
    MAX_MESSAGE_BYTES,
    ConnectorConfigError,
    WebhookError,
    require_kind,
    text_setting,
)
from sub_qperator.connectors.webhooks import providers
from sub_qperator.connectors.webhooks.auth import mailgun_signed, shared_secret
from sub_qperator.connectors.webhooks.build import Parts, build_message
from sub_qperator.connectors.webhooks.payload import FileField, Payload
from sub_qperator.types import ConnectorDef

log = logging.getLogger(__name__)

_ADAPTERS: dict[str, Callable[[Payload], bytes | Parts]] = {
    "raw": providers.raw,
    "cloudmailin": providers.cloudmailin,
    "mailgun": providers.mailgun,
    "sendgrid": providers.sendgrid,
    "postmark": providers.postmark,
}
PROVIDERS = tuple(_ADAPTERS)


def webhook_to_mime(
    provider: str,
    *,
    body: bytes,
    content_type: str,
    form: dict[str, str] | None = None,
    files: dict[str, FileField] | None = None,
) -> bytes:
    """The raw message a provider's webhook carries. ``files`` maps a field to (filename, type, bytes).

    Raises ``WebhookError`` for a payload that holds no readable message (answer HTTP 400) and
    ``ConnectorConfigError`` for an unknown provider.
    """
    name = _provider(provider)
    _within_limit(name, "payload", len(body) + sum(len(f[2]) for f in (files or {}).values()))
    found = _ADAPTERS[name](Payload(body, content_type or "", form, files))
    raw = build_message(found) if isinstance(found, Parts) else found
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    if not raw.strip():
        raise WebhookError(f"{name}: the payload holds no message")
    _within_limit(name, "message", len(raw))
    return raw


def verify_webhook(
    provider: str,
    defn: ConnectorDef,
    *,
    headers: dict[str, str],
    body: bytes,
    form: dict[str, str] | None = None,
) -> bool:
    """Whether the request comes from the provider this webhook connector is set up for.

    Mailgun signs every POST (secret ``signing_key``; setting ``max_age``, default 900 s, refuses old
    signatures). The others carry a shared secret (secret ``auth`` and/or ``token``) in an ``Authorization``
    header (Basic ``user:password``, Bearer token, or the exact value), in the header named by setting
    ``token_header`` (default ``X-Sub-Qperator-Token``) or in the URL query parameter named by
    ``token_param`` (default ``token``), which the app passes in ``form``.

    A disabled connector, or a request for another provider than its ``provider`` setting, is refused.
    A missing secret raises ``ConnectorConfigError``: the webhook fails closed.
    """
    name = _provider(provider)
    require_kind(defn, "webhook")
    configured = text_setting(defn, "provider")
    if configured and configured.lower() != name:
        log.warning("webhook %s is set up for %s: refused a %s request", defn.name, configured, name)
        return False
    if not defn.enabled:
        return False
    lowered = {k.lower(): v for k, v in headers.items()}
    if name == "mailgun":
        return mailgun_signed(defn, lowered, body, form)
    return shared_secret(defn, lowered, form)


def _provider(provider: str) -> str:
    name = (provider or "").strip().lower()
    if name not in _ADAPTERS:
        raise ConnectorConfigError(f"unknown webhook provider {provider!r}: use one of {', '.join(PROVIDERS)}")
    return name


def _within_limit(name: str, what: str, size: int) -> None:
    if size > MAX_MESSAGE_BYTES:
        raise WebhookError(f"{name}: {what} of {size} bytes is over the {MAX_MESSAGE_BYTES} byte limit")
