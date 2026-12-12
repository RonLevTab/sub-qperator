"""Approved orders and corrections since the tables were loaded; they follow the cached prefix."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from contextdesk.app.models import DeskRow
from contextdesk.app.repositories.memory import MemoryRepo
from contextdesk.app.services.desk import BaseDesk
from contextdesk.app.services.values import as_json, typed
from contextdesk.engine.focus import focus_rows, sender
from contextdesk.fieldtypes import canonical
from contextdesk.types import Correction, Desk, Mail, Profile


class DeskMemory:
    def __init__(self, repo: MemoryRepo) -> None:
        self.repo = repo

    def desk(self, profile: Profile, base: BaseDesk, mail: Mail | None = None, focus: int = 0) -> Desk:
        """The desk one request reads: the base tables, what was approved and corrected since, the mail's focus rows."""
        return Desk(
            history=base.desk.history,
            directories=base.desk.directories,
            recent=self.recent(profile, base),
            corrections=self.repo.corrections(),
            focus=focus_rows(base.retriever, mail.text(), mail.sender_domain, focus) if mail and focus > 0 else [],
            sender=sender(base.retriever, mail.sender_domain) if mail and focus > 0 else [],
        )

    def recent(self, profile: Profile, base: BaseDesk) -> list[dict[str, Any]]:
        """Approved orders as typed history rows, except those a newer table snapshot already holds."""
        table = profile.history
        if table is None or table.date is None or table.customer is None:
            return []
        return [
            {**typed(profile, row.values), table.key: row.order_no, table.date: row.order_date,
             table.customer: row.customer_code}
            for row in self.repo.rows()
            if row.order_no not in base.orders
        ]

    def remember(self, profile: Profile, *, order_id: int, order_no: str, values: dict[str, Any],
                 read: dict[str, Any] | None, customer: str | None, at: datetime) -> int:
        """Add the approved order to the history and every changed field as a correction; the count of those."""
        self.repo.add_row(DeskRow(order_id=order_id, order_no=order_no, customer_code=customer,
                                  order_date=at.astimezone().date(), values=as_json(profile, values), created_at=at))
        changes = [] if read is None else [
            Correction(order_no=order_no, customer_code=customer, field=key, model_value=canonical(read[key]),
                       human_value=canonical(values[key]), at=at)
            for key in profile.keys
            if canonical(read[key]) != canonical(values[key])
        ]
        self.repo.add_corrections(order_id, changes)
        return len(changes)
