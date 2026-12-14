"""The services the routes, the worker and the CLI share, built once by ``main.build_services``."""

from __future__ import annotations

from dataclasses import dataclass

from sub_qperator.app.repositories.db import Database
from sub_qperator.app.services.changes import DeskChanges
from sub_qperator.app.services.connections import Connections
from sub_qperator.app.services.health import HealthService
from sub_qperator.app.services.ingest import Ingest
from sub_qperator.app.services.mail_oauth import MailOAuth
from sub_qperator.app.services.queue import Queue
from sub_qperator.app.services.reading import Reader
from sub_qperator.app.services.results import Results
from sub_qperator.app.services.review import Review
from sub_qperator.app.services.rulebook import DeskRules
from sub_qperator.app.services.setup import Setup
from sub_qperator.app.services.tables import Tables
from sub_qperator.app.services.triage import Triager
from sub_qperator.app.services.usage import UsageService
from sub_qperator.app.shared.config import Config
from sub_qperator.app.worker import Worker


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
