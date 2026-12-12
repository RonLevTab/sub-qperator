"""First start: a data folder with the profile and the connectors; in demo mode a desk and its mails."""

from __future__ import annotations

import shutil
from pathlib import Path

from contextdesk.app.repositories.files import SetupFiles
from contextdesk.app.services.ingest import Ingest
from contextdesk.app.shared.config import Config
from contextdesk.types import ConnectorDef

DEMO_MAILS = 12


def prepare(config: Config) -> None:
    """Copy what a new data folder needs, never overwriting what is there."""
    for folder in (config.tables, config.templates, config.mails, config.outputs):
        folder.mkdir(parents=True, exist_ok=True)
    if not config.profile.exists():
        shutil.copyfile(config.root / "profiles" / "road-freight.yaml", config.profile)
    if not config.connectors.exists():
        SetupFiles(config.data).save_connectors([
            ConnectorDef(kind="folder", name="inbox", settings={"path": str(config.data / "inbox")}),
            ConnectorDef(kind="outbox", name="outbox", settings={"path": str(config.data / "outbox")}),
        ])
    desk = config.demo_folder / "tables"
    if config.demo and desk.is_dir() and not any(config.tables.iterdir()):
        shutil.copytree(desk, config.tables, dirs_exist_ok=True)


def demo_mails(config: Config) -> list[Path]:
    """The chosen demo mails, else the first dev mails of the demo desk."""
    chosen = config.root / "data" / "demo" / "mails"
    if chosen.is_dir():
        return sorted(chosen.glob("*.eml"))
    return sorted((config.demo_folder / "mails" / "dev").glob("*.eml"))[:DEMO_MAILS]


def queue_demo(config: Config, ingest: Ingest) -> int:
    """Queue the demo mails; one already stored is not queued again, so a restart adds nothing."""
    return sum(not ingest.raw(path.read_bytes(), connector="demo", ref=path.name).duplicate
               for path in demo_mails(config))
