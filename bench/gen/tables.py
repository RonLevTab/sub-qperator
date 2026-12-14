"""The desk's tables as CSV files, and each customer's history size in tokens."""

from __future__ import annotations

import csv
import io
from collections import Counter
from pathlib import Path
from typing import Any

from bench.desk.config import DEPARTMENTS, OFFICES
from bench.desk.entities import Site, World
from bench.desk.orders import OrderDraw
from sub_qperator.engine.limits import CHARS_PER_TOKEN
from sub_qperator.fieldtypes import canonical

BIG_TOKENS = 120_000  # a customer whose history alone does not fit a 128k model
CUSTOMER_COLUMNS = ["code", "name", "email_domain", "street", "postcode", "city", "country"]
SITE_COLUMNS = ["code", "name", "street", "postcode", "city", "country", "active"]


def cells(row: dict[str, Any], columns: list[str]) -> list[str]:
    return [canonical(row.get(c)) for c in columns]


def write_csv(path: Path, columns: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(columns)
        for row in rows:
            writer.writerow(cells(row, columns))


def order_rows(history: list[OrderDraw]) -> list[dict[str, Any]]:
    return [{"order_no": o.order_no, "order_date": o.day, **o.keyed} for o in history]


def customer_tokens(history: list[OrderDraw], keys: list[str]) -> dict[str, int]:
    """Each customer's rows of orders.csv, in tokens."""
    columns, chars = ["order_no", "order_date", *keys], Counter()
    for row in order_rows(history):
        line = io.StringIO()
        csv.writer(line, lineterminator="\n").writerow(cells(row, columns))
        chars[row["customer_code"]] += len(line.getvalue())
    return {code: round(n / CHARS_PER_TOKEN) for code, n in chars.items()}


def customer_rows(world: World) -> list[dict[str, Any]]:
    return sorted(({"code": c.code, "name": c.name, "email_domain": c.email_domain, "street": c.street,
                    "postcode": c.postcode, "city": c.city.name, "country": c.country} for c in world.customers),
                  key=lambda r: r["code"])


def site_rows(sites: list[Site]) -> list[dict[str, Any]]:
    return sorted(({"code": s.code, "name": s.name, "street": s.street, "postcode": s.postcode, "city": s.city.name,
                    "country": s.country, "active": "Y" if s.active else "N"} for s in sites), key=lambda r: r["code"])


def write_directory(folder: Path, keys: list[str], world: World, history: list[OrderDraw]) -> None:
    """A desk's orders, customers and sites."""
    write_csv(folder / "orders.csv", ["order_no", "order_date", *keys], order_rows(history))
    write_csv(folder / "customers.csv", CUSTOMER_COLUMNS, customer_rows(world))
    write_csv(folder / "sites.csv", SITE_COLUMNS, site_rows(world.sites))


def write_tables(out: Path, keys: list[str], world: World, history: list[OrderDraw]) -> None:
    write_directory(out / "tables", keys, world, history)
    for name, rows in (("offices", OFFICES), ("departments", DEPARTMENTS)):
        write_csv(out / "tables" / f"{name}.csv", ["code", "name", "description"],
                  [dict(zip(("code", "name", "description"), r)) for r in rows])
