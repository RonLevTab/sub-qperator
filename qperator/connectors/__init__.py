"""Mail in, orders out: the connectors between Qperator and a desk's mail system and TMS.

Mail in arrives three ways, all as raw RFC 5322 bytes for ``qperator.mail.parse_mime``:

- a mailbox polled over IMAP (any host; Microsoft 365 and Google Workspace with OAuth2): ``build_source``
- a folder of ``.eml`` files: ``build_source``
- a forwarding rule to an inbound mail service that posts a webhook (CloudMailin, Mailgun, SendGrid,
  Postmark, or the raw message): ``verify_webhook`` then ``webhook_to_mime``

Orders out: ``deliver`` writes the rendered files to an outbox folder or posts them, signed, to an HTTP
endpoint; ``send_reply`` answers the customer by SMTP.

Secrets are named by environment variable in ``ConnectorDef.secret_env`` and read when used.
"""

from qperator.connectors.base import (
    MAX_MESSAGE_BYTES,
    MAX_POLL,
    ConnectorConfigError,
    ConnectorError,
    Incoming,
    MailSource,
    WebhookError,
)
from qperator.connectors.outbound import DeliveryResult, deliver, send_reply
from qperator.connectors.sources import build_source
from qperator.connectors.webhooks import PROVIDERS, verify_webhook, webhook_to_mime

__all__ = [
    "MAX_MESSAGE_BYTES",
    "MAX_POLL",
    "PROVIDERS",
    "ConnectorConfigError",
    "ConnectorError",
    "DeliveryResult",
    "Incoming",
    "MailSource",
    "WebhookError",
    "build_source",
    "deliver",
    "send_reply",
    "verify_webhook",
    "webhook_to_mime",
]
