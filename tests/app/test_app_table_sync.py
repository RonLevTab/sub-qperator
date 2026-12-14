"""A table copied from the desk's database: the service, its route and the sync-tables command."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from appkit import FakeClassifier, FakeClient
from fastapi import FastAPI
from fastapi.testclient import TestClient

from sub_qperator import cli
from sub_qperator.app.container import Services
from sub_qperator.app.main import create_app
from sub_qperator.app.repositories.source_db import SourceError
from sub_qperator.app.services.tables import Tables
from sub_qperator.app.shared.errors import Invalid, NotFound, Unreachable

SOURCE = {"url_env": "DESK_DB_URL", "query": "SELECT * FROM orders ORDER BY order_no"}
PROFILE: dict[str, Any] = {
    "name": "sync-test",
    "tables": [
        {"name": "orders", "role": "history", "file": "orders.csv", "key": "order_no", "customer": "customer_code",
         "date": "order_date", "source": SOURCE},
        {"name": "customers", "role": "directory", "file": "customers.jsonl", "key": "code",
         "source": {"url_env": "DESK_DB_URL", "query": "SELECT code, name FROM customers ORDER BY code"}},
        {"name": "sites", "role": "directory", "file": "sites.csv", "key": "code"},
    ],
    "fields": [
        {"key": "customer_code", "label": "Customer", "type": "code", "table": "customers"},
        {"key": "gross_weight_kg", "label": "Weight", "type": "weight"},
    ],
}
OLD_ORDERS = "order_no,order_date,customer_code,gross_weight_kg\nON-1,2026-09-01,ACME01,1000\n"


@pytest.fixture
def desk_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "desk.db"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE orders (order_no TEXT, order_date TEXT, customer_code TEXT, gross_weight_kg REAL,"
                     " note TEXT)")
        conn.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?)", [
            ("ON-1", "2026-10-01", "ACME01", 24000.0, None),
            ("ON-2", "2026-10-03", "BOLT02", 13500.5, "frozen"),
            ("ON-3", "2026-10-05", "ACME01", None, ""),
        ])
        conn.execute("CREATE TABLE customers (code TEXT, name TEXT)")
        conn.executemany("INSERT INTO customers VALUES (?, ?)", [("ACME01", "Acme Steel NV"), ("BOLT02", "Bolt BV")])
    conn.close()
    monkeypatch.setenv("DESK_DB_URL", f"sqlite:///{path.as_posix()}")
    return path


def write_data(data: Path, profile: dict[str, Any] = PROFILE) -> Path:
    (data / "tables").mkdir(parents=True)
    (data / "profile.yaml").write_text(yaml.safe_dump(profile, sort_keys=False), encoding="utf-8")
    (data / "tables" / "orders.csv").write_text(OLD_ORDERS, encoding="utf-8")
    (data / "tables" / "customers.jsonl").write_text('{"code": "ACME01", "name": "Acme"}\n', encoding="utf-8")
    (data / "tables" / "sites.csv").write_text("code,name\nS001,Genk plant\n", encoding="utf-8")
    return data


@pytest.fixture
def data(tmp_path: Path) -> Path:
    return write_data(tmp_path / "data")


@pytest.fixture
def app(data: Path) -> FastAPI:
    return create_app(data, client=FakeClient(content="{}"), start_threads=False, classifier=FakeClassifier())


@pytest.fixture
def api(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as client:
        yield client


@pytest.fixture
def services(app: FastAPI) -> Services:
    return app.state.services


def test_sync_writes_the_history_as_csv_and_reports_as_an_upload(services: Services, data: Path, desk_db: Path):
    assert services.tables.synced() == ["orders", "customers"]
    result = services.tables.sync("orders")
    assert result.table.rows == 3 and result.table.columns == [
        "order_no", "order_date", "customer_code", "gross_weight_kg", "note"]
    assert (data / "tables" / "orders.csv").read_text(encoding="utf-8") == (
        "order_no,order_date,customer_code,gross_weight_kg,note\n"
        "ON-1,2026-10-01,ACME01,24000,\nON-2,2026-10-03,BOLT02,13500.5,frozen\nON-3,2026-10-05,ACME01,,\n")
    assert any("note" in p and "not a field" in p for p in result.problems)
    assert len(services.tables.desk.base(services.tables.files.profile()).desk.history) == 3
    shown = services.tables.rows("orders", "bolt", 10)
    assert shown.total == 1 and shown.rows[0]["order_no"] == "ON-2"


def test_sync_keeps_the_tables_format_jsonl_too(services: Services, data: Path, desk_db: Path):
    result = services.tables.sync("customers")
    assert result.problems == [] and result.table.rows == 2
    lines = (data / "tables" / "customers.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line) for line in lines] == [{"code": "ACME01", "name": "Acme Steel NV"},
                                                    {"code": "BOLT02", "name": "Bolt BV"}]


def test_a_table_without_a_source_or_name_is_refused(services: Services, data: Path):
    with pytest.raises(Invalid, match="no database source"):
        services.tables.sync("sites")
    with pytest.raises(NotFound):
        services.tables.sync("nobody")
    assert (data / "tables" / "sites.csv").read_text(encoding="utf-8") == "code,name\nS001,Genk plant\n"


def test_an_unreachable_database_keeps_the_old_file(services: Services, data: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("DESK_DB_URL", raising=False)
    with pytest.raises(Unreachable, match="orders could not be read.*DESK_DB_URL is not set"):
        services.tables.sync("orders")
    assert (data / "tables" / "orders.csv").read_text(encoding="utf-8") == OLD_ORDERS


def test_missing_required_columns_are_listed_and_nothing_is_written(services: Services, data: Path):
    def fetch(source, *, date_column=None):
        assert date_column == "order_date"
        return ["order_no", "gross_weight_kg"], [{"order_no": "ON-9", "gross_weight_kg": "1"}]

    tables = Tables(files=services.tables.files, desk=services.tables.desk, memory=services.tables.memory, fetch=fetch)
    with pytest.raises(Invalid) as caught:
        tables.sync("orders")
    assert [e.loc for e in caught.value.errors] == [("source", "query", "customer_code"),
                                                    ("source", "query", "order_date")]
    assert (data / "tables" / "orders.csv").read_text(encoding="utf-8") == OLD_ORDERS


def test_unreadable_cells_are_problems_as_on_an_upload(services: Services):
    def fetch(source, *, date_column=None):
        return (["order_no", "order_date", "customer_code", "gross_weight_kg"],
                [{"order_no": "ON-9", "order_date": "2026-11-30", "customer_code": "ACME01", "gross_weight_kg": "heavy"}])

    services.tables.fetch = fetch
    result = services.tables.sync("orders")
    assert result.table.rows == 1 and any("gross_weight_kg 'heavy'" in p for p in result.problems)


def test_the_sync_route(api: TestClient, services: Services, desk_db: Path):
    synced = api.post("/api/tables/orders/sync")
    assert synced.status_code == 200, synced.text
    assert synced.json()["table"]["rows"] == 3
    assert api.get("/api/tables/orders/rows").json()["total"] == 3
    assert api.post("/api/tables/sites/sync").status_code == 422
    assert api.post("/api/tables/nobody/sync").status_code == 404

    def down(source, *, date_column=None):
        raise SourceError("the database answered: connection refused")

    services.tables.fetch = down
    refused = api.post("/api/tables/orders/sync")
    assert refused.status_code == 502 and "connection refused" in refused.json()["message"]


@pytest.fixture
def no_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "load_env", lambda path: None)


def test_sync_tables_copies_every_table_with_a_source(no_dotenv: None, data: Path, desk_db: Path,
                                                      capsys: pytest.CaptureFixture[str]):
    cli.main(["sync-tables", "--data", str(data)])
    printed = capsys.readouterr().out
    assert "orders" in printed and "customers" in printed and "sites" not in printed
    assert "not a field" in printed
    assert "ON-3" in (data / "tables" / "orders.csv").read_text(encoding="utf-8")
    assert "Bolt BV" in (data / "tables" / "customers.jsonl").read_text(encoding="utf-8")


def test_sync_tables_one_by_name(no_dotenv: None, data: Path, desk_db: Path, capsys: pytest.CaptureFixture[str]):
    cli.main(["sync-tables", "--table", "customers", "--data", str(data)])
    assert "customers" in capsys.readouterr().out
    assert (data / "tables" / "orders.csv").read_text(encoding="utf-8") == OLD_ORDERS


def test_sync_tables_exits_1_after_the_others_when_one_fails(no_dotenv: None, data: Path, desk_db: Path,
                                                             capsys: pytest.CaptureFixture[str]):
    with pytest.raises(SystemExit) as caught:
        cli.main(["sync-tables", "--table", "sites", "--table", "customers", "--data", str(data)])
    assert caught.value.code == 1
    printed = capsys.readouterr()
    assert "sites: " in printed.err and "no database source" in printed.err
    assert "customers" in printed.out
    assert "Bolt BV" in (data / "tables" / "customers.jsonl").read_text(encoding="utf-8")


def test_sync_tables_says_so_when_no_table_has_a_source(no_dotenv: None, tmp_path: Path):
    plain = {**PROFILE, "tables": [{k: v for k, v in t.items() if k != "source"} for t in PROFILE["tables"]]}
    data = write_data(tmp_path / "plain", plain)
    with pytest.raises(SystemExit) as caught:
        cli.main(["sync-tables", "--data", str(data)])
    assert "No table of the profile has a database source" in str(caught.value.code)


def test_tables_say_which_are_copied_from_a_database(api: TestClient, data: Path):
    listed = {t["name"]: t["synced_from"] for t in api.get("/api/tables").json()}
    assert listed == {"orders": "DESK_DB_URL", "customers": "DESK_DB_URL", "sites": None}
    (data / "tables" / "customers.jsonl").unlink()
    missing = next(t for t in api.get("/api/tables").json() if t["name"] == "customers")
    assert missing["exists"] is False and missing["synced_from"] == "DESK_DB_URL"
