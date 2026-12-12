"""Inbound mail webhooks, each turned into raw RFC 5322 bytes so ``parse_mime`` reads every source alike.

Providers (``PROVIDERS``):

- ``raw``: the body is the message itself (``message/rfc822`` or ``application/octet-stream``), or a form
  that carries it in one field or file.
- ``cloudmailin``: the JSON normalized format, the multipart normalized format, or the raw format (the
  MIME in field ``message``).
- ``mailgun``: a route's form POST: ``body-mime`` when the route URL asks for MIME, else the parsed fields.
- ``sendgrid``: Inbound Parse: the MIME in ``email`` with "send raw" on, else the parsed fields.
- ``postmark``: the inbound JSON (its ``RawEmail`` when "include raw email" is on).

A message built from parsed fields keeps From, To, Cc, Reply-To, Subject, Date, Message-ID, In-Reply-To
and References, the text and html bodies as alternatives, and every attachment with its name. The same
payload always gives the same bytes, so a retried webhook is the same mail.

Authentication (``verify_webhook``): Mailgun signs every POST, HMAC-SHA256 of timestamp + token with the
signing key (secret ``signing_key``; setting ``max_age``, default 900 s, refuses old signatures). The
others carry a shared secret (secret ``auth`` and/or ``token``), checked in constant time against an
``Authorization`` header (Basic ``user:password``, Bearer token, or the exact header value), the header
named by setting ``token_header`` (default ``X-ContextDesk-Token``) or the URL query parameter named by
``token_param`` (default ``token``), which the app passes in ``form``.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import logging
import math
import mimetypes
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email import policy
from email.headerregistry import Address
from email.message import EmailMessage
from email.parser import BytesParser, HeaderParser
from email.utils import collapse_rfc2231_value, format_datetime, formataddr, getaddresses, parsedate_to_datetime
from typing import Any
from urllib.parse import parse_qsl

from contextdesk.connectors.base import (
    MAX_MESSAGE_BYTES,
    MIME_POLICY,
    ConnectorConfigError,
    WebhookError,
    int_setting,
    one_line,
    require_kind,
    secret,
    text_setting,
)
from contextdesk.mail import safe_name
from contextdesk.types import ConnectorDef

log = logging.getLogger(__name__)

PROVIDERS = ("raw", "cloudmailin", "mailgun", "sendgrid", "postmark")

_MIMETYPES = mimetypes.MimeTypes()  # the built-in table only, not the Windows registry
_GENERIC_TYPES = {
    "application/octet-stream",
    "binary/octet-stream",
    "application/x-octet-stream",
    "application/binary",
    "application/unknown",
    "application/force-download",
}
_MEDIA_TYPE = re.compile(r"[a-z0-9][a-z0-9!#$&^_.+-]*/[a-z0-9][a-z0-9!#$&^_.+-]*")
_ADDRESS_HEADERS = {"From", "To", "Cc", "Reply-To", "Delivered-To"}
FileField = tuple[str, str, bytes]


# --- the public functions -----------------------------------------------------------------------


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
    size = len(body) + sum(len(f[2]) for f in (files or {}).values())
    if size > MAX_MESSAGE_BYTES:
        raise WebhookError(f"{name}: payload of {size} bytes is over the {MAX_MESSAGE_BYTES} byte limit")
    raw = _ADAPTERS[name](_Payload(body, content_type or "", form, files))
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    if not raw.strip():
        raise WebhookError(f"{name}: the payload holds no message")
    if len(raw) > MAX_MESSAGE_BYTES:
        raise WebhookError(f"{name}: message of {len(raw)} bytes is over the {MAX_MESSAGE_BYTES} byte limit")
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
        return _mailgun_signed(defn, lowered, body, form)
    return _shared_secret(defn, lowered, form)


# --- authentication -----------------------------------------------------------------------------


def _shared_secret(defn: ConnectorDef, headers: dict[str, str], form: dict[str, str] | None) -> bool:
    expected = [secret(defn, key) for key in ("auth", "token") if key in defn.secret_env]
    if not expected:
        raise ConnectorConfigError(
            f"webhook {defn.name!r} needs secret_env.auth (an Authorization header value, user:password "
            "or a bearer token) or secret_env.token (a token in a header or the URL)"
        )
    offered: list[str] = []
    authorization = headers.get("authorization", "").strip()
    if authorization:
        offered.append(authorization)
        scheme, _, credentials = authorization.partition(" ")
        credentials = credentials.strip()
        if scheme.lower() == "basic":
            try:
                offered.append(base64.b64decode(credentials, validate=True).decode("utf-8"))
            except (binascii.Error, ValueError):
                pass
        elif scheme.lower() == "bearer" and credentials:
            offered.append(credentials)
    header = (text_setting(defn, "token_header") or "X-ContextDesk-Token").lower()
    if headers.get(header):
        offered.append(headers[header].strip())
    param = text_setting(defn, "token_param") or "token"
    if form and form.get(param):
        offered.append(str(form[param]))
    matched = False
    for want in expected:
        for value in offered:
            matched |= hmac.compare_digest(value.encode("utf-8"), want.encode("utf-8"))
    return matched


def _mailgun_signed(defn: ConnectorDef, headers: dict[str, str], body: bytes, form: dict[str, str] | None) -> bool:
    key = secret(defn, "signing_key")
    names = ("timestamp", "token", "signature")
    fields = {k: str((form or {}).get(k) or "") for k in names}
    if not fields["signature"]:
        content_type = headers.get("content-type", "")
        if content_type.split(";", 1)[0].strip().lower() == "application/json":
            try:
                data = json.loads(body)
            except ValueError:
                data = None
            signed = data.get("signature") if isinstance(data, dict) else None
            if isinstance(signed, dict):
                fields = {k: str(signed.get(k) or "") for k in names}
        elif body:
            parsed = _read_form(body, content_type, None, None)
            fields = {k: parsed.text(k) or "" for k in names}
    timestamp, token, signature = (fields[k].strip() for k in names)
    if not (timestamp and token and signature):
        return False
    max_age = int_setting(defn, "max_age", 900)
    if max_age:
        try:
            sent = float(timestamp)
        except ValueError:
            return False
        if not math.isfinite(sent) or abs(time.time() - sent) > max_age:
            return False
    expected = hmac.new(key.encode("utf-8"), (timestamp + token).encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), signature.lower().encode("utf-8"))


# --- the request body ---------------------------------------------------------------------------


@dataclass
class _Form:
    """Form fields as bytes. ``exact``: read from the body as sent, so a field's own charset applies."""

    fields: dict[str, bytes]
    files: dict[str, FileField]
    charsets: dict[str, str] = field(default_factory=dict)
    exact: bool = False

    def raw(self, name: str) -> bytes | None:
        value = self.fields.get(name)
        if value is not None and value.strip():
            return value
        upload = self.files.get(name)
        return upload[2] if upload and upload[2].strip() else None

    def text(self, name: str, charset: str | None = None, *, any_case: bool = False) -> str | None:
        key: str | None = name if name in self.fields else None
        if key is None and any_case:
            key = next((k for k in self.fields if k.lower() == name.lower()), None)
        if key is None:
            return None
        data = self.fields[key]
        if not self.exact:
            return data.decode("utf-8", errors="replace")
        return _decode(data, charset or self.charsets.get(key))


class _Payload:
    def __init__(self, body: bytes, content_type: str, form: dict[str, str] | None, files: dict[str, FileField] | None):
        self.body = body
        self.content_type = content_type
        self.media = content_type.split(";", 1)[0].strip().lower()
        self._given = (form, files)
        self._form: _Form | None = None

    @property
    def is_json(self) -> bool:
        if self.media == "application/json" or self.media.endswith("+json"):
            return True
        return self.media in ("", "text/plain") and self.body.lstrip()[:1] == b"{"

    @property
    def is_form(self) -> bool:
        """A form by its media type; ``form`` alone may only be the URL's query parameters."""
        form, files = self._given
        if self.media in ("multipart/form-data", "application/x-www-form-urlencoded"):
            return True
        return not self.body.strip() and bool(form or files)

    def json(self) -> dict[str, Any]:
        try:
            data = json.loads(self.body.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise WebhookError(f"the payload is not valid JSON: {exc}") from None
        if not isinstance(data, dict):
            raise WebhookError("the JSON payload is not an object")
        return data

    def form(self) -> _Form:
        if self._form is None:
            self._form = _read_form(self.body, self.content_type, *self._given)
        return self._form


def _read_form(
    body: bytes, content_type: str, form: dict[str, str] | None, files: dict[str, FileField] | None
) -> _Form:
    """The form as sent (parsed from the body when there is one), else as the web framework read it."""
    media = content_type.split(";", 1)[0].strip().lower()
    if body and media == "multipart/form-data":
        parsed = _parse_multipart(body, content_type)
        if parsed is not None:
            return parsed
    if body and media == "application/x-www-form-urlencoded":
        fields: dict[str, bytes] = {}
        for key, value in parse_qsl(body.decode("latin-1"), keep_blank_values=True, encoding="latin-1"):
            fields.setdefault(key.encode("latin-1").decode("utf-8", errors="replace"), value.encode("latin-1"))
        return _Form(fields, {}, exact=True)
    return _Form({k: str(v).encode("utf-8") for k, v in (form or {}).items()}, dict(files or {}))


def _parse_multipart(body: bytes, content_type: str) -> _Form | None:
    """multipart/form-data split by hand, so every field keeps its exact bytes."""
    match = re.search(r'boundary=(?:"([^"]+)"|([^;\s]+))', content_type, re.IGNORECASE)
    if not match:
        return None
    delimiter = b"--" + (match.group(1) or match.group(2)).encode("latin-1")
    data = b"\r\n" + body
    separator = b"\r\n" + delimiter if b"\r\n" + delimiter in data else b"\n" + delimiter
    chunks = data.split(separator)
    if len(chunks) < 2:
        return None
    fields: dict[str, bytes] = {}
    files: dict[str, FileField] = {}
    charsets: dict[str, str] = {}
    for chunk in chunks[1:]:
        if chunk.startswith(b"--"):
            break
        line_end = chunk.find(b"\n")
        if line_end < 0:
            continue
        part = chunk[line_end + 1 :]
        head, found, content = part.partition(b"\r\n\r\n")
        if not found:
            head, found, content = part.partition(b"\n\n")
        if not found:
            continue
        try:  # names and filenames come as raw UTF-8, the way browsers and mail services send them
            head_text = head.decode("utf-8")
        except UnicodeDecodeError:
            head_text = head.decode("latin-1")
        headers = HeaderParser(policy=policy.compat32).parsestr(head_text + "\r\n\r\n")
        name = headers.get_param("name", header="content-disposition")
        if not name:
            continue
        name = collapse_rfc2231_value(name)  # type: ignore[arg-type]
        filename = headers.get_filename()
        if filename is not None:
            files.setdefault(name, (filename, headers.get_content_type(), content))
            continue
        fields.setdefault(name, content)
        charset = headers.get_content_charset()
        if charset:
            charsets.setdefault(name, charset)
    return _Form(fields, files, charsets, exact=True)


def _decode(data: bytes, charset: str | None) -> str:
    try:
        return data.decode(charset or "utf-8", errors="replace")
    except LookupError:
        return data.decode("utf-8", errors="replace")


# --- the providers ------------------------------------------------------------------------------


def _raw(p: _Payload) -> bytes:
    if p.is_json:
        raise WebhookError("raw: the body must be the message itself, not JSON")
    if not p.is_form:
        return p.body
    form = p.form()
    for key in ("message", "email", "body-mime", "mime", "raw", "file"):
        value = form.raw(key)
        if value:
            return value
    for _, _, data in form.files.values():
        if data.strip():
            return data
    raise WebhookError("raw: the form holds no message")


def _cloudmailin(p: _Payload) -> bytes:
    if p.is_json:
        data = p.json()
        if isinstance(data.get("message"), str) and not isinstance(data.get("headers"), dict):
            return data["message"].encode("utf-8")
        return _build(_cloudmailin_json(data))
    form = p.form()
    raw = form.raw("message")
    if raw:
        return raw
    return _build(_cloudmailin_form(form))


def _cloudmailin_json(data: dict[str, Any]) -> _Parts:
    raw_headers = data.get("headers")
    headers = (
        {str(k).lower().replace("-", "_"): v for k, v in raw_headers.items()} if isinstance(raw_headers, dict) else {}
    )
    envelope = data.get("envelope") if isinstance(data.get("envelope"), dict) else {}
    attachments: list[_Att] = []
    for item in _items(data.get("attachments")):
        name = _text(item.get("file_name") or item.get("filename"))
        content = item.get("content")
        if not isinstance(content, str) or not content.strip():
            attachments.append(_not_received(name))
            continue
        attachments.append(
            _Att(
                name,
                _text(item.get("content_type")),
                _b64(content, name),
                _text(item.get("disposition")),
                _text(item.get("content_id")),
            )
        )
    return _Parts(
        sender=_first(headers.get("from")) or _first(envelope.get("from")),
        to=_joined(headers.get("to")) or _joined(envelope.get("to")),
        cc=_joined(headers.get("cc")),
        reply_to=_first(headers.get("reply_to")),
        subject=_first(headers.get("subject")),
        date=_first(headers.get("date")),
        message_id=_first(headers.get("message_id")),
        in_reply_to=_joined(headers.get("in_reply_to"), " "),
        references=_joined(headers.get("references"), " "),
        delivered_to=_first(envelope.get("to")),
        plain=_text(data.get("plain")),
        html=_text(data.get("html")),
        attachments=attachments,
    )


def _cloudmailin_form(form: _Form) -> _Parts:
    headers: dict[str, str] = {}
    for key in form.fields:
        found = re.fullmatch(r"headers\[([^\]]+)\]", key)
        if found:
            headers.setdefault(found.group(1).lower().replace("-", "_"), form.text(key) or "")
    attachments = []
    for key in _ordered(form.files, r"attachments\[(\d+)\]"):
        filename, content_type, data = form.files[key]
        attachments.append(_Att(filename, content_type, data))
    return _Parts(
        sender=headers.get("from") or form.text("envelope[from]"),
        to=headers.get("to") or form.text("envelope[to]"),
        cc=headers.get("cc"),
        reply_to=headers.get("reply_to"),
        subject=headers.get("subject"),
        date=headers.get("date"),
        message_id=headers.get("message_id"),
        in_reply_to=headers.get("in_reply_to"),
        references=headers.get("references"),
        delivered_to=form.text("envelope[to]"),
        plain=form.text("plain"),
        html=form.text("html"),
        attachments=attachments,
    )


def _mailgun(p: _Payload) -> bytes:
    if p.is_json:
        raise WebhookError("mailgun: a route posts a form, not JSON")
    form = p.form()
    raw = form.raw("body-mime")
    if raw:
        return raw
    listed: dict[str, str] = {}
    for pair in _items_any(_json_value(form.text("message-headers"))):
        if isinstance(pair, list) and len(pair) == 2 and isinstance(pair[0], str):
            listed.setdefault(pair[0].lower(), _text(pair[1]) or "")

    def header(name: str) -> str | None:
        return form.text(name, any_case=True) or listed.get(name.lower())

    content_ids = _json_value(form.text("content-id-map"))
    inline = {str(v): str(k) for k, v in content_ids.items()} if isinstance(content_ids, dict) else {}
    attachments = []
    for key in _ordered(form.files, r"attachment-(\d+)"):
        filename, content_type, data = form.files[key]
        cid = inline.get(key)
        attachments.append(_Att(filename, content_type, data, "inline" if cid else None, cid))
    return _build(
        _Parts(
            sender=header("from") or form.text("sender"),
            to=header("to") or form.text("recipient"),
            cc=header("cc"),
            reply_to=header("reply-to"),
            subject=header("subject"),
            date=header("date"),
            message_id=header("message-id"),
            in_reply_to=header("in-reply-to"),
            references=header("references"),
            delivered_to=form.text("recipient"),
            plain=form.text("body-plain"),
            html=form.text("body-html"),
            attachments=attachments,
        )
    )


def _sendgrid(p: _Payload) -> bytes:
    if p.is_json:
        raise WebhookError("sendgrid: Inbound Parse posts a form, not JSON")
    form = p.form()
    raw = form.raw("email")
    if raw:
        return raw
    charsets = _json_value(form.text("charsets"))
    charsets = charsets if isinstance(charsets, dict) else {}

    def text(name: str) -> str | None:
        return form.text(name, _text(charsets.get(name)))

    head = HeaderParser(policy=policy.compat32).parsestr((text("headers") or "") + "\n\n", headersonly=True)

    def header(name: str) -> str | None:
        value = head.get(name)
        return str(value) if value is not None else None

    info = _json_value(form.text("attachment-info"))
    info = info if isinstance(info, dict) else {}
    envelope = _json_value(text("envelope"))
    envelope = envelope if isinstance(envelope, dict) else {}
    attachments = []
    for key in _ordered(form.files, r"attachment(\d+)"):
        filename, content_type, data = form.files[key]
        meta = info.get(key) if isinstance(info.get(key), dict) else {}
        cid = _text(meta.get("content-id"))
        declared = content_type if content_type and content_type not in _GENERIC_TYPES else _text(meta.get("type"))
        name = filename or _text(meta.get("filename")) or _text(meta.get("name"))
        attachments.append(_Att(name, declared or content_type, data, "inline" if cid else None, cid))
    return _build(
        _Parts(
            sender=text("from") or header("From"),
            to=text("to") or header("To"),
            cc=text("cc") or header("Cc"),
            reply_to=header("Reply-To"),
            subject=text("subject") or header("Subject"),
            date=header("Date"),
            message_id=header("Message-ID"),
            in_reply_to=header("In-Reply-To"),
            references=header("References"),
            delivered_to=_first(envelope.get("to")),
            plain=text("text"),
            html=text("html"),
            attachments=attachments,
        )
    )


def _postmark(p: _Payload) -> bytes:
    data = p.json()
    raw = data.get("RawEmail")
    if isinstance(raw, str) and raw.strip():
        return raw.encode("utf-8")
    headers: dict[str, str] = {}
    for item in _items(data.get("Headers")):
        if isinstance(item.get("Name"), str):
            headers.setdefault(item["Name"].lower(), _text(item.get("Value")) or "")
    attachments = []
    for item in _items(data.get("Attachments")):
        name = _text(item.get("Name"))
        content = item.get("Content")
        if not isinstance(content, str) or not content.strip():
            attachments.append(_not_received(name))
            continue
        cid = _text(item.get("ContentID"))
        attachments.append(
            _Att(name, _text(item.get("ContentType")), _b64(content, name), "inline" if cid else None, cid)
        )
    full = data.get("FromFull") if isinstance(data.get("FromFull"), dict) else {}
    sender = _address(
        _text(full.get("Name")) or _text(data.get("FromName")), _text(full.get("Email")) or _text(data.get("From"))
    )
    return _build(
        _Parts(
            sender=sender or headers.get("from"),
            to=_text(data.get("To")) or headers.get("to"),
            cc=_text(data.get("Cc")) or headers.get("cc"),
            reply_to=_text(data.get("ReplyTo")) or headers.get("reply-to"),
            subject=_text(data.get("Subject")) or headers.get("subject"),
            date=_text(data.get("Date")) or headers.get("date"),
            message_id=headers.get("message-id"),
            in_reply_to=headers.get("in-reply-to"),
            references=headers.get("references"),
            delivered_to=_text(data.get("OriginalRecipient")),
            plain=_text(data.get("TextBody")),
            html=_text(data.get("HtmlBody")),
            attachments=attachments,
        )
    )


_ADAPTERS = {
    "raw": _raw,
    "cloudmailin": _cloudmailin,
    "mailgun": _mailgun,
    "sendgrid": _sendgrid,
    "postmark": _postmark,
}


# --- building the message -----------------------------------------------------------------------


@dataclass
class _Att:
    filename: str | None
    content_type: str | None
    data: bytes
    disposition: str | None = None
    content_id: str | None = None


@dataclass
class _Parts:
    sender: str | None = None
    to: str | None = None
    cc: str | None = None
    reply_to: str | None = None
    subject: str | None = None
    date: str | None = None
    message_id: str | None = None
    in_reply_to: str | None = None
    references: str | None = None
    delivered_to: str | None = None
    plain: str | None = None
    html: str | None = None
    attachments: list[_Att] = field(default_factory=list)


def _build(parts: _Parts) -> bytes:
    if not any((parts.sender, parts.subject, parts.plain, parts.html, parts.attachments)):
        raise WebhookError("the payload holds no mail: no sender, subject, body or attachment")
    msg = EmailMessage(policy=MIME_POLICY)
    headers = [
        ("From", parts.sender),
        ("To", parts.to),
        ("Cc", parts.cc),
        ("Reply-To", parts.reply_to),
        ("Subject", parts.subject),
        ("Date", _rfc5322_date(parts.date)),
        ("Message-ID", _message_ids(parts.message_id, single=True)),
        ("In-Reply-To", _message_ids(parts.in_reply_to)),
        ("References", _message_ids(parts.references)),
        ("Delivered-To", parts.delivered_to),
    ]
    for name, value in headers:
        _set_header(msg, name, value)
    msg["MIME-Version"] = "1.0"
    plain = parts.plain if parts.plain and parts.plain.strip() else None
    html = parts.html if parts.html and parts.html.strip() else None
    if plain is not None:
        msg.set_content(plain)
        if html is not None:
            msg.add_alternative(html, subtype="html")
    elif html is not None:
        msg.set_content(html, subtype="html")
    for attachment in parts.attachments:
        _attach(msg, attachment)
    if plain is None and html is None and not parts.attachments:
        msg.set_content("")
    seed = _digest(parts)
    for i, part in enumerate(msg.walk()):
        if part.is_multipart():
            part.set_boundary(f"=_contextdesk_{seed}_{i}")
    return msg.as_bytes()


def _set_header(msg: EmailMessage, name: str, value: str | None) -> None:
    text = one_line(value or "", 8000 if name == "References" else 998)
    if not text:
        return
    candidates = [text]
    if name in _ADDRESS_HEADERS:
        candidates.append(", ".join(formataddr(pair) for pair in getaddresses([text]) if pair[1]))
    for candidate in candidates:
        if not candidate:
            continue
        try:
            msg[name] = candidate
            msg.policy.fold(name, msg[name])
            return
        except Exception:  # noqa: BLE001 - untrusted header text: any parser failure drops the header, not the mail
            del msg[name]
    log.warning("webhook: dropped a %s header that cannot be read", name)


def _attach(msg: EmailMessage, attachment: _Att) -> None:
    name = safe_name(attachment.filename, "attachment")
    content_type = _content_type(attachment.content_type, name)
    disposition = "inline" if (attachment.disposition or "").strip().lower() == "inline" else "attachment"
    cid = _content_id(attachment.content_id)
    if content_type == "message/rfc822":
        inner = BytesParser(policy=policy.default).parsebytes(attachment.data)
        msg.add_attachment(inner, disposition=disposition, filename=name, cid=cid)
        return
    maintype, subtype = content_type.split("/", 1)
    msg.add_attachment(
        attachment.data, maintype=maintype, subtype=subtype, disposition=disposition, filename=name, cid=cid
    )


def _content_type(declared: str | None, filename: str) -> str:
    """The declared type, or one guessed from the file name when the declared one says nothing."""
    content_type = (declared or "").split(";", 1)[0].strip().lower()
    valid = bool(_MEDIA_TYPE.fullmatch(content_type)) and not content_type.startswith("multipart/")
    if valid and content_type not in _GENERIC_TYPES:
        return content_type
    guess = getattr(_MIMETYPES, "guess_file_type", _MIMETYPES.guess_type)
    guessed = guess(filename)[0]
    return guessed or (content_type if valid else "application/octet-stream")


def _content_id(value: str | None) -> str | None:
    text = one_line(value or "", 250).strip("<>")
    return f"<{text}>" if text and " " not in text else None


def _rfc5322_date(value: str | None) -> str | None:
    """A date in RFC 5322 form with its offset kept (``-04:00`` would otherwise be read as UTC)."""
    text = one_line(value or "", 200)
    if not text:
        return None
    when: datetime | None
    try:
        when = parsedate_to_datetime(re.sub(r"([+-]\d{2}):(\d{2})\s*$", r"\1\2", text))
    except (TypeError, ValueError, IndexError):
        when = None
    if when is None:
        try:
            when = datetime.fromisoformat(text)
        except ValueError:
            return text
    return format_datetime(when if when.tzinfo else when.replace(tzinfo=UTC))


def _message_ids(value: str | None, *, single: bool = False) -> str | None:
    text = one_line(value or "", 8000)
    ids = re.findall(r"<[^<>\s]+>", text)
    if not ids:
        ids = [f"<{token.strip('<>')}>" for token in re.split(r"[\s,]+", text) if "@" in token]
    if not ids:
        return None
    return ids[0] if single else " ".join(ids)


def _address(name: str | None, addr: str | None) -> str | None:
    if not addr:
        return None
    if not name:
        return addr
    try:
        return str(Address(display_name=one_line(name, 200), addr_spec=addr.strip()))
    except Exception:  # noqa: BLE001 - an address the header registry refuses keeps its plain form
        return formataddr((one_line(name, 200), addr.strip()))


def _not_received(name: str | None) -> _Att:
    label = name or "attachment"
    log.warning("webhook: attachment %r came without content (stored by the mail service)", label)
    note = f"The mail service kept the attachment {label!r} and did not send its content with the mail.\n"
    return _Att(f"{label} (not received).txt", "text/plain", note.encode("utf-8"))


def _b64(content: object, name: str | None) -> bytes:
    if not isinstance(content, str):
        raise WebhookError(f"attachment {name!r}: content is not base64 text")
    compact = re.sub(r"\s+", "", content)
    compact += "=" * (-len(compact) % 4)
    try:
        return base64.b64decode(compact, validate=True)
    except (binascii.Error, ValueError):
        try:
            return base64.urlsafe_b64decode(compact)
        except (binascii.Error, ValueError):
            raise WebhookError(f"attachment {name!r}: content is not valid base64") from None


def _digest(parts: _Parts) -> str:
    h = hashlib.sha256()
    for value in (
        parts.sender,
        parts.to,
        parts.cc,
        parts.reply_to,
        parts.subject,
        parts.date,
        parts.message_id,
        parts.in_reply_to,
        parts.references,
        parts.delivered_to,
        parts.plain,
        parts.html,
    ):
        h.update((value or "").encode("utf-8", errors="surrogatepass") + b"\x00")
    for attachment in parts.attachments:
        h.update(
            f"{attachment.filename}\x00{attachment.content_type}\x00{attachment.disposition}\x00".encode(
                "utf-8", "replace"
            )
        )
        h.update(attachment.data)
    return h.hexdigest()[:24]


# --- small readers ------------------------------------------------------------------------------


def _provider(provider: str) -> str:
    name = (provider or "").strip().lower()
    if name not in _ADAPTERS:
        raise ConnectorConfigError(f"unknown webhook provider {provider!r}: use one of {', '.join(PROVIDERS)}")
    return name


def _text(value: object) -> str | None:
    if value is None or isinstance(value, (dict, list)):
        return None
    text = str(value)
    return text if text.strip() else None


def _first(value: object) -> str | None:
    if isinstance(value, list):
        return next((t for t in (_text(v) for v in value) if t), None)
    return _text(value)


def _joined(value: object, separator: str = ", ") -> str | None:
    if isinstance(value, list):
        texts = [t for t in (_text(v) for v in value) if t]
        return separator.join(texts) or None
    return _text(value)


def _items(value: object) -> list[dict[str, Any]]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _items_any(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def _json_value(text: str | None) -> Any:
    if not text:
        return None
    try:
        return json.loads(text)
    except ValueError:
        return None


def _ordered(files: dict[str, FileField], pattern: str) -> list[str]:
    """File fields in their numbered order (attachment-1, attachment-2, ...), any others after."""
    numbered = re.compile(pattern)

    def rank(key: str) -> tuple[int, int, str]:
        found = numbered.fullmatch(key)
        return (0, int(found.group(1)), "") if found else (1, 0, key)

    return sorted(files, key=rank)
