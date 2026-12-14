"""Rows from the desk's database: every cell as text, a read that never changes it, errors with no secret."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy.exc import OperationalError

from sub_qperator.app.repositories import source_db
from sub_qperator.app.repositories.source_db import SourceError, _first_line, cell_text, fetch_rows
from sub_qperator.types import TableSource


@pytest.fixture
def db_url(tmp_path: Path) -> str:
    path = tmp_path / "desk.db"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE orders (order_no TEXT, order_date TEXT, customer_code TEXT, weight REAL,"
                     " count INTEGER, note TEXT, raw BLOB)")
        conn.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?, ?)", [
            ("ON-1", "2026-10-01", "ACME01", 24000.0, 12, None, b"caf\xc3\xa9"),
            ("ON-2", "2026-10-03", "BOLT02", 13.6, 33, "frozen", None),
        ])
    conn.close()
    return f"sqlite:///{path.as_posix()}"


def source(query: str = "SELECT * FROM orders ORDER BY order_no") -> TableSource:
    return TableSource(url_env="DESK_DB_URL", query=query)


@pytest.mark.parametrize(("value", "text"), [
    (None, ""),
    (datetime(2026, 12, 8, 8, 30, 15), "2026-12-08 08:30"),
    (date(2026, 12, 8), "2026-12-08"),
    (time(8, 30, 59), "08:30"),
    (True, "true"), (False, "false"),
    (Decimal("24000.00"), "24000"), (Decimal("13.60"), "13.6"), (Decimal("-0.50"), "-0.5"),
    (24000.0, "24000"), (13.6, "13.6"), (12, "12"),
    (b"caf\xc3\xa9", "café"), (bytearray(b"ab"), "ab"), (memoryview(b"cd"), "cd"), (b"\xff", "�"),
    ("  as is ", "  as is "),
])
def test_a_value_reads_as_the_text_a_csv_cell_holds(value: object, text: str) -> None:
    assert cell_text(value) == text


def test_a_timestamp_with_a_time_zone_keeps_the_wall_time() -> None:
    aware = datetime(2026, 12, 8, 8, 30, tzinfo=timezone(timedelta(hours=1)))
    assert cell_text(aware) == "2026-12-08 08:30"
    assert cell_text(aware, day=True) == "2026-12-08"


def test_a_date_column_keeps_only_the_day_of_a_timestamp() -> None:
    assert cell_text(datetime(2026, 12, 8, 23, 59), day=True) == "2026-12-08"
    assert cell_text(date(2026, 12, 8), day=True) == "2026-12-08"


def test_rows_come_back_as_text_by_column(db_url: str) -> None:
    columns, rows = fetch_rows(source(), date_column="order_date", env={"DESK_DB_URL": db_url})
    assert columns == ["order_no", "order_date", "customer_code", "weight", "count", "note", "raw"]
    assert rows == [
        {"order_no": "ON-1", "order_date": "2026-10-01", "customer_code": "ACME01", "weight": "24000", "count": "12",
         "note": "", "raw": "café"},
        {"order_no": "ON-2", "order_date": "2026-10-03", "customer_code": "BOLT02", "weight": "13.6", "count": "33",
         "note": "frozen", "raw": ""},
    ]


def test_the_url_comes_from_the_environment_by_default(db_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DESK_DB_URL", db_url)
    assert len(fetch_rows(source())[1]) == 2


@pytest.mark.parametrize("env", [{}, {"DESK_DB_URL": "   "}])
def test_an_unset_url_is_a_source_error(env: dict[str, str]) -> None:
    with pytest.raises(SourceError, match="DESK_DB_URL is not set"):
        fetch_rows(source(), env=env)


@pytest.mark.parametrize("url", ["not a url", "postgres//reader:s3cret@db/desk", "nosuch://reader:s3cret@db/x"])
def test_a_url_this_install_cannot_open_is_a_source_error(url: str) -> None:
    with pytest.raises(SourceError, match="not a database URL") as caught:
        fetch_rows(source(), env={"DESK_DB_URL": url})
    assert "s3cret" not in str(caught.value)


@pytest.mark.parametrize("url", ["sqlite://reader:s3cret@db:port/desk",
                                 "postgresql+psycopg://reader:s3cret@db:port/desk"])
def test_a_url_with_a_bad_port_is_a_source_error_without_the_password(url: str) -> None:
    with pytest.raises(SourceError) as caught:
        fetch_rows(source(), env={"DESK_DB_URL": url})
    assert "s3cret" not in str(caught.value)


def test_a_missing_driver_says_what_to_install() -> None:
    with pytest.raises(SourceError, match="driver is not installed") as caught:
        fetch_rows(source(), env={"DESK_DB_URL": "postgresql+psycopg://reader:s3cret@db.example/desk"})
    assert "psycopg" in str(caught.value) and "s3cret" not in str(caught.value)


def test_a_failing_query_is_a_source_error_with_the_databases_answer(db_url: str) -> None:
    with pytest.raises(SourceError, match="the database answered: .*no such table") as caught:
        fetch_rows(source("SELECT * FROM missing"), env={"DESK_DB_URL": db_url})
    assert "\n" not in str(caught.value) and "SELECT" not in str(caught.value)


def test_the_error_line_never_holds_the_password() -> None:
    inner = Exception('connection to "db" failed: password s3cret for reader refused\nDETAIL: s3cret again')
    exc = OperationalError("SELECT 1", {}, inner)
    line = _first_line(exc, "s3cret")
    assert "s3cret" not in line and "***" in line and "\n" not in line
    assert _first_line(ValueError("x" * 400)) == "x" * 300
    assert _first_line(ValueError("")) == "ValueError"


def test_two_columns_of_one_name_are_refused(db_url: str) -> None:
    with pytest.raises(SourceError, match="same name"):
        fetch_rows(source("SELECT order_no, customer_code AS order_no FROM orders"), env={"DESK_DB_URL": db_url})


def test_more_rows_than_the_limit_are_refused(db_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(source_db, "BATCH", 1)
    monkeypatch.setattr(source_db, "MAX_ROWS", 2)
    assert len(fetch_rows(source(), env={"DESK_DB_URL": db_url})[1]) == 2
    monkeypatch.setattr(source_db, "MAX_ROWS", 1)
    with pytest.raises(SourceError, match="more than 1 rows"):
        fetch_rows(source(), env={"DESK_DB_URL": db_url})


def test_the_read_is_rolled_back(db_url: str, tmp_path: Path) -> None:
    # A writing statement that slipped past the profile's check still changes nothing.
    sneaky = TableSource.model_construct(kind="sql", url_env="DESK_DB_URL",
                                         query="DELETE FROM orders WHERE order_no = 'ON-1' RETURNING order_no")
    columns, rows = fetch_rows(sneaky, env={"DESK_DB_URL": db_url})
    assert columns == ["order_no"] and rows == [{"order_no": "ON-1"}]
    with sqlite3.connect(tmp_path / "desk.db") as conn:
        assert conn.execute("SELECT count(*) FROM orders").fetchone()[0] == 2
    conn.close()
