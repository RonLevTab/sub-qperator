"""The desk the prompt is built from, loaded once per version of the profile and the table files."""

from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from contextdesk.desk import load_desk
from contextdesk.engine.focus import Retriever
from contextdesk.engine.prompt import HistoryFormat, stable_block
from contextdesk.fieldtypes import canonical
from contextdesk.profile import profile_hash
from contextdesk.types import Desk, Profile, TableDef


@dataclass(frozen=True)
class BaseDesk:
    version: str
    desk: Desk
    orders: dict[str, dict[str, Any]]
    by_customer: dict[str, list[dict[str, Any]]]
    retriever: Retriever


def recency(table: TableDef, row: dict[str, Any]) -> tuple[str, str]:
    return canonical(row.get(table.date or "")), str(row.get(table.key))


class DeskCache:
    def __init__(self, tables: Path) -> None:
        self.tables = tables
        self._lock = threading.Lock()
        self._base: BaseDesk | None = None
        self._stable: dict[str, str] = {}
        self._digests: dict[tuple[str, int, int], str] = {}

    def version(self, profile: Profile) -> str:
        parts = [profile_hash(profile), *(f"{t.file}:{self._digest(self.tables / t.file)}" for t in profile.tables)]
        return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:16]

    def _digest(self, path: Path) -> str:
        if not path.exists():
            return "-"
        stat = path.stat()
        key = (str(path), stat.st_size, stat.st_mtime_ns)
        if key not in self._digests:
            self._digests[key] = hashlib.sha256(path.read_bytes()).hexdigest()
        return self._digests[key]

    def base(self, profile: Profile) -> BaseDesk:
        version = self.version(profile)
        with self._lock:
            return self._load(profile, version)

    def stable(self, profile: Profile, fmt: HistoryFormat) -> str:
        """The cacheable prefix, built once per desk version and history format."""
        version = self.version(profile)
        with self._lock:
            base = self._load(profile, version)
            if fmt not in self._stable:
                self._stable[fmt] = stable_block(profile, base.desk, fmt)
            return self._stable[fmt]

    def _load(self, profile: Profile, version: str) -> BaseDesk:
        if self._base is None or self._base.version != version:
            self._base = _indexed(version, profile, load_desk(profile, self.tables))
            self._stable = {}
        return self._base


def _indexed(version: str, profile: Profile, desk: Desk) -> BaseDesk:
    table = profile.history
    if table is None:
        return BaseDesk(version, desk, {}, {}, Retriever(profile, desk))
    by_customer: dict[str, list[dict[str, Any]]] = {}
    for row in sorted(desk.history, key=lambda r: recency(table, r), reverse=True):
        by_customer.setdefault(str(row.get(table.customer or "") or ""), []).append(row)
    orders = {str(r.get(table.key)): r for r in desk.history}
    return BaseDesk(version, desk, orders, by_customer, Retriever(profile, desk))
