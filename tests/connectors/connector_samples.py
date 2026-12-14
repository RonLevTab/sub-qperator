"""One made-up freight order mail, and the same mail as each provider's webhook would post it."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from email import policy
from email.message import EmailMessage

SENDER_NAME = "Anna Müller"
SENDER = "anna.mueller@acme.example"
FROM = f"{SENDER_NAME} <{SENDER}>"
TO = "orders@desk.example"
CC = "Ops Team <ops@acme.example>"
SUBJECT = "Transportauftrag 4711 – Abholung Köln → Genk"
DATE = "Tue, 08 Dec 2026 09:15:00 +0100"
MESSAGE_ID = "<4711.anna@acme.example>"
IN_REPLY_TO = "<4710.orders@desk.example>"
REFERENCES = "<4709.anna@acme.example> <4710.orders@desk.example>"
PLAIN = (
    "Guten Tag,\n\nbitte holen Sie am 10.12.2026 in Köln 24 Paletten (18.400 kg) ab.\n"
    "Lieferung nach Genk, Zeitfenster 08:00 bis 12:00.\n\nGrüße\nAnna Müller\n"
)
HTML = (
    "<html><body><p>Guten Tag,</p><p>bitte holen Sie am <b>10.12.2026</b> in Köln 24 Paletten "
    "(18.400 kg) ab.</p><p>Lieferung nach Genk.</p></body></html>"
)
PDF_NAME = "Auftrag 4711 Köln.pdf"
BOUNDARY = "----SubQperatorTestBoundary7MA4YWxkTrZu0gW"


def tiny_pdf(text: str = "Transportauftrag 4711") -> bytes:
    """A small, valid one-page PDF."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>"
        ),
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


PDF = tiny_pdf()
PDF_SHA = hashlib.sha256(PDF).hexdigest()


def canonical_raw(*, html_only: bool = False, subject: str = SUBJECT, message_id: str = MESSAGE_ID) -> bytes:
    """The mail as a mail client sends it: the reference every webhook must parse into."""
    msg = EmailMessage(policy=policy.SMTP)
    msg["From"] = FROM
    msg["To"] = TO
    msg["Cc"] = CC
    msg["Subject"] = subject
    msg["Date"] = DATE
    msg["Message-ID"] = message_id
    msg["In-Reply-To"] = IN_REPLY_TO
    msg["References"] = REFERENCES
    if html_only:
        msg.set_content(HTML, subtype="html")
    else:
        msg.set_content(PLAIN)
        msg.add_alternative(HTML, subtype="html")
    msg.add_attachment(PDF, maintype="application", subtype="pdf", filename=PDF_NAME)
    for i, part in enumerate(msg.walk()):  # fixed boundaries: the same arguments give the same bytes
        if part.is_multipart():
            part.set_boundary(f"=_sample_{i}_{hashlib.sha256(subject.encode()).hexdigest()[:12]}")
    return msg.as_bytes()


def multipart(
    fields: list[tuple[str, str | bytes]], files: list[tuple[str, str, str, bytes]] = ()
) -> tuple[bytes, str]:
    """A multipart/form-data body as a mail service posts it; filenames raw UTF-8, as browsers do."""
    out = bytearray()
    for name, value in fields:
        data = value.encode("utf-8") if isinstance(value, str) else value
        out += f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'.encode() + data + b"\r\n"
    for name, filename, content_type, data in files:
        head = (
            f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n"
        )
        out += head.encode("utf-8") + data + b"\r\n"
    out += f"--{BOUNDARY}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={BOUNDARY}"


def as_framework(fields: list[tuple[str, str | bytes]], files: list[tuple[str, str, str, bytes]] = ()):
    """The same form as a web framework hands it over: text fields and (filename, type, bytes) files."""
    form = {name: value if isinstance(value, str) else value.decode("utf-8") for name, value in fields}
    uploads = {name: (filename, content_type, data) for name, filename, content_type, data in files}
    return form, uploads


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


# --- the payloads -------------------------------------------------------------------------------------


def cloudmailin_json(*, html_only: bool = False) -> dict:
    return {
        "envelope": {
            "to": TO,
            "from": SENDER,
            "recipients": [TO],
            "helo_domain": "mail.acme.example",
            "remote_ip": "192.0.2.10",
            "spf": {"result": "pass", "domain": "acme.example"},
            "tls": True,
        },
        "headers": {
            "received": [
                "from mail.acme.example by mx.example; Tue, 08 Dec 2026 08:15:01 +0000",
                "by mail.acme.example",
            ],
            "date": DATE,
            "from": FROM,
            "to": TO,
            "cc": CC,
            "message_id": MESSAGE_ID,
            "in_reply_to": IN_REPLY_TO,
            "references": REFERENCES.split(),
            "subject": SUBJECT,
            "mime_version": "1.0",
        },
        "plain": None if html_only else PLAIN,
        "html": HTML,
        "reply_plain": None,
        "attachments": [
            {
                "content": b64(PDF),
                "file_name": PDF_NAME,
                "content_type": "application/pdf",
                "size": len(PDF),
                "disposition": "attachment",
            }
        ],
    }


def cloudmailin_raw_fields(raw: bytes) -> list[tuple[str, str | bytes]]:
    return [("envelope[to]", TO), ("envelope[from]", SENDER), ("envelope[remote_ip]", "192.0.2.10"), ("message", raw)]


def mailgun_fields(key: str | None = None, *, html_only: bool = False) -> tuple[list[tuple[str, str | bytes]], list]:
    timestamp, token = str(int(time.time())), "f2a8c5f8e2b14a3d9c7e6b5a4d3c2b1a0f9e8d7c6b5a4d3c2b"
    headers = [
        ["Received", "by mxa.mailgun.org"],
        ["Message-Id", MESSAGE_ID],
        ["In-Reply-To", IN_REPLY_TO],
        ["References", REFERENCES],
        ["Date", DATE],
        ["From", FROM],
        ["To", TO],
        ["Cc", CC],
        ["Subject", SUBJECT],
        ["Mime-Version", "1.0"],
    ]
    fields: list[tuple[str, str | bytes]] = [
        ("recipient", TO),
        ("sender", SENDER),
        ("from", FROM),
        ("subject", SUBJECT),
        ("To", TO),
        ("Cc", CC),
        ("Date", DATE),
        ("Message-Id", MESSAGE_ID),
        ("In-Reply-To", IN_REPLY_TO),
        ("References", REFERENCES),
        ("message-headers", json.dumps(headers)),
        ("body-html", HTML),
        ("stripped-html", HTML),
        ("attachment-count", "1"),
        ("timestamp", timestamp),
        ("token", token),
        ("signature", mailgun_signature(key or "unused", timestamp, token)),
    ]
    if not html_only:
        fields += [("body-plain", PLAIN), ("stripped-text", PLAIN)]
    return fields, [("attachment-1", PDF_NAME, "application/pdf", PDF)]


def mailgun_signature(key: str, timestamp: str, token: str) -> str:
    return hmac.new(key.encode(), (timestamp + token).encode(), hashlib.sha256).hexdigest()


def sendgrid_fields(*, html_only: bool = False) -> tuple[list[tuple[str, str | bytes]], list]:
    header_block = (
        "\r\n".join(
            [
                "Received: by mx0047p1mdw1.sendgrid.net with SMTP id abc",
                f"Date: {DATE}",
                f"From: {FROM}",
                f"To: {TO}",
                f"Cc: {CC}",
                f"Message-ID: {MESSAGE_ID}",
                f"In-Reply-To: {IN_REPLY_TO}",
                f"References: {REFERENCES}",
                "Subject: =?utf-8?q?Transportauftrag_4711_=E2=80=93_Abholung_K=C3=B6ln_=E2=86=92_Genk?=",
                "MIME-Version: 1.0",
            ]
        )
        + "\r\n"
    )
    fields: list[tuple[str, str | bytes]] = [
        ("headers", header_block),
        ("dkim", "{@acme.example : pass}"),
        ("to", TO),
        ("from", FROM),
        ("cc", CC),
        ("subject", SUBJECT),
        ("html", HTML),
        ("sender_ip", "192.0.2.10"),
        ("spam_score", "0.1"),
        ("envelope", json.dumps({"to": [TO], "from": SENDER})),
        (
            "charsets",
            json.dumps(
                {"to": "UTF-8", "from": "UTF-8", "cc": "UTF-8", "subject": "UTF-8", "html": "UTF-8", "text": "UTF-8"}
            ),
        ),
        ("SPF", "pass"),
        ("attachments", "1"),
        (
            "attachment-info",
            json.dumps({"attachment1": {"filename": PDF_NAME, "name": PDF_NAME, "type": "application/pdf"}}),
        ),
    ]
    if not html_only:
        fields.append(("text", PLAIN))
    return fields, [("attachment1", PDF_NAME, "application/pdf", PDF)]


def postmark_json(*, html_only: bool = False, raw: bytes | None = None) -> dict:
    payload = {
        "FromName": SENDER_NAME,
        "MessageStream": "inbound",
        "From": SENDER,
        "FromFull": {"Email": SENDER, "Name": SENDER_NAME, "MailboxHash": ""},
        "To": TO,
        "ToFull": [{"Email": TO, "Name": "", "MailboxHash": ""}],
        "Cc": CC,
        "CcFull": [{"Email": "ops@acme.example", "Name": "Ops Team", "MailboxHash": ""}],
        "OriginalRecipient": TO,
        "Subject": SUBJECT,
        "MessageID": "73e6d360-66eb-11e1-8e72-a8904824019b",
        "ReplyTo": "",
        "MailboxHash": "",
        "Date": "Tue, 8 Dec 2026 09:15:00 +01:00",
        "TextBody": "" if html_only else PLAIN,
        "HtmlBody": HTML,
        "StrippedTextReply": "",
        "Tag": "",
        "Headers": [
            {"Name": "X-Spam-Status", "Value": "No"},
            {"Name": "Message-ID", "Value": MESSAGE_ID},
            {"Name": "In-Reply-To", "Value": IN_REPLY_TO},
            {"Name": "References", "Value": REFERENCES},
        ],
        "Attachments": [
            {
                "Name": PDF_NAME,
                "Content": b64(PDF),
                "ContentType": "application/pdf",
                "ContentLength": len(PDF),
                "ContentID": "",
            }
        ],
    }
    if raw is not None:
        payload["RawEmail"] = raw.decode("utf-8")
    return payload
