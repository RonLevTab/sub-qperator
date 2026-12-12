"""Where an approved order goes, and the reply to the customer.

``deliver`` (kinds ``outbox`` and ``http``) returns a ``DeliveryResult``: a failure to write or to reach
the target is ``ok=False`` with the reason; a connector set up wrong raises ``ConnectorConfigError``.

- ``outbox``: every file written to ``path`` (one subfolder per order with ``per_order``), each through a
  temporary ``.tmp`` file and ``os.replace``, so a reader never sees half a file.
- ``http``: one JSON POST ``{event, order_no, values, files: [{filename, media_type, content_base64}]}`` to
  ``url``, signed ``X-ContextDesk-Signature: sha256=<hex HMAC of the body>`` with secret ``signing_key``;
  optional secret ``token`` sent as ``Authorization: Bearer``. ``timeout`` 20 s, ``attempts`` 3, with
  backoff on 5xx, 429 and network errors. ``X-ContextDesk-Delivery`` is the same on every attempt.

``send_reply`` (kind ``smtp``): settings ``host``, ``port`` (587), ``security`` (``starttls``, ``ssl``, or
``none`` for a local test server; ``ssl`` by default on port 465), ``username``, ``from``, ``reply_to``,
``timeout`` (20 s), ``ca_file``; secret ``password`` or OAuth2 (XOAUTH2, see ``oauth``).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import smtplib
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from datetime import time as clock
from decimal import Decimal
from email.message import EmailMessage
from email.utils import format_datetime, getaddresses, make_msgid, parseaddr
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

import httpx

from contextdesk.connectors.base import (
    MIME_POLICY,
    ConnectorConfigError,
    ConnectorError,
    bool_setting,
    guard_plaintext,
    int_setting,
    one_line,
    optional_secret,
    required_text,
    secret,
    text_setting,
    tls_context,
)
from contextdesk.connectors.oauth import access_token, xoauth2
from contextdesk.types import ConnectorDef

if TYPE_CHECKING:
    from contextdesk.render import RenderedFile

log = logging.getLogger(__name__)

EVENT = "order.approved"
HTTP_TIMEOUT_S = 20
BACKOFF_S = 1.0
_UNSAFE = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]+')
_RESERVED = re.compile(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$")


@dataclass
class DeliveryResult:
    ok: bool
    target: str
    detail: str
    paths: list[str] = field(default_factory=list)


def deliver(defn: ConnectorDef, files: list[RenderedFile], *, order_no: str, payload: dict) -> DeliveryResult:
    """Send an approved order's files to an outbox folder or an HTTP endpoint."""
    if defn.kind == "outbox":
        return _outbox(defn, files, order_no)
    if defn.kind == "http":
        return _http(defn, files, order_no, payload)
    raise ConnectorConfigError(f"connector {defn.name!r} is a {defn.kind} connector: deliver takes outbox or http")


# --- outbox ---------------------------------------------------------------------------------------


def _outbox(defn: ConnectorDef, files: list[RenderedFile], order_no: str) -> DeliveryResult:
    root = Path(required_text(defn, "path")).expanduser()
    target = root / safe_filename(order_no, "order") if bool_setting(defn, "per_order", False) else root
    written: list[str] = []
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return DeliveryResult(False, str(target), f"cannot create the folder: {exc.strerror or exc}")
    taken: set[str] = set()
    for file in files:
        name = _unique(safe_filename(file.filename, "file"), taken)
        final = target / name
        try:
            _write_atomic(final, _bytes(file.content))
        except OSError as exc:
            return DeliveryResult(False, str(target), f"could not write {name}: {exc.strerror or exc}", written)
        written.append(str(final))
    detail = f"wrote {len(written)} file(s)" if written else "no files to write"
    return DeliveryResult(True, str(target), detail, written)


def _write_atomic(final: Path, data: bytes) -> None:
    fd, tmp = tempfile.mkstemp(dir=final.parent, prefix=f".{final.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, final)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def safe_filename(name: str, fallback: str) -> str:
    """A plain, visible file name: separators become ``_``, no characters Windows refuses, no device names."""
    cleaned = _UNSAFE.sub("_", name or "").strip().lstrip(".").rstrip(". ")
    if not cleaned.strip("_"):
        return fallback
    if _RESERVED.match(cleaned):
        cleaned = "_" + cleaned
    return cleaned[:200]


def _unique(name: str, taken: set[str]) -> str:
    candidate, n = name, 2
    stem, dot, suffix = name.rpartition(".")
    while candidate.lower() in taken:
        candidate = f"{stem}-{n}.{suffix}" if dot and stem else f"{name}-{n}"
        n += 1
    taken.add(candidate.lower())
    return candidate


# --- http -----------------------------------------------------------------------------------------


def _http(defn: ConnectorDef, files: list[RenderedFile], order_no: str, payload: dict) -> DeliveryResult:
    url = required_text(defn, "url")
    if urlsplit(url).scheme not in ("http", "https") or not urlsplit(url).hostname:
        raise ConnectorConfigError(f"connector {defn.name!r}: url must be an http or https address")
    key = secret(defn, "signing_key")
    token = optional_secret(defn, "token")
    timeout = int_setting(defn, "timeout", HTTP_TIMEOUT_S, low=1, high=300)
    attempts = int_setting(defn, "attempts", 3, low=1, high=10)
    document = {
        "event": EVENT,
        "order_no": order_no,
        "values": payload,
        "files": [
            {
                "filename": file.filename,
                "media_type": file.media_type,
                "content_base64": base64.b64encode(_bytes(file.content)).decode("ascii"),
            }
            for file in files
        ],
    }
    body = json.dumps(document, ensure_ascii=False, separators=(",", ":"), default=_json_value).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "ContextDesk",
        "X-ContextDesk-Event": EVENT,
        "X-ContextDesk-Delivery": str(uuid.uuid4()),
        "X-ContextDesk-Signature": "sha256=" + hmac.new(key.encode("utf-8"), body, hashlib.sha256).hexdigest(),
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    shown = _shown_url(url)
    last = ""
    with _new_client(timeout) as client:
        for attempt in range(1, attempts + 1):
            wait = BACKOFF_S * 2 ** (attempt - 1)
            try:
                response = client.post(url, content=body, headers=headers)
            except httpx.HTTPError as exc:
                last = f"{type(exc).__name__} (no response)"
            else:
                if 200 <= response.status_code < 300:
                    return DeliveryResult(True, shown, f"HTTP {response.status_code}")
                last = f"HTTP {response.status_code} {_snippet(response.text)}".strip()
                if response.status_code != 429 and response.status_code < 500:
                    return DeliveryResult(False, shown, last)
                wait = max(wait, min(_retry_after(response), 30.0))
            if attempt < attempts:
                log.warning("delivery %s to %s: %s, attempt %d of %d", order_no, shown, last, attempt, attempts)
                _sleep(wait)
    return DeliveryResult(False, shown, f"{last}, after {attempts} attempt(s)")


def _new_client(timeout: float) -> httpx.Client:
    return httpx.Client(timeout=timeout, follow_redirects=False)


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def _retry_after(response: httpx.Response) -> float:
    value = response.headers.get("retry-after", "")
    return float(value) if value.strip().isdigit() else 0.0


def _shown_url(url: str) -> str:
    """The address without credentials or query (where a token may sit), for results and logs."""
    parts = urlsplit(url)
    port = f":{parts.port}" if parts.port else ""
    return f"{parts.scheme}://{parts.hostname}{port}{parts.path}"


def _snippet(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()[:200]


def _json_value(value: Any) -> Any:
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, clock):
        return value.strftime("%H:%M")
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, bytes):
        return base64.b64encode(value).decode("ascii")
    if isinstance(value, set | frozenset | tuple):
        return list(value)
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return str(value)


def _bytes(content: str | bytes) -> bytes:
    return content.encode("utf-8") if isinstance(content, str) else bytes(content)


# --- smtp reply -----------------------------------------------------------------------------------


def send_reply(defn: ConnectorDef, *, to: str, subject: str, text: str, in_reply_to: str | None) -> None:
    """Send a plain text reply to the customer, threaded under the mail it answers."""
    if defn.kind != "smtp":
        raise ConnectorConfigError(f"connector {defn.name!r} is a {defn.kind} connector: send_reply takes smtp")
    host = required_text(defn, "host")
    port = int_setting(defn, "port", 587, low=1, high=65535)
    security = (text_setting(defn, "security") or ("ssl" if port == 465 else "starttls")).lower()
    if security not in ("starttls", "ssl", "none"):
        raise ConnectorConfigError(f"connector {defn.name!r}: security is starttls, ssl or none")
    sender = required_text(defn, "from")
    envelope_from = parseaddr(sender)[1]
    if "@" not in envelope_from:
        raise ConnectorConfigError(f"connector {defn.name!r}: from must be an email address")
    username = text_setting(defn, "username")
    timeout = int_setting(defn, "timeout", HTTP_TIMEOUT_S, low=1, high=300)
    if any(c in to for c in "\r\n"):
        raise ValueError("a recipient address cannot contain a line break")
    recipients = [addr for _, addr in getaddresses([to]) if "@" in addr]
    if not recipients:
        raise ValueError(f"no recipient address in {to!r}")

    message = EmailMessage(policy=MIME_POLICY)
    message["From"] = sender
    message["To"] = one_line(to)
    message["Subject"] = one_line(subject)
    message["Date"] = format_datetime(datetime.now(UTC))
    message["Message-ID"] = make_msgid(domain=envelope_from.rpartition("@")[2])
    reply_to = text_setting(defn, "reply_to")
    if reply_to:
        message["Reply-To"] = one_line(reply_to)
    thread = " ".join(re.findall(r"<[^<>\s]+>", in_reply_to or "")) or None
    if thread:
        message["In-Reply-To"] = thread
        message["References"] = thread
    message.set_content(text)

    token = access_token(defn)
    password = None if token else optional_secret(defn, "password")
    if (token or password) and not username:
        raise ConnectorConfigError(f"connector {defn.name!r}: a password or token needs the setting username")
    guard_plaintext(defn, host, security != "none", sends_credentials=bool(token or password))
    try:
        if security == "ssl":
            smtp: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=timeout, context=tls_context(defn))
        else:
            smtp = smtplib.SMTP(host, port, timeout=timeout)
        with smtp:
            smtp.ehlo()
            if security == "starttls":
                smtp.starttls(context=tls_context(defn))
                smtp.ehlo()
            if token and username:
                answer = xoauth2(username, token)
                smtp.auth("XOAUTH2", lambda challenge=None: answer if challenge is None else "")
            elif password and username:
                smtp.login(username, password)
            refused = smtp.send_message(message, from_addr=envelope_from, to_addrs=recipients)
    except (smtplib.SMTPException, OSError) as exc:
        raise ConnectorError(f"SMTP {host}:{port}: {type(exc).__name__}: {exc}"[:400]) from exc
    if refused:
        log.warning("reply by %s: the server refused %d of %d recipient(s)", defn.name, len(refused), len(recipients))
    log.info("reply sent by %s to %d recipient(s)", defn.name, len(recipients) - len(refused))
