"""Mail in from any source to a stored mail and a received order; a mail seen before is not stored twice."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from datetime import UTC, datetime
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import format_datetime
from pathlib import Path
from typing import Any

from sub_qperator.app.models import StoredMail
from sub_qperator.app.repositories.files import MailFiles, SetupFiles
from sub_qperator.app.repositories.mails import MailRepo
from sub_qperator.app.repositories.orders import OrderRepo
from sub_qperator.app.schemas import MailCreated
from sub_qperator.app.shared.errors import Invalid, NotFound, Unauthorized
from sub_qperator.app.shared.logging import logger
from sub_qperator.connectors import (
    MAX_MESSAGE_BYTES,
    ConnectorConfigError,
    MailSource,
    WebhookError,
    build_source,
    verify_webhook,
    webhook_to_mime,
)
from sub_qperator.mail import BY_SUFFIX, parse_mime, parse_text
from sub_qperator.types import ConnectorDef, Mail, Profile

log = logger("ingest")

PULL_KINDS = ("imap", "folder", "graph", "gmail")
DOCUMENTS = {**BY_SUFFIX, ".csv": "text/csv", ".tsv": "text/tab-separated-values", ".json": "application/json",
             ".xml": "application/xml", ".md": "text/markdown"}


def is_pasted(filename: str) -> bool:
    return filename.lower().endswith(".txt")


def read_file(data: bytes, filename: str) -> tuple[Mail, dict[str, bytes]]:
    """A mail file as a ``Mail`` and the attachments Savant reads itself: ``.txt`` is pasted text, else MIME."""
    if is_pasted(filename):
        return parse_text(data.decode("utf-8", errors="replace")), {}
    return parse_mime(data, connector="upload")


def as_mail(data: bytes, filename: str, at: datetime) -> bytes:
    """A document added on its own, wrapped as a mail that carries it, so it takes the mail's path."""
    msg = EmailMessage()
    msg["From"] = "Operator <operator@desk.invalid>"
    msg["Subject"] = filename
    msg["Date"] = format_datetime(at)
    msg["Message-ID"] = f"<{hashlib.sha256(data).hexdigest()}@document.sub-qperator>"
    msg.set_content(f"The order is in the attached file {filename}.")
    maintype, _, subtype = DOCUMENTS[Path(filename).suffix.lower()].partition("/")
    msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)
    return msg.as_bytes()


def typed_text(profile: Profile, values: dict[str, str], note: str, at: datetime) -> str:
    """An order typed by hand, as the mail Savant reads: one line per typed field, then the note."""
    unknown = sorted(set(values) - {f.key for f in profile.fields})
    if unknown:
        raise Invalid(f"No such fields: {', '.join(unknown)}.")
    lines = [f"{f.label}: {values[f.key].strip()}" for f in profile.fields if values.get(f.key, "").strip()]
    if not lines and not note.strip():
        raise Invalid("Type at least one field or a note.")
    head = ["From: Operator", "Subject: Order typed by hand", f"Date: {format_datetime(at)}", "", "Typed by the operator at the desk."]
    return "\n".join([*head, *lines, *(["", note.strip()] if note.strip() else [])])


def attachment_bytes(raw: bytes, mail: Mail, blobs: dict[str, bytes]) -> dict[str, bytes]:
    """Every attachment's bytes under its sha256, so the review page can show the file itself."""
    found = dict(blobs)
    wanted = {a.sha256 for a in mail.attachments} - found.keys()
    if wanted:
        for part in BytesParser(policy=policy.default).parsebytes(raw).walk():
            payload = None if part.is_multipart() else part.get_payload(decode=True)
            if isinstance(payload, bytes) and (digest := hashlib.sha256(payload).hexdigest()) in wanted:
                found[digest] = payload
    return found


class Ingest:
    def __init__(self, *, mails: MailRepo, orders: OrderRepo, files: MailFiles, setup: SetupFiles,
                 tx: Callable[[], Any], wake: Callable[[], None],
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self.mails = mails
        self.orders = orders
        self.files = files
        self.setup = setup
        self.tx = tx
        self.wake = wake
        self.clock = clock
        self.verify = verify_webhook
        self.to_mime = webhook_to_mime
        self.build_source = build_source
        self._sources: dict[str, tuple[str, MailSource]] = {}

    def raw(self, raw: bytes, *, connector: str = "upload", ref: str | None = None) -> MailCreated:
        _check_size(raw)
        sha = hashlib.sha256(raw).hexdigest()
        if (known := self.mails.find(sha, None)) is not None:
            return self._duplicate(known)
        mail, blobs = parse_mime(raw, connector=connector)
        if mail.message_id and (known := self.mails.find(sha, mail.message_id)) is not None:
            return self._duplicate(known)
        return self._store(mail, raw, "raw.eml", sha, attachment_bytes(raw, mail, blobs), ref)

    def text(self, text: str, *, sender: str = "", subject: str = "", connector: str = "paste") -> MailCreated:
        raw = text.encode("utf-8")
        _check_size(raw)
        sha = hashlib.sha256(raw).hexdigest()
        if (known := self.mails.find(sha, None)) is not None:
            return self._duplicate(known)
        return self._store(parse_text(text, sender, subject, connector), raw, "raw.txt", sha, {}, None)

    def typed(self, values: dict[str, str], note: str = "") -> MailCreated:
        return self.text(typed_text(self.setup.profile(), values, note, self.clock()), connector="typed")

    def upload(self, data: bytes, filename: str) -> MailCreated:
        if is_pasted(filename):
            return self.text(data.decode("utf-8", errors="replace"))
        if Path(filename).suffix.lower() in DOCUMENTS:
            return self.raw(as_mail(data, filename, self.clock()), connector="document", ref=filename)
        return self.raw(data, connector="upload", ref=filename)

    def webhook(self, name: str, *, headers: dict[str, str], body: bytes, content_type: str,
                query: dict[str, str]) -> MailCreated:
        """A webhook's request, checked against its connector's secret; the provider's format read from the body."""
        defn = next((c for c in self.setup.connectors() if c.kind == "webhook" and c.name == name and c.enabled), None)
        if defn is None:
            raise NotFound(f"No webhook is set up under the name {name!r}.")
        provider = str(defn.settings.get("provider", "raw"))
        try:
            trusted = self.verify(provider, defn, headers=headers, body=body, form=query)
        except ConnectorConfigError as exc:
            log.error("webhook %s cannot check requests: %s", name, exc)
            trusted = False
        if not trusted:
            raise Unauthorized("The webhook's credentials do not match.")
        try:
            raw = self.to_mime(provider, body=body, content_type=content_type, form=query)
        except (WebhookError, ConnectorConfigError) as exc:
            raise Invalid(f"The webhook's payload holds no readable mail: {exc}") from exc
        return self.raw(raw, connector=name)

    def poll(self) -> int:
        """Poll every enabled mailbox once; the number of new mails."""
        new = 0
        wanted = {c.name: c for c in self.setup.connectors() if c.enabled and c.kind in PULL_KINDS}
        for name in set(self._sources) - set(wanted):
            _close(self._sources.pop(name)[1])
        for name, defn in wanted.items():
            try:
                new += self._poll(self._source(defn))
            except Exception as exc:  # noqa: BLE001 - one broken mailbox must not stop the others
                log.warning("polling %s failed: %s", name, exc)
        return new

    def _source(self, defn: ConnectorDef) -> MailSource:
        """One live source per connector, kept between polls (a folder only hands out files that stood still)."""
        signature = defn.model_dump_json()
        held = self._sources.get(defn.name)
        if held is None or held[0] != signature:
            if held is not None:
                _close(held[1])
            held = (signature, self.build_source(defn))
            self._sources[defn.name] = held
        return held[1]

    def _poll(self, source: MailSource) -> int:
        new = 0
        for item in source.poll():
            try:
                result = self.raw(item.raw, connector=item.connector, ref=item.ref)
            except Exception:  # an unreadable message is set aside, the rest go on
                log.exception("could not store %s from %s", item.ref, item.connector)
                source.ack(item, False)
                continue
            source.ack(item, True)
            new += not result.duplicate
        return new

    def _store(self, mail: Mail, raw: bytes, name: str, sha: str, parts: dict[str, bytes],
               ref: str | None) -> MailCreated:
        path = self.files.save(mail.id, raw, name, parts)
        mail = mail.model_copy(update={"attachments": [
            a.model_copy(update={"path": f"mails/{mail.id}/{a.sha256}" if a.sha256 in parts else None})
            for a in mail.attachments
        ]})
        stored = StoredMail(id=mail.id, connector=mail.connector, ref=ref, sha256=sha, raw_path=path, mail=mail,
                            created_at=self.clock())
        with self.tx():
            if not self.mails.add(stored):
                known = self.mails.find(sha, None)
                assert known is not None
                return self._duplicate(known)
            order_id = self.orders.add(mail.id)
        self.wake()
        return MailCreated(mail_id=mail.id, order_id=order_id)

    def _duplicate(self, known: StoredMail) -> MailCreated:
        order = self.orders.for_mail(known.id)
        return MailCreated(mail_id=known.id, order_id=order.id if order else 0, duplicate=True)


def _check_size(raw: bytes) -> None:
    if len(raw) > MAX_MESSAGE_BYTES:
        raise Invalid(f"The mail is {len(raw):,} bytes; the limit is {MAX_MESSAGE_BYTES:,}.")


def _close(source: MailSource) -> None:
    close = getattr(source, "close", None)
    if callable(close):
        close()
