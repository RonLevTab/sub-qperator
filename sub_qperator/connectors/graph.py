"""Microsoft Graph mail source: a stretch goal, not built.

A native connector would register an Entra ID application with the ``Mail.ReadWrite`` application
permission (limited to the order mailbox by an application access policy), take a token by client
credentials, and then:

- poll: ``GET /users/{mailbox}/mailFolders/{folder}/messages?$filter=isRead eq false&$top=50&$select=id``
  (or a ``messages/delta`` link, or a change-notification subscription that pushes), and for each
  message ``GET /users/{mailbox}/messages/{id}/$value``: the raw RFC 5322 bytes, read by ``parse_mime``
  like every other source;
- ack: ``PATCH /users/{mailbox}/messages/{id}`` with ``{"isRead": true}``, or
  ``POST /users/{mailbox}/messages/{id}/move`` to a done or failed folder.

Until then Microsoft 365 works through IMAP with OAuth2 (host outlook.office365.com, XOAUTH2), or a
forwarding rule to an inbound mail service.
"""

from __future__ import annotations

from sub_qperator.connectors.base import Incoming
from sub_qperator.types import ConnectorDef

MESSAGE = (
    "The Microsoft Graph connector is not built yet: configure IMAP with OAuth2 "
    "(host outlook.office365.com, XOAUTH2) or a forwarding rule to an inbound mail service for now."
)


class GraphSource:
    name: str

    def __init__(self, defn: ConnectorDef) -> None:
        raise NotImplementedError(MESSAGE)

    def poll(self) -> list[Incoming]:
        raise NotImplementedError(MESSAGE)

    def ack(self, item: Incoming, ok: bool) -> None:
        raise NotImplementedError(MESSAGE)
