"""Write one RFC 5322 message: text/plain, an html alternative when there is one, and attached files."""

from __future__ import annotations

import hashlib
from datetime import datetime
from email import policy
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import format_datetime


def address(name: str, email: str) -> Address:
    local, _, domain = email.partition("@")
    return Address(display_name=name, username=local, domain=domain)


def message_bytes(*, sender: Address, to: list[Address], cc: list[Address], date: datetime, subject: str,
                  message_id: str, plain: str, html: str = "", in_reply_to: str = "",
                  attachments: tuple[tuple[str, str, bytes], ...] = ()) -> bytes:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to
    if cc:
        msg["Cc"] = cc
    msg["Date"] = format_datetime(date)
    msg["Subject"] = subject
    msg["Message-ID"] = message_id
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to
    msg.set_content(plain, cte="8bit")
    if html:
        msg.add_alternative(html, subtype="html", cte="8bit")
        msg.set_boundary("==" + hashlib.sha256(message_id.encode()).hexdigest()[:24] + "==")
    for name, mime, data in attachments:
        maintype, _, subtype = mime.partition("/")
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
    if attachments:
        tag = hashlib.sha256(message_id.encode()).hexdigest()[:24]
        for n, part in enumerate(p for p in msg.walk() if p.is_multipart()):
            part.set_boundary(f"=={tag}.{n}==")
    return msg.as_bytes(policy=policy.default)
