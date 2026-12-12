"""Raw MIME to ``Mail``: the one parser behind every connector (IMAP, webhooks, folder, upload).

Text parts and forwarded messages become the body; PDFs and images are kept as bytes and go to
Savant as file parts; CSV, JSON, XML and plain-text attachments are read inline.
"""

from __future__ import annotations

import hashlib
import html
import re
from datetime import UTC, datetime
from email import policy
from email.message import EmailMessage, Message
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime

from contextdesk.types import Attachment, Mail

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MODEL_TYPES = ("application/pdf", "image/png", "image/jpeg", "image/webp", "application/msword", DOCX)
TEXT_TYPES = ("text/plain", "text/csv", "text/tab-separated-values", "application/json", "text/xml", "application/xml", "text/markdown")
MAX_INLINE_TEXT = 200_000
BY_SUFFIX = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
             ".webp": "image/webp", ".doc": "application/msword", ".docx": DOCX, ".xlsx": XLSX}
TEXT_SUFFIXES = (".csv", ".txt", ".json", ".xml", ".md", ".tsv")


def _lines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def xlsx_to_text(payload: bytes) -> str:
    """Each sheet as CSV under its name; SubQ does not read Excel files itself."""
    import csv
    import io

    from openpyxl import load_workbook

    book = load_workbook(io.BytesIO(payload), read_only=True, data_only=True)
    parts = []
    for sheet in book.worksheets:
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        for row in sheet.iter_rows(values_only=True):
            if any(cell not in (None, "") for cell in row):
                writer.writerow(["" if cell is None else cell for cell in row])
        parts.append(f"--- sheet {sheet.title} ---\n{out.getvalue().strip()}")
    return "\n\n".join(parts)[:MAX_INLINE_TEXT]


def safe_name(name: str | None, fallback: str) -> str:
    cleaned = re.sub(r"[\x00-\x1f\x7f/\\]+", " ", name or "").strip()
    return re.sub(r"\s+", " ", cleaned)[:200] or fallback


def html_to_text(markup: str) -> str:
    text = re.sub(r"(?is)<(script|style|head)[^>]*>.*?</\1>", " ", markup)
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</h\d>|</li>", "\n", text)
    text = re.sub(r"(?i)</t[dh]>", " | ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t ]+", " ", text)
    return re.sub(r"\n\s*\n\s*\n+", "\n\n", text).strip()


def _addresses(values: list[str]) -> list[str]:
    return [f"{name} <{addr}>" if name else addr for name, addr in getaddresses(values) if addr]


def _date(message: Message) -> datetime:
    raw = message.get("Date")
    if raw:
        try:
            when = parsedate_to_datetime(str(raw))
            return when if when.tzinfo else when.replace(tzinfo=UTC)
        except (TypeError, ValueError):
            pass
    return datetime.now(UTC)


def _text_of(part: Message) -> str:
    try:
        content = part.get_content()  # type: ignore[attr-defined]
    except (LookupError, AttributeError, UnicodeDecodeError):
        payload = part.get_payload(decode=True) or b""
        content = payload.decode("utf-8", errors="replace") if isinstance(payload, bytes) else str(payload)
    return content if isinstance(content, str) else content.decode("utf-8", errors="replace")


def _walk(message: Message, body: list[str], attachments: list[Attachment], blobs: dict[str, bytes], depth: int = 0) -> None:
    if message.get_content_type() == "message/rfc822" and depth < 2:
        inner = message.get_payload()
        inner_msg = inner[0] if isinstance(inner, list) else inner
        body.append(
            "\n---------- Forwarded message ----------\n"
            f"From: {inner_msg.get('From', '')}\nDate: {inner_msg.get('Date', '')}\n"
            f"Subject: {inner_msg.get('Subject', '')}\nTo: {inner_msg.get('To', '')}\n"
        )
        _walk(inner_msg, body, attachments, blobs, depth + 1)
        return
    if message.is_multipart():
        subtype = message.get_content_subtype()
        parts = message.get_payload()
        if subtype == "alternative":
            plain = [p for p in parts if p.get_content_type() == "text/plain"]
            chosen = plain[0] if plain else parts[-1]
            _walk(chosen, body, attachments, blobs, depth)
            return
        for part in parts:
            _walk(part, body, attachments, blobs, depth)
        return
    ctype = message.get_content_type()
    disposition = (message.get_content_disposition() or "").lower()
    filename = message.get_filename()
    if disposition != "attachment" and not filename and ctype in ("text/plain", "text/html"):
        text = _lines(_text_of(message))
        body.append(html_to_text(text) if ctype == "text/html" else text)
        return
    payload = message.get_payload(decode=True) or b""
    if not isinstance(payload, bytes):
        payload = str(payload).encode("utf-8")
    digest = hashlib.sha256(payload).hexdigest()
    name = safe_name(filename, f"attachment-{len(attachments) + 1}")
    lower = name.lower()
    suffix = lower[lower.rfind("."):] if "." in lower else ""
    if ctype not in (*TEXT_TYPES, "text/html", *MODEL_TYPES, XLSX) and suffix in BY_SUFFIX:
        ctype = BY_SUFFIX[suffix]  # mail clients often send files as application/octet-stream
    text = None
    if ctype in TEXT_TYPES or suffix in TEXT_SUFFIXES:
        text = _lines(payload.decode("utf-8", errors="replace"))[:MAX_INLINE_TEXT]
    elif ctype == "text/html":
        text = html_to_text(_lines(payload.decode("utf-8", errors="replace")))[:MAX_INLINE_TEXT]
    elif ctype == XLSX:
        try:
            text = xlsx_to_text(payload)
        except Exception as exc:  # noqa: BLE001 - a broken workbook must not lose the mail
            text = f"(this workbook could not be read: {type(exc).__name__})"
    to_model = ctype in MODEL_TYPES
    if to_model:
        blobs[digest] = payload
    attachments.append(
        Attachment(filename=name, content_type=ctype, size=len(payload), sha256=digest, text=text, to_model=to_model)
    )


def parse_mime(raw: bytes, connector: str = "upload") -> tuple[Mail, dict[str, bytes]]:
    """A raw RFC 5322 message as a ``Mail`` and the bytes of the attachments Savant reads itself."""
    message: EmailMessage = BytesParser(policy=policy.default).parsebytes(raw)  # type: ignore[assignment]
    body: list[str] = []
    attachments: list[Attachment] = []
    blobs: dict[str, bytes] = {}
    _walk(message, body, attachments, blobs)
    message_id = (message.get("Message-ID") or "").strip() or None
    references = re.findall(r"<[^>]+>", str(message.get("References") or ""))
    mail = Mail(
        id=hashlib.sha256(raw).hexdigest()[:16],
        message_id=message_id,
        in_reply_to=(str(message.get("In-Reply-To") or "").strip() or None),
        references=references,
        sender=", ".join(_addresses([str(message.get("From", ""))])) or str(message.get("From", "")),
        to=_addresses([str(v) for v in message.get_all("To", [])]),
        cc=_addresses([str(v) for v in message.get_all("Cc", [])]),
        subject=str(message.get("Subject", "")),
        received_at=_date(message),
        body="\n".join(part.strip("\n") for part in body if part.strip()),
        attachments=attachments,
        connector=connector,
    )
    return mail, blobs


def parse_text(text: str, sender: str = "", subject: str = "", connector: str = "paste") -> Mail:
    """A pasted mail: plain text with optional header lines at the top."""
    headers: dict[str, str] = {}
    lines = text.splitlines()
    while lines and re.match(r"^(From|To|Subject|Date|Cc):\s", lines[0], re.IGNORECASE):
        key, _, value = lines.pop(0).partition(":")
        headers[key.lower()] = value.strip()
    received = datetime.now(UTC)
    if "date" in headers:
        try:
            received = parsedate_to_datetime(headers["date"])
        except (TypeError, ValueError):
            pass
    return Mail(
        id=hashlib.sha256(text.encode("utf-8")).hexdigest()[:16],
        sender=headers.get("from", sender) or "unknown",
        to=[headers["to"]] if "to" in headers else [],
        subject=headers.get("subject", subject),
        received_at=received if received.tzinfo else received.replace(tzinfo=UTC),
        body="\n".join(lines).strip(),
        connector=connector,
    )
