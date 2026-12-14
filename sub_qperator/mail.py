"""Raw MIME to ``Mail``: the one parser behind every connector (IMAP, webhooks, folder, upload).

Text parts and forwarded messages become the body; PDFs and images are kept as bytes and go to
Savant as file parts; CSV, JSON, XML and plain-text attachments are read inline.
"""

from __future__ import annotations

import hashlib
import html
import re
from collections.abc import Iterator
from datetime import UTC, datetime
from email import policy
from email.message import EmailMessage, Message
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime

from sub_qperator.files import safe_name
from sub_qperator.types import Attachment, Mail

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


def html_to_text(markup: str) -> str:
    text = re.sub(r"(?is)<(script|style|head)[^>]*>.*?</\1>", " ", markup)
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</h\d>|</li>", "\n", text)
    text = re.sub(r"(?i)</t[dh]>", " | ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t\u00a0]+", " ", text)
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


def _leaves(message: Message, depth: int = 0) -> Iterator[str | Message]:
    """The parts that are read, in reading order; a forwarded message (two levels deep) opens with its header."""
    if message.get_content_type() == "message/rfc822" and depth < 2:
        inner = message.get_payload()
        inner = inner[0] if isinstance(inner, list) else inner
        yield (
            "\n---------- Forwarded message ----------\n"
            f"From: {inner.get('From', '')}\nDate: {inner.get('Date', '')}\n"
            f"Subject: {inner.get('Subject', '')}\nTo: {inner.get('To', '')}\n"
        )
        yield from _leaves(inner, depth + 1)
    elif message.is_multipart():
        for part in _shown(message):
            yield from _leaves(part, depth)
    else:
        yield message


def _shown(message: Message) -> list[Message]:
    """All parts of a multipart; of an alternative only one, the plain text if there is one."""
    parts = message.get_payload()
    if message.get_content_subtype() != "alternative":
        return parts
    plain = [p for p in parts if p.get_content_type() == "text/plain"]
    return [plain[0] if plain else parts[-1]]


def _body_text(part: Message) -> str | None:
    """The text of an inline text part; None for an attachment."""
    disposition = (part.get_content_disposition() or "").lower()
    ctype = part.get_content_type()
    if disposition == "attachment" or part.get_filename() or ctype not in ("text/plain", "text/html"):
        return None
    text = _lines(_text_of(part))
    return html_to_text(text) if ctype == "text/html" else text


def _attachment(part: Message, n: int) -> tuple[Attachment, bytes]:
    payload = part.get_payload(decode=True) or b""
    if not isinstance(payload, bytes):
        payload = str(payload).encode("utf-8")
    name = safe_name(part.get_filename(), f"attachment-{n}")
    lower = name.lower()
    suffix = lower[lower.rfind("."):] if "." in lower else ""
    ctype = part.get_content_type()
    if ctype not in (*TEXT_TYPES, "text/html", *MODEL_TYPES, XLSX) and suffix in BY_SUFFIX:
        ctype = BY_SUFFIX[suffix]  # mail clients often send files as application/octet-stream
    attachment = Attachment(filename=name, content_type=ctype, size=len(payload),
                            sha256=hashlib.sha256(payload).hexdigest(), text=_inline_text(ctype, suffix, payload),
                            to_model=ctype in MODEL_TYPES)
    return attachment, payload


def _inline_text(ctype: str, suffix: str, payload: bytes) -> str | None:
    """An attachment Savant is shown as text: plain text, HTML or a workbook."""
    if ctype in TEXT_TYPES or suffix in TEXT_SUFFIXES:
        return _lines(payload.decode("utf-8", errors="replace"))[:MAX_INLINE_TEXT]
    if ctype == "text/html":
        return html_to_text(_lines(payload.decode("utf-8", errors="replace")))[:MAX_INLINE_TEXT]
    if ctype == XLSX:
        try:
            return xlsx_to_text(payload)
        except Exception as exc:  # noqa: BLE001 - a broken workbook must not lose the mail
            return f"(this workbook could not be read: {type(exc).__name__})"
    return None


def _contents(message: Message) -> tuple[list[str], list[Attachment], dict[str, bytes]]:
    """The body's texts, the attachments, and the bytes of those Savant reads itself."""
    body: list[str] = []
    attachments: list[Attachment] = []
    blobs: dict[str, bytes] = {}
    for leaf in _leaves(message):
        text = leaf if isinstance(leaf, str) else _body_text(leaf)
        if text is not None:
            body.append(text)
            continue
        attachment, payload = _attachment(leaf, len(attachments) + 1)
        attachments.append(attachment)
        if attachment.to_model:
            blobs[attachment.sha256] = payload
    return body, attachments, blobs


def parse_mime(raw: bytes, connector: str = "upload") -> tuple[Mail, dict[str, bytes]]:
    """A raw RFC 5322 message as a ``Mail`` and the bytes of the attachments Savant reads itself."""
    message: EmailMessage = BytesParser(policy=policy.default).parsebytes(raw)  # type: ignore[assignment]
    body, attachments, blobs = _contents(message)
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
