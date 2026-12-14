"""The app, wired in layers: repositories, then services, then routes. The CLI builds the same services."""

from __future__ import annotations

import os
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from sub_qperator.app.container import Services
from sub_qperator.app.replay import ReplayClassifier, ReplayClient
from sub_qperator.app.repositories.db import Database
from sub_qperator.app.repositories.deliveries import SqliteDeliveries
from sub_qperator.app.repositories.files import MailFiles, SetupFiles
from sub_qperator.app.repositories.mails import SqliteMails
from sub_qperator.app.repositories.memory import SqliteMemory
from sub_qperator.app.repositories.orders import SqliteOrders
from sub_qperator.app.repositories.rules import SqliteRules
from sub_qperator.app.repositories.runs import SqliteRuns
from sub_qperator.app.repositories.settings import SqliteSettings
from sub_qperator.app.routes import ROUTERS
from sub_qperator.app.schemas import ErrorBody, ErrorItem, LineError
from sub_qperator.app.services.changes import DeskChanges
from sub_qperator.app.services.connections import Connections
from sub_qperator.app.services.delivery import Delivery
from sub_qperator.app.services.desk import DeskCache
from sub_qperator.app.services.health import HealthService
from sub_qperator.app.services.ingest import Ingest
from sub_qperator.app.services.mail_oauth import MailOAuth, SecretStore
from sub_qperator.app.services.memory import DeskMemory
from sub_qperator.app.services.queue import Queue
from sub_qperator.app.services.reading import Reader
from sub_qperator.app.services.results import Results
from sub_qperator.app.services.review import Review
from sub_qperator.app.services.rulebook import DeskRules
from sub_qperator.app.services.seed import demo_notices, prepare, queue_demo
from sub_qperator.app.services.setup import Setup
from sub_qperator.app.services.tables import Tables
from sub_qperator.app.services.triage import Triager
from sub_qperator.app.services.usage import Budget, UsageService
from sub_qperator.app.shared.config import Config
from sub_qperator.app.shared.errors import (
    BadTemplate,
    Conflict,
    DomainError,
    Held,
    Invalid,
    NotFound,
    Unauthorized,
    Unreachable,
)
from sub_qperator.app.worker import Worker
from sub_qperator.engine.client import LLMClient, SubQClient
from sub_qperator.engine.limits import TokenGate
from sub_qperator.engine.triage import Classifier, SnapClassifier

CORS_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
STATUS: dict[type[DomainError], int] = {NotFound: 404, Conflict: 409, Invalid: 422, Held: 423, Unauthorized: 401,
                                        Unreachable: 502}


def choose_client(config: Config, client: LLMClient | None) -> tuple[Literal["live", "replay", "none"], LLMClient | None]:
    """Savant with a key; else the recorded readings, when there are any; else nothing, and the queue waits."""
    if client is not None:
        return ("replay" if isinstance(client, ReplayClient) else "live"), client
    if os.environ.get("SUBQ_API_KEY"):
        return "live", SubQClient()
    replay = ReplayClient(config.replays)
    return ("replay", replay) if replay.count() else ("none", None)


def choose_classifier(config: Config) -> Classifier | None:
    if os.environ.get("SUBQ_API_KEY"):
        return SnapClassifier()
    replay = ReplayClassifier(config.replays / "triage")
    return replay if replay.count() else None


def build_services(config: Config, client: LLMClient | None = None, classifier: Classifier | None = None) -> Services:
    prepare(config)
    db = Database(config.db)
    mails, orders, runs, settings = SqliteMails(db), SqliteOrders(db), SqliteRuns(db), SqliteSettings(db)
    deliveries = SqliteDeliveries(db)
    setup_files, mail_files = SetupFiles(config.data), MailFiles(config.data)
    secret_store = SecretStore(config.data / "secrets.env")
    secret_store.load()  # a connected mailbox's token, under the name its connector reads
    llm, client = choose_client(config, client)
    classifier = classifier if classifier is not None else choose_classifier(config)
    nudge = threading.Event()
    desk = DeskCache(config.tables)
    memory = DeskMemory(SqliteMemory(db))
    budget = Budget(config.ledger, free=config.free, cap=lambda: settings.get().budget_cap_usd)
    delivery = Delivery(deliveries=deliveries, setup=setup_files)
    ingest = Ingest(mails=mails, orders=orders, files=mail_files, setup=setup_files, tx=db.tx, wake=nudge.set)
    gate = TokenGate()  # one gate: a reading and a question about the desk share SubQ's limits
    reader = Reader(orders=orders, mails=mails, runs=runs, mail_files=mail_files, setup=setup_files, desk=desk,
                    memory=memory, settings=settings, budget=budget, gate=gate, client=client, tx=db.tx)
    rules = DeskRules(rules=SqliteRules(db), orders=orders, runs=runs, setup=setup_files, desk=desk, budget=budget,
                      gate=gate, client=client, mailbox=reader.mailbox_before)
    reader.rules = rules.for_mail
    triage = Triager(orders=orders, mails=mails, runs=runs, settings=settings, classifier=classifier,
                     on_notice=rules.mark_stale)
    queue = Queue(orders=orders, mails=mails, runs=runs, deliveries=deliveries, mail_files=mail_files,
                  setup=setup_files, desk=desk, memory=memory, delivery=delivery)
    services = Services(
        config=config, db=db, ingest=ingest, triage=triage, reader=reader, queue=queue,
        review=Review(orders=orders, setup=setup_files, settings=settings, desk=desk, memory=memory,
                      delivery=delivery, queue=queue, tx=db.tx, wake=nudge.set),
        setup=Setup(files=setup_files, settings=settings, orders=orders, wake=nudge.set),
        tables=Tables(files=setup_files, desk=desk, memory=memory),
        connections=Connections(files=setup_files),
        mail_oauth=MailOAuth(files=setup_files, store=secret_store),
        usage=UsageService(runs),
        health=HealthService(llm=llm, model=getattr(client, "model", None), triage=classifier is not None,
                             budget=budget, setup=setup_files, desk=desk, memory=memory, mails=mails,
                             orders=orders, settings=settings),
        results=Results(config.results),
        changes=DeskChanges(setup=setup_files, desk=desk, budget=budget, gate=gate, client=client,
                            path=config.data / "changes.json"),
        rules=rules,
        worker=Worker(triage=triage, reader=reader, ingest=ingest, settings=settings, nudge=nudge, rules=rules.tick),
    )
    if config.demo:
        demo_notices(config, rules.rules)
        queue_demo(config, ingest)
    return services


async def error_response(request: Request, exc: Exception) -> JSONResponse:
    """The one mapping from what went wrong to the answer: a status code and an ``ErrorBody``."""
    if isinstance(exc, RequestValidationError):
        items = [ErrorItem(loc=list(e["loc"]), msg=e["msg"], type=e["type"]) for e in exc.errors()]
        body, status = ErrorBody(detail=items, message="The request is not valid."), 422
    else:
        assert isinstance(exc, DomainError)
        status = next((code for kind, code in STATUS.items() if isinstance(exc, kind)), 400)
        body = ErrorBody(detail=_detail(exc), message=exc.message)
    return JSONResponse(body.model_dump(mode="json"), status_code=status)


def _detail(exc: DomainError) -> list[ErrorItem] | LineError | str:
    if isinstance(exc, BadTemplate):
        return LineError(line=exc.line, message=exc.message)
    if isinstance(exc, Invalid) and exc.errors:
        return [ErrorItem(loc=list(e.loc), msg=e.msg, type=e.type) for e in exc.errors]
    return exc.message


def serve_spa(app: FastAPI, web: Path) -> None:
    """The built frontend, with index.html for every path that is not a file, so client routes load."""
    root = web.resolve()
    index = root / "index.html"
    if not index.is_file():
        return

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise NotFound(f"No API route /{path}.")
        target = (root / path).resolve()
        return FileResponse(target if path and target.is_file() and target.is_relative_to(root) else index)


def create_app(data_dir: Path | None = None, client: LLMClient | None = None, start_threads: bool = True,
               classifier: Classifier | None = None) -> FastAPI:
    services = build_services(Config.from_env(data_dir), client, classifier)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if start_threads:
            services.worker.start()
        try:
            yield
        finally:
            services.worker.stop()

    app = FastAPI(title="SUB-Qperator", version="0.1.0", lifespan=lifespan,
                  description="Order entry that reads the whole desk in one request, on SubQ Savant.")
    app.state.services = services
    app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])
    app.add_exception_handler(DomainError, error_response)
    app.add_exception_handler(RequestValidationError, error_response)
    for router in ROUTERS:
        app.include_router(router)
    serve_spa(app, services.config.web)
    return app
