"""The services the routes, the worker and the CLI share, built once by ``main.build_services``."""

from __future__ import annotations

from dataclasses import dataclass

from qperator.app.repositories.db import Database
from qperator.app.services.changes import DeskChanges
from qperator.app.services.connections import Connections
from qperator.app.services.health import HealthService
from qperator.app.services.ingest import Ingest
from qperator.app.services.mail_oauth import MailOAuth
from qperator.app.services.queue import Queue
from qperator.app.services.reading import Reader
from qperator.app.services.results import Results
from qperator.app.services.review import Review
from qperator.app.services.rulebook import DeskRules
from qperator.app.services.setup import Setup
from qperator.app.services.tables import Tables
from qperator.app.services.triage import Triager
from qperator.app.services.usage import UsageService
from qperator.app.shared.config import Config
from qperator.app.worker import Worker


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
    mail_oauth: MailOAuth
    usage: UsageService
    health: HealthService
    results: Results
    changes: DeskChanges
    rules: DeskRules
    worker: Worker
