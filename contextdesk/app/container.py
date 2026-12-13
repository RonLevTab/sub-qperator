"""The services the routes, the worker and the CLI share, built once by ``main.build_services``."""

from __future__ import annotations

from dataclasses import dataclass

from contextdesk.app.repositories.db import Database
from contextdesk.app.services.changes import DeskChanges
from contextdesk.app.services.connections import Connections
from contextdesk.app.services.health import HealthService
from contextdesk.app.services.ingest import Ingest
from contextdesk.app.services.queue import Queue
from contextdesk.app.services.reading import Reader
from contextdesk.app.services.results import Results
from contextdesk.app.services.review import Review
from contextdesk.app.services.setup import Setup
from contextdesk.app.services.tables import Tables
from contextdesk.app.services.triage import Triager
from contextdesk.app.services.usage import UsageService
from contextdesk.app.shared.config import Config
from contextdesk.app.worker import Worker


@dataclass
class Services:
    config: Config
    db: Database
    ingest: Ingest
    triage: Triager
    reader: Reader
    queue: Queue
    review: Review
    setup: Setup
    tables: Tables
    connections: Connections
    usage: UsageService
    health: HealthService
    results: Results
    changes: DeskChanges
    worker: Worker
