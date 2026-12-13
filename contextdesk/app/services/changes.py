"""What changed on the desk: ask the whole desk about each watched field, one request each, and keep the latest report."""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from contextdesk.app.repositories.files import SetupFiles
from contextdesk.app.schemas import ChangesOut
from contextdesk.app.services.desk import DeskCache
from contextdesk.app.services.usage import Budget
from contextdesk.app.shared.errors import Held
from contextdesk.app.shared.logging import logger
from contextdesk.engine.changes import find_changes
from contextdesk.engine.client import LLMClient
from contextdesk.engine.limits import BudgetExceeded, TokenGate

log = logger("changes")


class DeskChanges:
    def __init__(self, *, setup: SetupFiles, desk: DeskCache, budget: Budget, gate: TokenGate,
                 client: LLMClient | None, path: Path, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self.setup = setup
        self.desk = desk
        self.budget = budget
        self.gate = gate
        self.client = client
        self.path = path
        self.clock = clock
        self._running = threading.Event()

    def latest(self) -> ChangesOut:
        stored = ChangesOut.model_validate_json(self.path.read_text(encoding="utf-8")) if self.path.exists() else ChangesOut()
        return stored.model_copy(update={"running": self._running.is_set(), "fields": self.setup.profile().watch})

    def start(self) -> ChangesOut:
        """Ask in the background; the page polls ``latest``. Raises ``Held`` when there is no model."""
        if self.client is None:
            raise Held("No model is set up: give a SubQ API key, or import recorded answers.")
        if not self._running.is_set():
            self._running.set()
            threading.Thread(target=self._run_logged, daemon=True).start()
        return self.latest()

    def _run_logged(self) -> None:
        try:
            self.run()
        except Exception:  # a failed run leaves the last report in place
            log.exception("what changed failed")
        finally:
            self._running.clear()

    def run(self) -> ChangesOut:
        """Every watched field, one request each over the whole desk, written as the latest report."""
        assert self.client is not None
        profile = self.setup.profile()
        desk = self.desk.base(profile).desk
        reports = []
        for key in profile.watch:
            try:
                report, raw, _ = find_changes(profile, desk, key, self.client, gate=self.gate, budget=self.budget.guard())
            except BudgetExceeded as exc:
                raise Held(f"Held by the budget: {exc}.") from exc
            if report.usage is not None and not raw.extra.get("replayed"):
                self.budget.record({"purpose": "changes", "field": key, **report.usage.model_dump(mode="json"), "error": report.error})
            reports.append(report)
        out = ChangesOut(reports=reports, at=self.clock(), orders=len(desk.history))
        self.path.write_text(out.model_dump_json(indent=1), encoding="utf-8")
        return out
