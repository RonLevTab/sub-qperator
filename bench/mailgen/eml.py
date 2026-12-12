"""Write one RFC 5322 message: text/plain, with an html alternative when there is one."""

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
                  message_id: str, plain: str, html: str = "", in_reply_to: str = "") -> bytes:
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
    return msg.as_bytes(policy=policy.default)
