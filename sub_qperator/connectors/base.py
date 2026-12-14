"""What every connector shares: the incoming item, the source protocol, errors, settings and secrets.

A ``ConnectorDef`` names its secrets by environment variable (``secret_env``); the value is read
from ``os.environ`` when it is used, never stored, never logged, never put in an error message.
"""

from __future__ import annotations

import ipaddress
import os
import re
import ssl
from dataclasses import dataclass
from email import policy
from typing import Protocol, runtime_checkable

from sub_qperator.types import ConnectorDef

MAX_POLL = 50
MAX_MESSAGE_BYTES = 50 * 1024 * 1024
TIMEOUT_S = 30
MIME_POLICY = policy.SMTP.clone(cte_type="7bit")  # messages we write: CRLF, and 7-bit safe for any SMTP hop


class ConnectorError(Exception):
    """A provider could not be reached or refused the request (network, login, protocol)."""


class ConnectorConfigError(ConnectorError):
    """A connector is set up wrong: a missing setting, a missing secret, a value that cannot work."""


class WebhookError(ConnectorError):
    """A webhook payload that cannot be read as a mail (answer it with HTTP 400)."""


@dataclass(frozen=True)
class Incoming:
    """One raw message as a source delivered it. ``ref`` is the provider's id, handed back to ``ack``."""

    raw: bytes
    connector: str
    ref: str


@runtime_checkable
class MailSource(Protocol):
    name: str

    def poll(self) -> list[Incoming]:
        """New messages since the last poll, oldest first, at most ``MAX_POLL``."""
        ...

    def ack(self, item: Incoming, ok: bool) -> None:
        """The item was processed (``ok``) or failed: mark it seen or move it out of the way."""
        ...


def require_kind(defn: ConnectorDef, *kinds: str) -> None:
    if defn.kind not in kinds:
        raise ConnectorConfigError(f"connector {defn.name!r} is a {defn.kind} connector, expected {' or '.join(kinds)}")


def secret(defn: ConnectorDef, key: str) -> str:
    """The secret ``key``, read from the environment variable ``secret_env`` names for it."""
    env = defn.secret_env.get(key)
    if not env:
        raise ConnectorConfigError(
            f"connector {defn.name!r} needs the secret {key!r}: name its environment variable in secret_env"
        )
    value = os.environ.get(env, "")
    if not value:
        raise ConnectorConfigError(f"connector {defn.name!r}: environment variable {env} (secret {key!r}) is not set")
    return value


def optional_secret(defn: ConnectorDef, key: str) -> str | None:
    """None when no variable is named for ``key``; a named variable that is unset is an error."""
    return secret(defn, key) if key in defn.secret_env else None


def text_setting(defn: ConnectorDef, key: str, default: str | None = None, *, required: bool = False) -> str | None:
    value = defn.settings.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise ConnectorConfigError(f"connector {defn.name!r} needs the setting {key!r}")
        return default
    if isinstance(value, bool):
        raise ConnectorConfigError(f"connector {defn.name!r}: setting {key!r} is text, not true/false")
    return str(value).strip()


def required_text(defn: ConnectorDef, key: str) -> str:
    value = text_setting(defn, key, required=True)
    assert value is not None
    return value


def int_setting(defn: ConnectorDef, key: str, default: int, *, low: int = 0, high: int | None = None) -> int:
    value = defn.settings.get(key, default)
    if isinstance(value, bool) or not re.fullmatch(r"-?\d+", str(value).strip()):
        raise ConnectorConfigError(f"connector {defn.name!r}: setting {key!r} must be a whole number")
    number = int(str(value).strip())
    if number < low or (high is not None and number > high):
        bounds = f"between {low} and {high}" if high is not None else f"at least {low}"
        raise ConnectorConfigError(f"connector {defn.name!r}: setting {key!r} must be {bounds}")
    return number


def bool_setting(defn: ConnectorDef, key: str, default: bool) -> bool:
    value = defn.settings.get(key, default)
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off", ""):
        return False
    raise ConnectorConfigError(f"connector {defn.name!r}: setting {key!r} must be true or false")


def tls_context(defn: ConnectorDef) -> ssl.SSLContext:
    """A verifying TLS context; ``ca_file`` adds a private CA (an on-premises server), never turns checks off."""
    ca_file = text_setting(defn, "ca_file")
    if ca_file and not os.path.isfile(ca_file):
        raise ConnectorConfigError(f"connector {defn.name!r}: ca_file {ca_file} does not exist")
    return ssl.create_default_context(cafile=ca_file)


def is_loopback(host: str) -> bool:
    if host.lower() in ("localhost", "localhost.localdomain"):
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def guard_plaintext(defn: ConnectorDef, host: str, encrypted: bool, sends_credentials: bool) -> None:
    """Refuse to send a password or token in clear text to anything but this machine."""
    if encrypted or not sends_credentials or is_loopback(host) or bool_setting(defn, "allow_plaintext", False):
        return
    raise ConnectorConfigError(
        f"connector {defn.name!r} would send credentials to {host} without TLS: use ssl or starttls "
        "(allow_plaintext: true only on a network you trust)"
    )


def one_line(value: str, limit: int = 998) -> str:
    """A header-safe value: no line breaks or control characters, whitespace collapsed."""
    cleaned = re.sub(r"[\x00-\x1f\x7f]+", " ", value)
    return re.sub(r"\s+", " ", cleaned).strip()[:limit]
