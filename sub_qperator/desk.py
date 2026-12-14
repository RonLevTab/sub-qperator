"""Load the desk: the client's tables, typed by the profile on the way in."""

from __future__ import annotations

import csv
import json
from datetime import date
from pathlib import Path
from typing import Any

from sub_qperator.fieldtypes import Unreadable, parse
from sub_qperator.types import Desk, Profile


def read_rows(path: Path) -> list[dict[str, str]]:
    """Rows of a CSV (header first) or JSONL file, every cell as text."""
    if path.suffix.lower() == ".jsonl":
        rows = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append({k: "" if v is None else str(v) for k, v in json.loads(line).items()})
        return rows
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def load_mailbox(path: Path) -> list[dict[str, Any]]:
    """The desk's mailbox, one mail a line (date, from, subject, text), oldest first."""
    if not path.exists():
        return []
    mails = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return sorted(mails, key=lambda m: str(m.get("date", "")))


def type_history(profile: Profile, rows: list[dict[str, str]]) -> tuple[list[dict[str, Any]], list[str]]:
    """History rows with every field typed. Returns the rows and the problems found (cell by cell)."""
    table = profile.history
    assert table is not None
    fields = {f.key: f for f in profile.fields}
    typed: list[dict[str, Any]] = []
    problems: list[str] = []
    for n, row in enumerate(rows, start=2):
        out: dict[str, Any] = {}
        for column, cell in row.items():
            if column is None:
                continue
            if column == table.date:
                try:
                    out[column] = date.fromisoformat(cell.strip()) if cell.strip() else None
                except ValueError:
                    problems.append(f"row {n}: {column} {cell!r} is not a date")
                    out[column] = None
            elif column in fields:
                try:
                    out[column] = parse(fields[column], cell).value
                except Unreadable:
                    problems.append(f"row {n}: {column} {cell!r} is not a {fields[column].type}")
                    out[column] = None
            else:
                out[column] = cell
        typed.append(out)
    return typed, problems


def load_desk(
    profile: Profile,
    tables_dir: Path,
    *,
    extra: list[Path] | None = None,
    strict: bool = False,
) -> Desk:
    """Every table of the profile from ``tables_dir``; ``extra`` folders add rows to the same tables."""
    folders = [tables_dir, *(extra or [])]
    directories: dict[str, list[dict[str, Any]]] = {}
    history: list[dict[str, Any]] = []
    for table in profile.tables:
        rows: list[dict[str, str]] = []
        for folder in folders:
            path = folder / table.file
            if path.exists():
                rows += read_rows(path)
        if table.role == "history":
            history, problems = type_history(profile, rows)
            if problems and strict:
                raise ValueError("; ".join(problems[:10]))
        else:
            directories[table.name] = rows
    return Desk(history=history, directories=directories)


def directory_keys(profile: Profile, desk: Desk) -> dict[str, dict[str, str]]:
    """For each directory table: its codes, folded, to the code as written."""
    keys: dict[str, dict[str, str]] = {}
    for table in profile.directories:
        keys[table.name] = {str(r.get(table.key, "")).casefold(): str(r.get(table.key, "")) for r in desk.directories.get(table.name, [])}
    return keys
