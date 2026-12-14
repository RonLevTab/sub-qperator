"""Is it an order? A cheap check before the whole-desk read. A doubt or a failure means the mail is read."""

from __future__ import annotations

from collections.abc import Callable, Collection
from datetime import UTC, datetime

from sub_qperator.app.models import OrderStatus, RunRecord
from sub_qperator.app.repositories.mails import MailRepo
from sub_qperator.app.repositories.orders import OrderRepo
from sub_qperator.app.repositories.runs import RunRepo
from sub_qperator.app.repositories.settings import SettingsRepo
from sub_qperator.app.shared.logging import logger
from sub_qperator.engine.triage import Classifier, failed

log = logger("triage")


# what an operator adds by hand is an order by intent; triage is for mailboxes
BY_HAND = frozenset({"paste", "typed", "document"})


class Triager:
    def __init__(self, *, orders: OrderRepo, mails: MailRepo, runs: RunRepo, settings: SettingsRepo,
                 classifier: Classifier | None, on_notice: Callable[[], None] = lambda: None,
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self.orders = orders
        self.mails = mails
        self.runs = runs
        self.settings = settings
        self.classifier = classifier
        self.on_notice = on_notice
        self.clock = clock

    def next(self, exclude: Collection[int] = ()) -> int | None:
        return self.orders.next_received(exclude)

    def triage(self, order_id: int) -> OrderStatus:
        order = self.orders.get(order_id)
        stored = self.mails.get(order.mail_id) if order else None
        if order is None or stored is None or order.status != "received":
            return order.status if order else "failed"
        if self.classifier is None or not self.settings.get().triage_enabled or stored.mail.connector in BY_HAND:
            self.orders.save_triage(order_id, None, "queued")
            return "queued"
        started = self.clock()
        try:
            result = self.classifier.classify(stored.mail)
        except Exception as exc:  # a failed triage must never drop a real order
            log.exception("triage of order %s failed", order_id)
            result = failed(exc, getattr(self.classifier, "model", "unknown"))
        ok = result.category != "unknown"
        self.runs.add(RunRecord(order_id=order_id, purpose="triage", model=result.model, latency_ms=result.latency_ms,
                                ok=ok, error=None if ok else result.reason, started_at=started))
        status: OrderStatus = "not_order" if result.decision == "not_order" else "queued"
        self.orders.save_triage(order_id, result, status)
        if result.category == "notice":  # the rulebook is rebuilt with it
            self.on_notice()
        return status
