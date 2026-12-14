"""The background: triage what arrived, read what is queued, poll the mailboxes. It calls services only."""

from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from sub_qperator.app.repositories.settings import SettingsRepo
from sub_qperator.app.services.ingest import Ingest
from sub_qperator.app.services.reading import Reader
from sub_qperator.app.services.triage import Triager
from sub_qperator.app.shared.logging import logger

log = logger("worker")

POOL_SIZE = 10
IDLE_WAIT_S = 2.0


class Worker:
    def __init__(self, *, triage: Triager, reader: Reader, ingest: Ingest, settings: SettingsRepo,
                 nudge: threading.Event, size: int = POOL_SIZE, rules: Callable[[], object] = lambda: None) -> None:
        self.triage = triage
        self.reader = reader
        self.ingest = ingest
        self.settings = settings
        self.nudge = nudge
        self.rules = rules
        self.size = size
        self._slots = threading.Semaphore(size)
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._triaging: set[int] = set()
        self._threads: list[threading.Thread] = []
        self._pool: ThreadPoolExecutor | None = None

    def run_once(self) -> bool:
        """Move the oldest waiting order one step, triage or reading; False when nothing waits."""
        order_id = self.triage.next()
        if order_id is not None:
            self.triage.triage(order_id)
            return True
        order = self.reader.claim()
        if order is None:
            return False
        self.reader.read(order)
        return True

    def drain(self, limit: int = 10_000) -> int:
        steps = 0
        while steps < limit and self.run_once():
            steps += 1
        return steps

    def recover(self) -> int:
        return self.reader.recover()

    def start(self) -> None:
        recovered = self.recover()
        if recovered:
            log.info("%d order(s) were being read when the app stopped: queued again", recovered)
        self._stop.clear()
        self._pool = ThreadPoolExecutor(max_workers=self.size, thread_name_prefix="sub-qperator-job")
        self._threads = [threading.Thread(target=target, name=name, daemon=True)
                         for target, name in ((self._dispatch, "sub-qperator-dispatch"), (self._schedule, "sub-qperator-poll"))]
        for thread in self._threads:
            thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        self.nudge.set()
        for thread in self._threads:
            thread.join(timeout)
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)
        self._threads, self._pool = [], None

    def _dispatch(self) -> None:
        while not self._stop.is_set():
            self.nudge.clear()
            while not self._stop.is_set() and self._slots.acquire(blocking=False):
                job = self._next_job()
                if job is None:
                    self._slots.release()
                    break
                assert self._pool is not None
                self._pool.submit(self._run, job)
            self.nudge.wait(IDLE_WAIT_S)

    def _next_job(self) -> Callable[[], object] | None:
        with self._lock:
            order_id = self.triage.next(self._triaging)
            if order_id is not None:
                self._triaging.add(order_id)
                return lambda: self._triage(order_id)
        order = self.reader.claim()
        return (lambda: self.reader.read(order)) if order is not None else None

    def _triage(self, order_id: int) -> None:
        try:
            self.triage.triage(order_id)
        finally:
            with self._lock:
                self._triaging.discard(order_id)

    def _run(self, job: Callable[[], object]) -> None:
        try:
            job()
        except Exception:  # one failed job must not stop the dispatcher
            log.exception("background job failed")
        finally:
            self._slots.release()
            self.nudge.set()

    def _schedule(self) -> None:
        while not self._stop.is_set():
            try:
                new = self.ingest.poll()
                if new:
                    log.info("%d new mail(s) from the mailboxes", new)
            except Exception:  # the next poll tries again
                log.exception("polling the mailboxes failed")
            try:
                self.rules()  # rebuilds the rulebook when a notice came in, or once a day
            except Exception:
                log.exception("the rulebook check failed")
            self._stop.wait(self.settings.get().poll_seconds)
