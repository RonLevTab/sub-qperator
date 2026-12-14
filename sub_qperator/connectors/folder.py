"""Folder mail source: a directory of ``.eml`` files, and ``.txt`` files read as raw message text.

For a mail rule or a scanner that saves messages as files, or a person dropping them in. Settings:
``path``; ``limit`` (50); ``done_folder`` and ``failed_folder`` (``done`` and ``failed`` inside ``path``,
created when needed); ``max_bytes`` (50 MB).

A file is handed out once its size and modification time held still across two polls, so a file that
is still being written waits. Hidden files, other extensions and symbolic links are ignored. ``ack``
moves the file to the done or failed folder, never overwriting one that is already there. A ``.txt``
file that does not start with mail headers is wrapped as a plain text message named after the file.
``ref`` is the file name.
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from email.message import EmailMessage
from pathlib import Path

from sub_qperator.connectors.base import (
    MAX_MESSAGE_BYTES,
    MAX_POLL,
    MIME_POLICY,
    ConnectorError,
    Incoming,
    int_setting,
    one_line,
    require_kind,
    required_text,
    text_setting,
)
from sub_qperator.types import ConnectorDef

log = logging.getLogger(__name__)

CLAIM_S = 1800  # a polled file is not handed out again for this long unless it is acked
SUFFIXES = (".eml", ".txt")
_HEADER_LINE = re.compile(
    rb"(?:From|To|Cc|Subject|Date|Message-ID|Received|Return-Path|MIME-Version|Delivered-To|Reply-To|Sender"
    rb"|Content-Type|X-[A-Za-z0-9-]+):[ \t]",
    re.IGNORECASE,
)
_MBOX_FROM = re.compile(rb"From \S+ +(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) ")


class FolderSource:
    def __init__(self, defn: ConnectorDef) -> None:
        require_kind(defn, "folder")
        self.name = defn.name
        self.path = Path(required_text(defn, "path")).expanduser()
        self.done = self.path / (text_setting(defn, "done_folder") or "done")
        self.failed = self.path / (text_setting(defn, "failed_folder") or "failed")
        self.limit = int_setting(defn, "limit", MAX_POLL, low=1, high=MAX_POLL)
        self.max_bytes = int_setting(defn, "max_bytes", MAX_MESSAGE_BYTES, low=1024)
        self._seen: dict[str, tuple[int, int]] = {}
        self._held: dict[str, float] = {}
        self._lock = threading.Lock()

    def poll(self) -> list[Incoming]:
        with self._lock:
            try:
                self.path.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise ConnectorError(f"folder {self.path}: {exc.strerror or exc}") from exc
            current = self._scan()
            now = time.monotonic()
            self._held = {n: until for n, until in self._held.items() if until > now and n in current}
            steady = [n for n, mark in current.items() if self._seen.get(n) == mark and n not in self._held]
            self._seen = current
            items: list[Incoming] = []
            for name in sorted(steady, key=lambda n: (current[n][1], n)):
                size = current[name][0]
                if size == 0:
                    continue
                if size > self.max_bytes:
                    log.warning(
                        "folder %s: %s is %d bytes, over the limit: moved to %s", self.name, name, size, self.failed
                    )
                    self._move(name, self.failed)
                    continue
                try:
                    data = (self.path / name).read_bytes()
                except OSError as exc:
                    log.warning("folder %s: could not read %s: %s", self.name, name, exc.strerror or exc)
                    continue
                if len(data) != size:
                    continue  # written to between the scan and the read: next poll
                items.append(Incoming(raw=as_message(data, name), connector=self.name, ref=name))
                self._held[name] = now + CLAIM_S
                if len(items) >= self.limit:
                    break
        if items:
            log.info("folder %s: %d new message(s)", self.name, len(items))
        return items

    def ack(self, item: Incoming, ok: bool) -> None:
        name = item.ref
        if not name or Path(name).name != name or name in (".", ".."):
            raise ValueError(f"not a file name of this folder: {name!r}")
        with self._lock:
            self._held.pop(name, None)
            self._seen.pop(name, None)
            self._move(name, self.done if ok else self.failed)

    def _scan(self) -> dict[str, tuple[int, int]]:
        found: dict[str, tuple[int, int]] = {}
        try:
            with os.scandir(self.path) as entries:
                for entry in entries:
                    if entry.name.startswith(".") or not entry.name.lower().endswith(SUFFIXES):
                        continue
                    try:
                        if not entry.is_file(follow_symlinks=False):
                            continue
                        stat = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    found[entry.name] = (stat.st_size, stat.st_mtime_ns)
        except OSError as exc:
            raise ConnectorError(f"folder {self.path}: {exc.strerror or exc}") from exc
        return found

    def _move(self, name: str, target_dir: Path) -> None:
        source = self.path / name
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            target = target_dir / name
            n = 1
            while target.exists():
                target = target_dir / f"{Path(name).stem}.{n}{Path(name).suffix}"
                n += 1
            os.replace(source, target)
        except FileNotFoundError:
            log.warning("folder %s: %s is gone, nothing to move", self.name, name)
        except OSError as exc:
            raise ConnectorError(f"folder {self.path}: could not move {name}: {exc.strerror or exc}") from exc


def as_message(data: bytes, name: str) -> bytes:
    """A file's bytes as a raw message: ``.eml`` and headed text as they are, plain text wrapped."""
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    if name.lower().endswith(".eml") or _MBOX_FROM.match(data) or _HEADER_LINE.match(data):
        return data
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    message = EmailMessage(policy=MIME_POLICY)
    message["Subject"] = one_line(Path(name).stem, 200)
    message.set_content(text)
    return message.as_bytes()
