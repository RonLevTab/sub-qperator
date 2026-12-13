"""Files on disk: a plain file name made from any text, and a write no reader sees half done."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

_UNSAFE = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]+')
_RESERVED = re.compile(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$")
_PLAIN_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")


def plain_name(name: str) -> bool:
    """A file name with no folder in it, safe to join to a folder."""
    return bool(_PLAIN_NAME.match(name)) and ".." not in name


def safe_name(name: str | None, fallback: str) -> str:
    """A plain, visible file name: no folder, no character Windows refuses, no device name; else ``fallback``."""
    cleaned = re.sub(r"\s+", " ", _UNSAFE.sub("_", name or "")).strip(" .")
    if not cleaned.strip("_"):
        return fallback
    return ("_" + cleaned if _RESERVED.match(cleaned) else cleaned)[:200]


def write_atomic(path: Path, data: bytes) -> None:
    """Write through a temporary file in the same folder and swap it in."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
