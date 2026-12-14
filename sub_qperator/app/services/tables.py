"""The desk's tables: what each holds, a new version uploaded or copied from the desk's database, its rows."""

from __future__ import annotations

import csv
import io
import json
import os
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

from sub_qperator.app.repositories.files import SetupFiles
from sub_qperator.app.repositories.source_db import SourceError, fetch_rows
from sub_qperator.app.schemas import TableInfo, TableRows, TableUpload
from sub_qperator.app.services.desk import DeskCache
from sub_qperator.app.services.memory import DeskMemory
from sub_qperator.app.shared.errors import FieldError, Invalid, NotFound, Unreachable
from sub_qperator.desk import read_rows, type_history
from sub_qperator.engine.limits import CHARS_PER_TOKEN
from sub_qperator.fieldtypes import canonical
from sub_qperator.types import Profile, TableDef, TableSource

Fetch = Callable[..., tuple[list[str], list[dict[str, str]]]]

SUFFIXES = (".csv", ".jsonl")
MAX_PROBLEMS = 50


def _header(path: Path) -> list[str]:
    if path.suffix.lower() == ".jsonl":
        with path.open(encoding="utf-8") as handle:
            first = next((line for line in handle if line.strip()), "")
        return list(json.loads(first)) if first else []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return next(csv.reader(handle), [])


def _required(table: TableDef) -> list[str]:
    return [c for c in (table.key, table.customer, table.date) if c]


def _encode(rows: list[dict[str, str]], columns: list[str], suffix: str) -> bytes:
    if suffix == ".jsonl":
        return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode("utf-8")
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode("utf-8")


class Tables:
    def __init__(self, *, files: SetupFiles, desk: DeskCache, memory: DeskMemory, fetch: Fetch = fetch_rows) -> None:
        self.files = files
        self.desk = desk
        self.memory = memory
        self.fetch = fetch

    def all(self) -> list[TableInfo]:
        profile = self.files.profile()
        return [self._info(profile, t) for t in profile.tables]

    def upload(self, name: str, filename: str, data: bytes) -> TableUpload:
        """Replace a table with an uploaded CSV or JSONL file, once its columns fit the profile."""
        profile = self.files.profile()
        table = self._table(profile, name)
        suffix = Path(filename).suffix.lower()
        if suffix not in SUFFIXES:
            raise Invalid("Upload a .csv or .jsonl file.", [FieldError(("body", "file"), "Not a CSV or JSONL file.")])
        staged = self.files.table_path(f".upload-{uuid4().hex}{suffix}")
        self.files.save_table(staged.name, data)
        try:
            rows = read_rows(staged)
            columns = _header(staged)
        except (ValueError, UnicodeDecodeError, csv.Error) as exc:
            staged.unlink(missing_ok=True)
            raise Invalid(f"The file cannot be read: {exc}", [FieldError(("body", "file"), str(exc))]) from exc
        missing = [c for c in _required(table) if c not in columns]
        if missing:
            staged.unlink(missing_ok=True)
            raise Invalid(f"{table.name} needs the columns {', '.join(missing)}.",
                          [FieldError(("body", "file", c), "Missing column.", "missing_column") for c in missing])
        problems = self._problems(profile, table, columns, rows)
        target = Path(table.file).suffix.lower()
        if target == suffix:
            os.replace(staged, self.files.table_path(table.file))
        else:
            self.files.save_table(table.file, _encode(rows, columns, target))
            staged.unlink(missing_ok=True)
        return TableUpload(table=self._info(profile, table), problems=problems)

    def sync(self, name: str) -> TableUpload:
        """Replace a table with the rows its database query returns now, checked as an upload is."""
        profile = self.files.profile()
        table = self._table(profile, name)
        source: TableSource | None = table.source
        if source is None:
            raise Invalid(f"{table.name} has no database source; add source to the table in the profile.")
        try:
            columns, rows = self.fetch(source, date_column=table.date)
        except SourceError as exc:
            raise Unreachable(f"{table.name} could not be read from the database: {exc}") from None
        missing = [c for c in _required(table) if c not in columns]
        if missing:
            raise Invalid(f"The query for {table.name} returns no column {', '.join(missing)}.",
                          [FieldError(("source", "query", c), "Missing column.", "missing_column") for c in missing])
        problems = self._problems(profile, table, columns, rows)
        self.files.save_table(table.file, _encode(rows, columns, Path(table.file).suffix.lower()))
        return TableUpload(table=self._info(profile, table), problems=problems)

    def synced(self) -> list[str]:
        """The tables whose rows come from a database."""
        return [t.name for t in self.files.profile().tables if t.source is not None]

    def rows(self, name: str, q: str | None, limit: int) -> TableRows:
        """A table's rows as text, newest first for the history (approved orders on top), filtered by ``q``."""
        profile = self.files.profile()
        table = self._table(profile, name)
        path = self.files.table_path(table.file)
        rows = read_rows(path) if path.exists() else []
        columns = _header(path) if path.exists() else []
        if table.role == "history":
            base = self.desk.base(profile)
            approved = [{k: canonical(v) for k, v in r.items()} for r in self.memory.recent(profile, base)]
            rows = sorted(approved + rows, key=lambda r: (r.get(table.date or "", ""), r.get(table.key, "")), reverse=True)
        needle = (q or "").strip().casefold()
        found = [r for r in rows if not needle or any(needle in str(v).casefold() for v in r.values())]
        return TableRows(name=name, columns=columns, rows=found[:limit], total=len(found))

    def _info(self, profile: Profile, table: TableDef) -> TableInfo:
        path = self.files.table_path(table.file)
        synced_from = table.source.url_env if table.source else None
        if not path.exists():
            return TableInfo(name=table.name, role=table.role, file=table.file, exists=False, rows=0, columns=[],
                             est_tokens=0, synced_from=synced_from)
        desk = self.desk.base(profile).desk
        rows = len(desk.history) if table.role == "history" else len(desk.directories.get(table.name, []))
        return TableInfo(name=table.name, role=table.role, file=table.file, exists=True, rows=rows,
                         columns=_header(path), est_tokens=int(path.stat().st_size / CHARS_PER_TOKEN),
                         synced_from=synced_from)

    @staticmethod
    def _table(profile: Profile, name: str) -> TableDef:
        table = next((t for t in profile.tables if t.name == name), None)
        if table is None:
            raise NotFound(f"The profile has no table named {name!r}.")
        return table

    @staticmethod
    def _problems(profile: Profile, table: TableDef, columns: list[str], rows: list[dict[str, str]]) -> list[str]:
        if table.role != "history":
            return []
        lead = set(_required(table))
        problems = [f"No column for the field {k}; it reads as empty in every row." for k in profile.keys
                    if k not in columns and k not in lead]
        problems += [f"The column {c} is not a field of the profile; it is kept as text." for c in columns
                     if c not in profile.keys and c not in lead]
        return (problems + type_history(profile, rows)[1])[:MAX_PROBLEMS]
