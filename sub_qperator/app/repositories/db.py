"""The SQLite database: WAL mode, and one transaction per unit of work, shared by nested calls in a thread."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

SCHEMA_VERSION = 3

# what turns a database of the version before into this version, run before SCHEMA
MIGRATIONS: dict[int, list[str]] = {
    2: [
        "ALTER TABLE orders ADD COLUMN order_index INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE orders ADD COLUMN order_count INTEGER NOT NULL DEFAULT 1",
        "ALTER TABLE orders ADD COLUMN mail_summary TEXT",
        "DROP INDEX IF EXISTS orders_mail",
    ],
    3: [
        "ALTER TABLE orders ADD COLUMN rulebook_id INTEGER",
        "ALTER TABLE orders ADD COLUMN rule_alert TEXT",
    ],
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS mails (
    id TEXT PRIMARY KEY,
    connector TEXT NOT NULL,
    ref TEXT,
    message_id TEXT,
    sender TEXT NOT NULL,
    subject TEXT NOT NULL,
    received_at TEXT NOT NULL,
    sha256 TEXT NOT NULL UNIQUE,
    raw_path TEXT NOT NULL,
    mail_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS mails_message_id ON mails (message_id);
CREATE INDEX IF NOT EXISTS mails_received ON mails (received_at);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY,
    mail_id TEXT NOT NULL REFERENCES mails (id) ON DELETE CASCADE,
    order_index INTEGER NOT NULL DEFAULT 0,
    order_count INTEGER NOT NULL DEFAULT 1,
    mail_summary TEXT,
    status TEXT NOT NULL CHECK (status IN
        ('received', 'queued', 'running', 'review', 'approved', 'failed', 'held', 'not_order')),
    status_reason TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    rerun_note TEXT,
    profile_hash TEXT,
    triage TEXT,
    extraction TEXT,
    draft TEXT,
    approved TEXT,
    order_no TEXT UNIQUE,
    customer_code TEXT,
    flag_count INTEGER NOT NULL DEFAULT 0,
    habit_count INTEGER NOT NULL DEFAULT 0,
    queued_at TEXT,
    started_at TEXT,
    finished_at TEXT,
    approved_at TEXT,
    rulebook_id INTEGER,
    rule_alert TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS orders_status ON orders (status, queued_at, id);
CREATE UNIQUE INDEX IF NOT EXISTS orders_mail_index ON orders (mail_id, order_index);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    order_id INTEGER REFERENCES orders (id) ON DELETE SET NULL,
    purpose TEXT NOT NULL,
    model TEXT,
    effort TEXT,
    cache_key TEXT,
    prompt_version TEXT,
    est_tokens INTEGER NOT NULL DEFAULT 0,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    cached_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    reasoning_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 1,
    finish_reason TEXT,
    ok INTEGER NOT NULL,
    error TEXT,
    replayed INTEGER NOT NULL DEFAULT 0,
    started_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS runs_order ON runs (order_id);

CREATE TABLE IF NOT EXISTS desk_rows (
    id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders (id) ON DELETE CASCADE,
    order_no TEXT NOT NULL UNIQUE,
    customer_code TEXT,
    order_date TEXT NOT NULL,
    row_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS desk_rows_order ON desk_rows (order_id);

CREATE TABLE IF NOT EXISTS corrections (
    id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders (id) ON DELETE CASCADE,
    order_no TEXT NOT NULL,
    customer_code TEXT,
    field TEXT NOT NULL,
    model_value TEXT NOT NULL,
    human_value TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS corrections_order ON corrections (order_id);

CREATE TABLE IF NOT EXISTS deliveries (
    id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders (id) ON DELETE CASCADE,
    connector TEXT NOT NULL,
    ok INTEGER NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    paths TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS deliveries_order ON deliveries (order_id);

CREATE TABLE IF NOT EXISTS rulebooks (
    id INTEGER PRIMARY KEY,
    status TEXT NOT NULL CHECK (status IN ('building', 'ready', 'failed')),
    method TEXT NOT NULL,
    mails INTEGER NOT NULL DEFAULT 0,
    mails_through TEXT,
    summary TEXT NOT NULL DEFAULT '',
    error TEXT,
    usage TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS rules (
    rulebook_id INTEGER NOT NULL REFERENCES rulebooks (id) ON DELETE CASCADE,
    id TEXT NOT NULL,
    field TEXT NOT NULL,
    covers TEXT NOT NULL CHECK (covers IN ('sites', 'customers', 'countries', 'all')),
    codes TEXT NOT NULL DEFAULT '[]',
    replaces TEXT NOT NULL DEFAULT '',
    value TEXT NOT NULL,
    starts TEXT,
    ends TEXT,
    state TEXT NOT NULL CHECK (state IN ('in_force', 'postponed', 'withdrawn')),
    mail TEXT NOT NULL DEFAULT '',
    mail_id TEXT NOT NULL DEFAULT '',
    quote TEXT NOT NULL DEFAULT '',
    later TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    flags TEXT NOT NULL DEFAULT '[]',
    verified INTEGER NOT NULL,
    PRIMARY KEY (rulebook_id, id)
);
"""


SET_VERSION = (
    "INSERT INTO meta (key, value) VALUES ('schema_version', ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value"
)


def stamp(moment: datetime | None = None) -> str:
    """A moment as UTC ISO text, so that text order is time order."""
    return (moment or datetime.now(UTC)).astimezone(UTC).isoformat()


def loads(text: str | None) -> Any:
    return json.loads(text) if text else None


def _version(conn: sqlite3.Connection) -> int:
    """The stored schema version; a new database is at the current one and needs no migration."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'meta'").fetchone():
        return SCHEMA_VERSION
    row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
    return int(row["value"]) if row else SCHEMA_VERSION


class Database:
    def __init__(self, path: Path | str) -> None:
        self._memory = str(path) == ":memory:"
        self.path = f"file:sub-qperator-{uuid4().hex}?mode=memory&cache=shared" if self._memory else str(path)
        self._local = threading.local()
        self._keeper = self._connect() if self._memory else None  # a shared in-memory database lives while a connection is open
        self._migrate()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, isolation_level=None, uri=self._memory, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 30000")
        return conn

    def _migrate(self) -> None:
        conn = self._connect()
        try:
            if not self._memory:
                conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("BEGIN IMMEDIATE")  # each step and its version stamp land together, or neither does
            for version in range(_version(conn) + 1, SCHEMA_VERSION + 1):
                for statement in MIGRATIONS.get(version, []):
                    conn.execute(statement)
                conn.execute(SET_VERSION, (str(version),))
            conn.execute("COMMIT")
            conn.executescript(SCHEMA)
            conn.execute(SET_VERSION, (str(SCHEMA_VERSION),))
        finally:
            conn.close()

    @contextmanager
    def tx(self, write: bool = True) -> Iterator[sqlite3.Connection]:
        current: sqlite3.Connection | None = getattr(self._local, "conn", None)
        if current is not None:
            yield current
            return
        conn = self._connect()
        self._local.conn = conn
        try:
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            self._local.conn = None
            conn.close()

    def read(self) -> AbstractContextManager[sqlite3.Connection]:
        return self.tx(write=False)

    def schema_version(self) -> int:
        with self.read() as c:
            return int(c.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()["value"])
