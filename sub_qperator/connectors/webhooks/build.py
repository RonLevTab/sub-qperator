"""The parts of a mail written as RFC 5322 bytes; the same parts always give the same bytes."""

from __future__ import annotations

import hashlib
import logging
import mimetypes
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import format_datetime, formataddr, getaddresses, parseaddr, parsedate_to_datetime

from sub_qperator.connectors.base import MIME_POLICY, WebhookError, one_line
from sub_qperator.mail import safe_name

log = logging.getLogger(__package__)  # records carry the package's name, as every module's do

GENERIC_TYPES = {
    "application/octet-stream",
    "binary/octet-stream",
    "application/x-octet-stream",
    "application/binary",
    "application/unknown",
    "application/force-download",
}
_MIMETYPES = mimetypes.MimeTypes()  # the built-in table only, not the Windows registry
_MEDIA_TYPE = re.compile(r"[a-z0-9][a-z0-9!#$&^_.+-]*/[a-z0-9][a-z0-9!#$&^_.+-]*")
_ADDRESS_HEADERS = {"From", "To", "Cc", "Reply-To", "Delivered-To"}


@dataclass
class FilePart:
    filename: str | None
    content_type: str | None
    data: bytes
    disposition: str | None = None
    content_id: str | None = None


@dataclass
class Parts:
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
    attachments: list[FilePart] = field(default_factory=list)


def build_message(parts: Parts) -> bytes:
    """The headers, the text and html bodies as alternatives, every attachment with its name."""
    if not any((parts.sender, parts.subject, parts.plain, parts.html, parts.attachments)):
        raise WebhookError("the payload holds no mail: no sender, subject, body or attachment")
    msg = EmailMessage(policy=MIME_POLICY)
    for name, value in _headers(parts):
        _set_header(msg, name, value)
    msg["MIME-Version"] = "1.0"
    _set_body(msg, parts)
    seed = _digest(parts)
    for i, part in enumerate(msg.walk()):
        if part.is_multipart():
            part.set_boundary(f"=_sub_qperator_{seed}_{i}")
    return msg.as_bytes()


def _headers(parts: Parts) -> list[tuple[str, str | None]]:
    return [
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


def _set_header(msg: EmailMessage, name: str, value: str | None) -> None:
    text = one_line(value or "", 8000 if name == "References" else 998)
    if not text:
        return
    candidates = [text]
    if name in _ADDRESS_HEADERS:
        candidates.append(_formatted(text) if text.isascii() else _named(text))
    for candidate in candidates:
        if candidate and _written(msg, name, candidate):
            return
    log.warning("webhook: dropped a %s header that cannot be read", name)


def _written(msg: EmailMessage, name: str, value: str) -> bool:
    """Whether the header is set as 7-bit text, non-ASCII only in names, where RFC 2047 allows it; else not set."""
    try:
        msg[name] = value
        header = msg[name]
        msg.policy.fold_binary(name, header)  # what as_bytes() writes; raises for text it cannot write
        valid = all(address.addr_spec.isascii() for address in getattr(header, "addresses", ()))
    except Exception:  # noqa: BLE001 - untrusted header text: any parser failure drops the header, not the mail
        valid = False
    if not valid:
        del msg[name]
    return valid


def _formatted(text: str) -> str:
    return ", ".join(formataddr(pair) for pair in getaddresses([text]) if pair[1])


def _named(text: str) -> str:
    """The mailboxes, a part with no address read as the start of the next one's name (``Müller, Anna <a@x>``)."""
    mailboxes: list[str] = []
    words: list[str] = []
    for part in _split_commas(text):
        name, addr = parseaddr(part)
        if "@" not in addr:
            words.append(part)
            continue
        if addr.isascii():  # a non-ASCII address fits no 7-bit header, so that mailbox is left out
            mailboxes.append(formataddr((", ".join([*words, name] if name else words), addr)))
        words = []
    return ", ".join(mailboxes)


def _split_commas(text: str) -> list[str]:
    """The text cut at each comma outside quotes and angle brackets, every part stripped."""
    parts: list[str] = []
    start, quoted, angled = 0, False, False
    for i, char in enumerate(text):
        if char == '"' and text[i - 1 : i] != "\\":
            quoted = not quoted
        elif char in "<>" and not quoted:
            angled = char == "<"
        elif char == "," and not (quoted or angled):
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return [part.strip() for part in parts if part.strip()]


def _set_body(msg: EmailMessage, parts: Parts) -> None:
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


def _attach(msg: EmailMessage, attachment: FilePart) -> None:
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
    if valid and content_type not in GENERIC_TYPES:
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


def _digest(parts: Parts) -> str:
    """A short hash of the parts that seeds the boundaries, so a retried webhook is the same mail."""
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
