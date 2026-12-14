"""Where SUB-Qperator keeps its files, and the switches it reads from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(os.environ.get("SUB_QPERATOR_ROOT") or Path(__file__).resolve().parents[3])


@dataclass(frozen=True)
class Config:
    data: Path
    root: Path = ROOT
    demo: bool = False
    demo_desk: str = "desk-v2r"
    free: bool = False
    web: Path = ROOT / "web" / "dist"
    replays: Path = ROOT / "data" / "replays"
    results: Path = ROOT / "results" / "summary.json"

    @classmethod
    def from_env(cls, data: Path | None = None) -> Config:
        env = os.environ
        return cls(
            data=Path(data or env.get("SUB_QPERATOR_DATA") or "var").resolve(),
            demo=env.get("SUB_QPERATOR_DEMO") == "1",
            demo_desk=env.get("SUB_QPERATOR_DEMO_DESK") or cls.demo_desk,
            free=env.get("SUBQ_FREE") == "1",
            web=Path(env.get("SUB_QPERATOR_WEB") or cls.web),
            replays=Path(env.get("SUB_QPERATOR_REPLAYS") or cls.replays),
            results=Path(env.get("SUB_QPERATOR_RESULTS") or cls.results),
        )

    @property
    def demo_folder(self) -> Path:
        """The benchmark desk the demo starts from: its tables, and its dev mails when no demo set is chosen."""
        return self.root / "data" / self.demo_desk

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
