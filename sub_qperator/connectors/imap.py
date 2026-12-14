"""IMAP mail source: any mailbox that speaks IMAP, Microsoft 365 and Google Workspace through XOAUTH2.

Settings: ``host``; ``port`` (993 with ssl, else 143); ``ssl`` (true); ``starttls`` (true when ssl is
off); ``username``; ``folder`` (INBOX); ``search`` (UNSEEN, ASCII IMAP search keys); ``limit`` (50);
``done_folder`` and ``failed_folder`` (optional, created when missing); ``timeout`` (30 s);
``max_bytes`` (50 MB, larger messages are left alone); ``ca_file``; ``allow_plaintext``.
Secrets: ``password``, or an OAuth2 token (see ``sub_qperator.connectors.oauth``).

``poll`` connects afresh, searches ``folder`` and fetches each message with ``BODY.PEEK[]``, so reading
marks nothing. ``ack(ok=True)`` marks the message \\Seen and moves it to ``done_folder`` when one is set;
``ack(ok=False)`` moves it to ``failed_folder``, or leaves it unseen and skips it for ``RETRY_AFTER_S``.
A message is removed from ``folder`` only after it was copied to a done or failed folder.
``ref`` is ``<UIDVALIDITY>:<UID>``, so an ack after the folder was rebuilt touches nothing.
"""

from __future__ import annotations

import base64
import imaplib
import logging
import re
import threading
import time
from collections.abc import Callable

from sub_qperator.connectors.base import (
    MAX_MESSAGE_BYTES,
    MAX_POLL,
    TIMEOUT_S,
    ConnectorConfigError,
    ConnectorError,
    Incoming,
    bool_setting,
    guard_plaintext,
    int_setting,
    require_kind,
    required_text,
    secret,
    text_setting,
    tls_context,
)
from sub_qperator.connectors.oauth import access_token, uses_oauth, xoauth2
from sub_qperator.types import ConnectorDef

log = logging.getLogger(__name__)

RETRY_AFTER_S = 900  # a failed message left unseen is polled again after this long
CLAIM_S = 1800  # a polled message is not handed out again for this long unless it is acked


class ImapSource:
    def __init__(self, defn: ConnectorDef) -> None:
        require_kind(defn, "imap")
        self.name = defn.name
        self._defn = defn
        self.host = required_text(defn, "host")
        self.ssl = bool_setting(defn, "ssl", True)
        self.starttls = not self.ssl and bool_setting(defn, "starttls", True)
        self.port = int_setting(defn, "port", 993 if self.ssl else 143, low=1, high=65535)
        self.username = required_text(defn, "username")
        self.folder = text_setting(defn, "folder") or "INBOX"
        self.search = text_setting(defn, "search") or "UNSEEN"
        self.limit = int_setting(defn, "limit", MAX_POLL, low=1, high=MAX_POLL)
        self.done_folder = text_setting(defn, "done_folder")
        self.failed_folder = text_setting(defn, "failed_folder")
        self.timeout = int_setting(defn, "timeout", TIMEOUT_S, low=1, high=600)
        self.max_bytes = int_setting(defn, "max_bytes", MAX_MESSAGE_BYTES, low=1024)
        if not (uses_oauth(defn) or "password" in defn.secret_env):
            raise ConnectorConfigError(
                f"connector {defn.name!r} needs a secret: password, oauth_token or oauth_refresh_token in secret_env"
            )
        if not re.fullmatch(r"[\x20-\x7e]+", self.search):
            raise ConnectorConfigError(f"connector {defn.name!r}: search must be IMAP search keys in plain ASCII")
        if not self.done_folder and not re.search(r"\b(UNSEEN|NOT\s+SEEN)\b", self.search, re.IGNORECASE):
            raise ConnectorConfigError(
                f"connector {defn.name!r}: without a done_folder the search must include UNSEEN, "
                "or every poll reads the same messages again"
            )
        for folder in (self.folder, self.done_folder, self.failed_folder):
            if folder:
                mailbox_name(folder)
        guard_plaintext(defn, self.host, self.ssl or self.starttls, sends_credentials=True)
        self._imap: imaplib.IMAP4 | None = None
        self._caps: set[str] = set()
        self._validity = ""
        self._held: dict[str, float] = {}
        self._warned: set[int] = set()
        self._lock = threading.Lock()

    # --- the MailSource protocol ----------------------------------------------------------------

    def poll(self) -> list[Incoming]:
        with self._lock:
            self._disconnect()
            try:
                imap = self._session()
                uids = self._search(imap)
                now = time.monotonic()
                self._held = {ref: until for ref, until in self._held.items() if until > now}
                items: list[Incoming] = []
                for uid in uids:
                    ref = f"{self._validity}:{uid}"
                    if ref in self._held:
                        continue
                    raw = self._fetch(imap, uid)
                    if raw is None:
                        continue
                    self._held[ref] = now + CLAIM_S
                    items.append(Incoming(raw=raw, connector=self.name, ref=ref))
                    if len(items) >= self.limit:
                        break
            except (imaplib.IMAP4.error, OSError) as exc:
                self._disconnect()
                raise ConnectorError(f"IMAP {self.host}: {_describe(exc)}") from exc
        log.log(
            logging.INFO if items else logging.DEBUG,
            "IMAP %s: %d new message(s) in %s",
            self.name,
            len(items),
            self.folder,
        )
        return items

    def ack(self, item: Incoming, ok: bool) -> None:
        validity, _, uid = item.ref.partition(":")
        if not uid.isdigit():
            raise ValueError(f"not an IMAP ref: {item.ref!r}")
        with self._lock:
            for attempt in (1, 2):
                try:
                    imap = self._session()
                    if self._validity != validity:
                        log.warning(
                            "IMAP %s: %s was rebuilt since the poll, message %s left as it is",
                            self.name,
                            self.folder,
                            uid,
                        )
                        self._held.pop(item.ref, None)
                        return
                    self._settle(imap, uid, ok, item.ref)
                    return
                except imaplib.IMAP4.abort as exc:  # the connection dropped: once more on a new one
                    self._disconnect()
                    if attempt == 2:
                        raise ConnectorError(f"IMAP {self.host}: {_describe(exc)}") from exc
                except (imaplib.IMAP4.error, OSError) as exc:
                    self._disconnect()
                    raise ConnectorError(f"IMAP {self.host}: {_describe(exc)}") from exc

    def close(self) -> None:
        with self._lock:
            self._disconnect()

    # --- the session ----------------------------------------------------------------------------

    def _session(self) -> imaplib.IMAP4:
        if self._imap is not None:
            try:
                self._imap.noop()
                return self._imap
            except (imaplib.IMAP4.error, OSError):
                self._disconnect()
        imap = self._connect()
        try:
            self._login(imap)
            self._caps = _capabilities(imap)
            typ, data = imap.select(mailbox_name(self.folder))
            if typ != "OK":
                raise ConnectorError(f"IMAP {self.host}: cannot open folder {self.folder!r}: {_said(data)}")
            _, values = imap.response("UIDVALIDITY")
            self._validity = values[0].decode("ascii", "replace") if values and values[0] else "0"
        except BaseException:
            _logout(imap)
            raise
        self._imap = imap
        return imap

    def _connect(self) -> imaplib.IMAP4:
        if self.ssl:
            return imaplib.IMAP4_SSL(self.host, self.port, ssl_context=tls_context(self._defn), timeout=self.timeout)
        imap = imaplib.IMAP4(self.host, self.port, timeout=self.timeout)
        if self.starttls:
            try:
                imap.starttls(ssl_context=tls_context(self._defn))
            except BaseException:
                _logout(imap)
                raise
        return imap

    def _login(self, imap: imaplib.IMAP4) -> None:
        token = access_token(self._defn)
        if token:
            imap.authenticate("XOAUTH2", _responder(xoauth2(self.username, token).encode("utf-8")))
            return
        password = secret(self._defn, "password")
        if password.isascii() and self.username.isascii():
            imap.login(self.username, password)
        else:  # LOGIN is ASCII only; SASL PLAIN carries UTF-8
            imap.authenticate("PLAIN", _responder(f"\0{self.username}\0{password}".encode()))

    def _disconnect(self) -> None:
        if self._imap is not None:
            _logout(self._imap)
            self._imap = None

    # --- commands -------------------------------------------------------------------------------

    def _search(self, imap: imaplib.IMAP4) -> list[int]:
        typ, data = imap.uid("SEARCH", None, f"{self.search} SMALLER {self.max_bytes + 1}")
        if typ != "OK":
            raise ConnectorError(f"IMAP {self.host}: search {self.search!r} failed: {_said(data)}")
        uids = sorted({int(x) for x in b" ".join(d for d in data if isinstance(d, bytes)).split() if x.isdigit()})
        typ, data = imap.uid("SEARCH", None, f"{self.search} LARGER {self.max_bytes}")
        if typ == "OK":
            large = {int(x) for x in b" ".join(d for d in data if isinstance(d, bytes)).split() if x.isdigit()}
            if large - self._warned:
                log.warning(
                    "IMAP %s: %d message(s) over %d bytes left in %s",
                    self.name,
                    len(large),
                    self.max_bytes,
                    self.folder,
                )
                self._warned |= large
        return uids

    def _fetch(self, imap: imaplib.IMAP4, uid: int) -> bytes | None:
        typ, data = imap.uid("FETCH", str(uid), "(BODY.PEEK[])")
        if typ != "OK":
            log.warning("IMAP %s: could not fetch message %d: %s", self.name, uid, _said(data))
            return None
        for part in data:
            if isinstance(part, tuple) and len(part) > 1 and isinstance(part[1], bytes):
                return part[1]
        return None  # gone between the search and the fetch

    def _settle(self, imap: imaplib.IMAP4, uid: str, ok: bool, ref: str) -> None:
        if ok:
            self._store(imap, uid, r"(\Seen)")
            if self.done_folder:
                self._move(imap, uid, self.done_folder)
            self._held.pop(ref, None)
        elif self.failed_folder:
            self._move(imap, uid, self.failed_folder)
            self._held.pop(ref, None)
        else:
            self._held[ref] = time.monotonic() + RETRY_AFTER_S

    def _store(self, imap: imaplib.IMAP4, uid: str, flags: str) -> None:
        typ, data = imap.uid("STORE", uid, "+FLAGS", flags)
        if typ != "OK":
            raise ConnectorError(f"IMAP {self.host}: could not flag message {uid} {flags}: {_said(data)}")

    def _move(self, imap: imaplib.IMAP4, uid: str, folder: str) -> None:
        mailbox = mailbox_name(folder)
        command = "MOVE" if "MOVE" in self._caps else "COPY"
        typ, data = imap.uid(command, uid, mailbox)
        if typ == "NO":  # usually [TRYCREATE]: the folder does not exist yet
            imap.create(mailbox)
            typ, data = imap.uid(command, uid, mailbox)
        if typ != "OK":
            raise ConnectorError(f"IMAP {self.host}: could not move message {uid} to {folder!r}: {_said(data)}")
        if command == "COPY":
            self._store(imap, uid, r"(\Deleted)")
            if "UIDPLUS" in self._caps:
                imap.uid("EXPUNGE", uid)


def mailbox_name(name: str) -> str:
    """A folder name as IMAP wants it: modified UTF-7 (RFC 3501 5.1.3), quoted."""
    if not name or any(ord(c) < 0x20 or ord(c) == 0x7F for c in name):
        raise ConnectorConfigError(f"not a usable folder name: {name!r}")
    out: list[str] = []
    pending: list[str] = []

    def flush() -> None:
        if pending:
            encoded = base64.b64encode("".join(pending).encode("utf-16-be")).rstrip(b"=").replace(b"/", b",")
            out.append("&" + encoded.decode("ascii") + "-")
            pending.clear()

    for ch in name:
        if 0x20 <= ord(ch) <= 0x7E:
            flush()
            out.append("&-" if ch == "&" else ch)
        else:
            pending.append(ch)
    flush()
    return '"' + "".join(out).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _responder(answer: bytes) -> Callable[[bytes], bytes]:
    """The SASL answer once; an empty line to any further challenge (an error report), so it ends."""
    calls = {"n": 0}

    def respond(_challenge: bytes) -> bytes:
        calls["n"] += 1
        return answer if calls["n"] == 1 else b""

    return respond


def _capabilities(imap: imaplib.IMAP4) -> set[str]:
    caps = {c.upper() for c in imap.capabilities}
    typ, data = imap.capability()
    if typ == "OK":
        caps |= set(b" ".join(d for d in data if isinstance(d, bytes)).decode("ascii", "replace").upper().split())
    return caps


def _logout(imap: imaplib.IMAP4) -> None:
    try:
        imap.logout()
    except Exception as exc:  # noqa: BLE001 - closing a connection that may already be broken
        log.debug("IMAP logout: %s", _describe(exc))


def _said(data: object) -> str:
    if isinstance(data, list):
        return " ".join(d.decode("utf-8", "replace") if isinstance(d, bytes) else str(d) for d in data if d)[:300]
    return str(data)[:300]


def _describe(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"[:300]
