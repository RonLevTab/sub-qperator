"""The app's settings: one row per key, each value stored as JSON."""

from __future__ import annotations

import json
from typing import Protocol

from sub_qperator.app.models import AppSettings
from sub_qperator.app.repositories.db import Database


class SettingsRepo(Protocol):
    def get(self) -> AppSettings: ...
    def put(self, settings: AppSettings) -> None: ...


class SqliteSettings:
    def __init__(self, db: Database) -> None:
        self.db = db

    def get(self) -> AppSettings:
        with self.db.read() as c:
            rows = c.execute("SELECT key, value FROM settings").fetchall()
        stored = {r["key"]: json.loads(r["value"]) for r in rows if r["key"] in AppSettings.model_fields}
        return AppSettings.model_validate(stored)

    def put(self, settings: AppSettings) -> None:
        with self.db.tx() as c:
            c.executemany(
                "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                [(key, json.dumps(value)) for key, value in settings.model_dump(mode="json").items()],
            )
