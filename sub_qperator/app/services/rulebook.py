"""The desk's rulebook: Savant reads every mail the desk was sent, in one request, and writes the notices as rules.

A notice the triage spots marks the rulebook stale; the worker rebuilds it at most every 15 minutes, and once a
day when mail came in. Each build is kept. When a build adds a rule that would change an order waiting for review,
that order gets an alert, with no model call.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sub_qperator.app.models import RuleAlert, RunRecord, StoredRulebook
from sub_qperator.app.repositories.files import SetupFiles
from sub_qperator.app.repositories.orders import OrderRepo
from sub_qperator.app.repositories.rules import RulesRepo
from sub_qperator.app.repositories.runs import RunRepo
from sub_qperator.app.schemas import RulesOut
from sub_qperator.app.services.desk import DeskCache
from sub_qperator.app.services.usage import Budget
from sub_qperator.app.shared.errors import Held
from sub_qperator.app.shared.logging import logger
from sub_qperator.engine.client import LLMClient
from sub_qperator.engine.limits import BudgetExceeded, TokenGate
from sub_qperator.engine.rulebook import build, countries_of, covers, in_force
from sub_qperator.fieldtypes import canonical
from sub_qperator.types import Mail, Profile, Rule

log = logger("rulebook")
REFRESH_EVERY = timedelta(minutes=15)
DAILY = timedelta(hours=24)


def signature(rule: Rule) -> tuple[Any, ...]:
    """What a rule says, whatever its id in a build."""
    return rule.field, rule.covers, tuple(sorted(rule.codes)), rule.replaces, rule.value, rule.starts, rule.ends


def _same(a: Any, b: Any) -> bool:
    return str(canonical(a) if a is not None else "").strip().casefold() == str(b).strip().casefold()


def _day(profile: Profile, values: dict[str, Any]) -> date | None:
    key = next((f.key for f in profile.fields if f.role == "pickup.date"), None)
    try:
        return date.fromisoformat(str(values.get(key))[:10]) if key and values.get(key) else None
    except ValueError:
        return None


def changes(profile: Profile, rule: Rule, values: dict[str, Any], countries: dict[str, str]) -> bool:
    """Whether a rule would change this order: it covers it on its day, and the order carries another value (the
    one it replaces, when it names one)."""
    day = _day(profile, values)
    if day is None or rule.starts is None or day < rule.starts or (rule.ends is not None and day > rule.ends):
        return False
    current = values.get(rule.field)
    if _same(current, rule.value) or (rule.replaces and not _same(current, rule.replaces)):
        return False
    return covers(profile, rule, values, countries)


class DeskRules:
    def __init__(self, *, rules: RulesRepo, orders: OrderRepo, runs: RunRepo, setup: SetupFiles, desk: DeskCache,
                 budget: Budget, gate: TokenGate, client: LLMClient | None,
                 mailbox: Callable[[datetime], list[dict[str, Any]]],
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self.rules = rules
        self.orders = orders
        self.runs = runs
        self.setup = setup
        self.desk = desk
        self.budget = budget
        self.gate = gate
        self.client = client
        self.mailbox = mailbox
        self.clock = clock
        self._running = threading.Event()
        self._stale = threading.Event()

    def current(self) -> StoredRulebook | None:
        return self.rules.current()

    def out(self) -> RulesOut:
        newest = self.rules.newest()
        return RulesOut(current=self.rules.current(), building=self._running.is_set(), stale=self._stale.is_set(),
                        last_error=newest.error if newest is not None and newest.status == "failed" else None)

    def building(self) -> bool:
        return self._running.is_set()

    def stale(self) -> bool:
        return self._stale.is_set()

    def mark_stale(self) -> None:
        """A notice came in: the next tick rebuilds, when the last build is old enough."""
        self._stale.set()

    def for_mail(self, mail: Mail) -> tuple[int | None, list[Rule]]:
        """The rulebook in use and its rules in force on the mail's day."""
        book = self.rules.current()
        return (book.id, in_force(book.rules, mail.received_at.date())) if book else (None, [])

    def due(self) -> bool:
        if self.client is None or self._running.is_set():
            return False
        newest = self.rules.newest()
        if newest is None:
            return self._stale.is_set() or bool(self.mailbox(self.clock()))
        age = self.clock() - newest.started_at
        return (self._stale.is_set() and age >= REFRESH_EVERY) or age >= DAILY

    def tick(self) -> bool:
        """Start a build when one is due; the worker calls this between orders."""
        if not self.due():
            return False
        self.start()
        return True

    def start(self) -> None:
        """Build in the background. Raises ``Held`` when there is no model."""
        if self.client is None:
            raise Held("No model is set up: give a SubQ API key, or import recorded answers.")
        if not self._running.is_set():
            self._running.set()
            threading.Thread(target=self._run_logged, daemon=True).start()

    def _run_logged(self) -> None:
        try:
            self.run()
        except Exception:  # a failed build leaves the last rulebook in use
            log.exception("rulebook build failed")
        finally:
            self._running.clear()

    def run(self) -> StoredRulebook | None:
        """One read of the whole mailbox and the directories; kept as a new build, the old one in use until it lands."""
        assert self.client is not None
        self._stale.clear()
        profile = self.setup.profile()
        base = self.desk.base(profile)
        desk = replace(base.desk, history=[], recent=[], corrections=[], mailbox=self.mailbox(self.clock()))
        previous = self.rules.current()
        started = self.clock()
        book_id = self.rules.start("whole", started)
        had_notices = previous is not None and any(r.verified for r in previous.rules)
        for attempt in (1, 2):
            try:
                book, raw, request = build(profile, desk, self.client, gate=self.gate, budget=self.budget.guard())
            except BudgetExceeded as exc:
                self.rules.fail(book_id, f"Held by the budget: {exc}.", self.clock())
                raise Held(f"Held by the budget: {exc}.") from exc
            except Exception as exc:
                self.rules.fail(book_id, f"{type(exc).__name__}: {exc}", self.clock())
                raise
            empty = book.error is None and not any(r.verified for r in book.rules)
            if empty and had_notices and attempt == 2:  # an empty answer never replaces notices in use
                book.error = "No notice passed the checks, asked twice; the last build stays in use."
            self._record(book, raw, request, started)
            if not (empty and had_notices):
                break
        self.rules.finish(book_id, book, self.clock())
        stored = self.rules.get(book_id)
        if stored is not None and stored.status == "ready":
            self.alert(profile, base.desk, previous, stored)
        return stored

    def _record(self, book: Any, raw: Any, request: Any, started: datetime) -> None:
        usage = book.usage
        if usage is None:
            return
        replayed = bool(raw.extra.get("replayed"))
        self.runs.add(RunRecord(
            order_id=None, purpose="rulebook", model=raw.model, effort="low", cache_key=request.cache_key,
            prompt_version=request.prompt_version, est_tokens=request.est_tokens, prompt_tokens=usage.prompt_tokens,
            cached_tokens=usage.cached_tokens, completion_tokens=usage.completion_tokens,
            reasoning_tokens=usage.reasoning_tokens, cost_usd=float(usage.cost_usd), latency_ms=usage.latency_ms,
            attempts=usage.attempts, finish_reason=usage.finish_reason, ok=book.error is None, error=book.error,
            replayed=replayed, started_at=started))
        if not replayed:
            self.budget.record({"purpose": "rulebook", **usage.model_dump(mode="json"), "error": book.error})

    def alert(self, profile: Profile, desk: Any, previous: StoredRulebook | None, book: StoredRulebook) -> int:
        """Mark each open order a rule new in this build would change. Returns how many were marked."""
        known = {signature(r) for r in previous.rules} if previous else set()
        new = [r for r in in_force(book.rules, self.clock().date()) if signature(r) not in known]
        if not new:
            return 0
        countries = countries_of(profile, desk)
        marked = 0
        for order in self.orders.open_readings():
            values = order.extraction.values if order.extraction else {}
            rule = next((r for r in new if changes(profile, r, values, countries)), None)
            if rule is None:
                continue
            sender = rule.mail.split(" | ")[1].removeprefix("From: ") if rule.mail.count(" | ") >= 1 else ""
            self.orders.set_rule_alert(order.id, RuleAlert(
                rulebook_id=book.id, rule_id=rule.id, field=rule.field, value=rule.value,
                message=f"A notice changed this since it was read: {rule.field} is {rule.value} from {rule.starts} "
                        f"({sender}). Run again to apply it."))
            marked += 1
        return marked
