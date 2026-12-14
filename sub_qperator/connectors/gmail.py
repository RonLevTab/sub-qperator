"""Gmail API mail source: a stretch goal, not built.

A native connector would use a Google Workspace service account with domain-wide delegation for the
order mailbox (scope ``https://www.googleapis.com/auth/gmail.modify``), and then:

- poll: ``users.messages.list`` with ``q="is:unread in:inbox"`` and ``maxResults=50`` (or ``users.watch``
  with a Pub/Sub topic and ``users.history.list`` from the last history id), and for each message
  ``users.messages.get`` with ``format=raw``: the base64url RFC 5322 bytes, read by ``parse_mime`` like
  every other source;
- ack: ``users.messages.modify`` removing the ``UNREAD`` label, or adding a done or failed label.

Until then Google Workspace works through IMAP with OAuth2 (host imap.gmail.com, XOAUTH2), or a
forwarding rule to an inbound mail service.
"""

from __future__ import annotations

from sub_qperator.connectors.base import Incoming
from sub_qperator.types import ConnectorDef

MESSAGE = (
    "The Gmail API connector is not built yet: configure IMAP with OAuth2 "
    "(host imap.gmail.com, XOAUTH2) or a forwarding rule to an inbound mail service for now."
)


class GmailSource:
    name: str

    def __init__(self, defn: ConnectorDef) -> None:
        raise NotImplementedError(MESSAGE)

    def poll(self) -> list[Incoming]:
        raise NotImplementedError(MESSAGE)

    def ack(self, item: Incoming, ok: bool) -> None:
        raise NotImplementedError(MESSAGE)
