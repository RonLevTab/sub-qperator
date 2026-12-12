"""What an operator does with an order: keep a draft, approve it, run it again, or read a mail triage set aside."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from contextdesk.app.models import OrderRecord, OrderStatus
from contextdesk.app.repositories.files import SetupFiles
from contextdesk.app.repositories.orders import OrderRepo
from contextdesk.app.repositories.settings import SettingsRepo
from contextdesk.app.schemas import ApproveOut, FieldsOut, MemoryOut, OrderState
from contextdesk.app.services.delivery import Delivery
from contextdesk.app.services.desk import BaseDesk, DeskCache
from contextdesk.app.services.memory import DeskMemory
from contextdesk.app.services.queue import Queue
from contextdesk.app.services.values import as_json, customer_key, first_set, typed, validate
from contextdesk.app.shared.errors import Conflict
from contextdesk.desk import directory_keys
from contextdesk.types import Profile

EDITABLE: tuple[OrderStatus, ...] = ("review", "failed")
RERUNNABLE: tuple[OrderStatus, ...] = ("review", "failed", "held")
FIRST_ORDER_NO = 1001


class Review:
    def __init__(self, *, orders: OrderRepo, setup: SetupFiles, settings: SettingsRepo, desk: DeskCache,
                 memory: DeskMemory, delivery: Delivery, queue: Queue, tx: Callable[[], Any],
                 wake: Callable[[], None], clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self.orders = orders
        self.setup = setup
        self.settings = settings
        self.desk = desk
        self.memory = memory
        self.delivery = delivery
        self.queue = queue
        self.tx = tx
        self.wake = wake
        self.clock = clock

    def save_draft(self, order_id: int, values: dict[str, Any]) -> FieldsOut:
        """Keep the operator's values, checked for type only; the other checks show as flags."""
        order = self._order(order_id, EDITABLE, "edited")
        profile = self.setup.profile()
        draft = as_json(profile, validate(profile, self._merged(profile, order, values)))
        self.orders.save_draft(order_id, draft)
        return FieldsOut(fields=self.queue.fields(profile, order.model_copy(update={"draft": draft})))

    def approve(self, order_id: int, values: dict[str, Any]) -> ApproveOut:
        """Approve: the order gets its number, joins the desk's memory, and its files are made and delivered."""
        order = self._order(order_id, EDITABLE, "approved")
        profile = self.setup.profile()
        base = self.desk.base(profile)
        approved = validate(profile, self._merged(profile, order, values), codes=directory_keys(profile, base.desk))
        reading = order.extraction
        read = typed(profile, reading.values) if reading and not reading.error else None
        key = customer_key(profile)
        customer = approved.get(key) if key else None
        now = self.clock()
        with self.tx():
            order_no = self._next_number(profile, base)
            if not self.orders.approve(order_id, order_no=order_no, values=as_json(profile, approved),
                                       customer_code=customer, at=now):
                raise Conflict(f"Order {order_id} is no longer open for approval.")
            corrections = self.memory.remember(profile, order_id=order_id, order_no=order_no, values=approved,
                                               read=read, customer=customer, at=now)
        mail = self.queue.stored_mail(order.mail_id).mail
        context = self.delivery.context(profile, approved, order_no=order_no, mail=mail,
                                        evidence=reading.evidence if reading else {}, directories=base.desk.directories)
        outputs, deliveries = self.delivery.publish(profile, context, order_id=order_id, mail=mail,
                                                    reply=self.settings.get().reply_on_approve)
        return ApproveOut(order_no=order_no, outputs=outputs, memory=MemoryOut(row_added=True, corrections=corrections),
                          deliveries=deliveries)

    def rerun(self, order_id: int, note: str) -> OrderState:
        """Read the whole mail again; the note and the previous reading of its orders go to Savant with it."""
        order = self._order(order_id, RERUNNABLE, "run again")
        if any(r.status in ("queued", "running") for r in self.orders.siblings(order.mail_id)):
            raise Conflict("This mail is already being read again.")
        self.orders.rerun(order_id, note.strip() or None)
        self.wake()
        return OrderState(id=order_id, status="queued")

    def read_anyway(self, order_id: int) -> OrderState:
        self._order(order_id, ("not_order",), "read anyway")
        self.orders.set_status(order_id, "queued", "Read anyway: an operator overruled the triage.")
        self.wake()
        return OrderState(id=order_id, status="queued")

    def _order(self, order_id: int, allowed: tuple[OrderStatus, ...], action: str) -> OrderRecord:
        order = self.queue.order(order_id)
        if order.status not in allowed:
            raise Conflict(f"An order that is {order.status.replace('_', ' ')} cannot be {action}.")
        return order

    @staticmethod
    def _merged(profile: Profile, order: OrderRecord, values: dict[str, Any]) -> dict[str, Any]:
        reading = order.extraction
        current = first_set(order.draft, order.approved, reading.values if reading else None)
        return {**{k: current.get(k) for k in profile.keys}, **values}

    def _next_number(self, profile: Profile, base: BaseDesk) -> str:
        prefix = profile.order_no_prefix
        pattern = re.compile(re.escape(prefix) + r"(\d+)$")
        taken = [int(m[1]) for no in self.orders.order_numbers(prefix) if (m := pattern.match(no))]
        n = max(taken, default=FIRST_ORDER_NO - 1) + 1
        while f"{prefix}{n}" in base.orders:
            n += 1
        return f"{prefix}{n}"
