"""A table's rows from the desk's own database: one read-only query, every cell as text."""

from __future__ import annotations

import os
from collections.abc import Mapping
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.exc import ArgumentError, NoSuchModuleError, SQLAlchemyError
from sqlalchemy.pool import NullPool

from sub_qperator.types import TableSource

MAX_ROWS = 1_000_000
BATCH = 5_000
READ_ONLY = {"postgresql": "SET TRANSACTION READ ONLY", "mysql": "SET TRANSACTION READ ONLY",
             "mariadb": "SET TRANSACTION READ ONLY"}


class SourceError(Exception):
    """The source is not set up, cannot be reached, or its query failed. The message holds no secret."""


def cell_text(value: Any, *, day: bool = False) -> str:
    """A database value as the text a CSV cell would hold; ``day`` keeps only the date of a timestamp."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        value = value.replace(tzinfo=None)  # the wall time the database gave, as the desk keys it
        return value.date().isoformat() if day else value.isoformat(sep=" ", timespec="minutes")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, time):
        return value.strftime("%H:%M")
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Decimal):
        return str(int(value)) if value == value.to_integral_value() else format(value.normalize(), "f")
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    if isinstance(value, bytes | bytearray | memoryview):
        return bytes(value).decode("utf-8", errors="replace")
    return str(value)


def fetch_rows(source: TableSource, *, date_column: str | None = None,
               env: Mapping[str, str] | None = None) -> tuple[list[str], list[dict[str, str]]]:
    """The query's columns and rows. Runs in a transaction that is rolled back, read-only where the database allows."""
    url = (env if env is not None else os.environ).get(source.url_env, "").strip()
    if not url:
        raise SourceError(f"{source.url_env} is not set: put the database URL in that environment variable.")
    try:
        engine = create_engine(url, poolclass=NullPool)
    except ImportError as exc:
        raise SourceError(f"the database driver is not installed ({_first_line(exc)}); install sub-qperator[postgres] "
                          "for Postgres, sub-qperator[mysql] for MySQL, or the driver SQLAlchemy names") from None
    except (ArgumentError, NoSuchModuleError, ValueError) as exc:
        raise SourceError(f"{source.url_env} is not a database URL this install can open: {_first_line(exc)}") from None
    secret = engine.url.password
    try:
        with engine.connect() as conn:
            tx = conn.begin()
            try:
                if conn.dialect.name in READ_ONLY:
                    conn.exec_driver_sql(READ_ONLY[conn.dialect.name])
                result = conn.execute(text(source.query))
                columns = list(map(str, result.keys()))
                rows: list[dict[str, str]] = []
                while batch := result.fetchmany(BATCH):
                    rows += ({c: cell_text(v, day=c == date_column) for c, v in zip(columns, row, strict=True)}
                             for row in batch)
                    if len(rows) > MAX_ROWS:
                        raise SourceError(f"the query returns more than {MAX_ROWS:,} rows; narrow it")
            finally:
                tx.rollback()
    except SQLAlchemyError as exc:
        raise SourceError(f"the database answered: {_first_line(exc, secret)}") from None
    finally:
        engine.dispose()
    if len(set(columns)) != len(columns):
        raise SourceError("the query returns two columns with the same name; give each its own")
    return columns, rows


def _first_line(exc: BaseException, secret: str | None = None) -> str:
    """The error's first line, without the statement SQLAlchemy appends, and never the password."""
    inner = getattr(exc, "orig", None) or exc
    line = (str(inner).strip().splitlines() or [type(inner).__name__])[0]
    if secret:
        line = line.replace(secret, "***")
    return line[:300]
