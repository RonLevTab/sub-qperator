"""Where ContextDesk keeps its files, and the switches it reads from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(os.environ.get("CONTEXTDESK_ROOT") or Path(__file__).resolve().parents[3])


@dataclass(frozen=True)
class Config:
    data: Path
    root: Path = ROOT
    demo: bool = False
    free: bool = False
    web: Path = ROOT / "web" / "dist"
    replays: Path = ROOT / "data" / "replays"
    results: Path = ROOT / "results" / "summary.json"

    @classmethod
    def from_env(cls, data: Path | None = None) -> Config:
        env = os.environ
        return cls(
            data=Path(data or env.get("CONTEXTDESK_DATA") or "var").resolve(),
            demo=env.get("CONTEXTDESK_DEMO") == "1",
            free=env.get("SUBQ_FREE") == "1",
            web=Path(env.get("CONTEXTDESK_WEB") or cls.web),
            replays=Path(env.get("CONTEXTDESK_REPLAYS") or cls.replays),
            results=Path(env.get("CONTEXTDESK_RESULTS") or cls.results),
        )

    @property
    def db(self) -> Path:
        return self.data / "app.db"

    @property
    def profile(self) -> Path:
        return self.data / "profile.yaml"

    @property
    def connectors(self) -> Path:
        return self.data / "connectors.yaml"

    @property
    def tables(self) -> Path:
        return self.data / "tables"

    @property
    def templates(self) -> Path:
        return self.data / "templates"

    @property
    def mails(self) -> Path:
        return self.data / "mails"

    @property
    def outputs(self) -> Path:
        return self.data / "outputs"

    @property
    def ledger(self) -> Path:
        return self.data / "ledger.jsonl"
