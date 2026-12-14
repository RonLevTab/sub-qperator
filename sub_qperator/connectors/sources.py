"""The mail source a connector definition describes."""

from __future__ import annotations

from sub_qperator.connectors.base import ConnectorConfigError, MailSource
from sub_qperator.connectors.folder import FolderSource
from sub_qperator.connectors.gmail import GmailSource
from sub_qperator.connectors.graph import GraphSource
from sub_qperator.connectors.imap import ImapSource
from sub_qperator.types import ConnectorDef


def build_source(defn: ConnectorDef) -> MailSource:
    """A polling source for kinds imap and folder; graph and gmail raise ``NotImplementedError``.

    Checks the settings now and reads secrets only when the source connects. ``enabled`` is the
    caller's switch: a disabled connector still builds.
    """
    match defn.kind:
        case "imap":
            return ImapSource(defn)
        case "folder":
            return FolderSource(defn)
        case "graph":
            return GraphSource(defn)
        case "gmail":
            return GmailSource(defn)
        case "webhook":
            raise ConnectorConfigError(
                f"connector {defn.name!r} is a webhook: mail services push it to the app, nothing polls it"
            )
        case _:
            raise ConnectorConfigError(f"connector {defn.name!r} is a {defn.kind} connector, not a mail source")
