"""Is the app able to read mail, with which model, and how large is the desk it reads?"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from sub_qperator.app.models import AppSettings
from sub_qperator.app.repositories.files import SetupFiles
from sub_qperator.app.repositories.mails import MailRepo
from sub_qperator.app.repositories.orders import OrderRepo
from sub_qperator.app.repositories.settings import SettingsRepo
from sub_qperator.app.schemas import DeskStats, Health, PromptBlocks
from sub_qperator.app.services.desk import BaseDesk, DeskCache
from sub_qperator.app.services.memory import DeskMemory
from sub_qperator.app.services.usage import Budget
from sub_qperator.engine.limits import estimate_tokens
from sub_qperator.engine.prompt import build_messages
from sub_qperator.types import Mail, Profile

Llm = Literal["live", "replay", "none"]

NOTES: dict[str, str] = {
    "live": "Reading with Savant.",
    "replay": "No API key: mails are answered from recorded Savant readings; a mail without one fails.",
    "none": "No API key and no recorded readings: mails wait in the queue until a key is set.",
}
EMPTY_MAIL = Mail(id="sample", sender="", body="", received_at=datetime(2026, 1, 1, tzinfo=UTC))


class HealthService:
    def __init__(self, *, llm: Llm, model: str | None, triage: bool, budget: Budget, setup: SetupFiles,
                 desk: DeskCache, memory: DeskMemory, mails: MailRepo, orders: OrderRepo,
                 settings: SettingsRepo) -> None:
        self.llm = llm
        self.model = model
        self.triage = triage
        self.budget = budget
        self.setup = setup
        self.desk = desk
        self.memory = memory
        self.mails = mails
        self.orders = orders
        self.settings = settings
        self._stats: tuple[tuple[Any, ...], DeskStats] | None = None

    def health(self) -> Health:
        return Health(
            ok=True, llm=self.llm, model=self.model, free=self.budget.free,
            triage=self.triage and self.settings.get().triage_enabled, budget=self.budget.status(),
            desk=self.desk_stats(), queue=self.orders.counts(search=None, codes=[]), note=NOTES[self.llm],
        )

    def desk_stats(self) -> DeskStats:
        """The size of one request part by part, measured again only when the desk, the memory or the newest
        mail changed."""
        profile = self.setup.profile()
        base = self.desk.base(profile)
        settings = self.settings.get()
        newest = self.mails.newest()
        key = (base.version, settings.history_format, settings.focus_rows, newest.id if newest else None,
               self.memory.version())
        if self._stats is None or self._stats[0] != key:
            self._stats = (key, self._measure(profile, base, settings, newest.mail if newest else EMPTY_MAIL))
        return self._stats[1]

    def _measure(self, profile: Profile, base: BaseDesk, settings: AppSettings, mail: Mail) -> DeskStats:
        fmt = settings.history_format
        desk = self.memory.desk(profile, base, mail, settings.focus_rows)
        request = build_messages(profile, desk, mail, history_format=fmt, stable=self.desk.stable(profile, fmt))
        chars, stable, moving = request.block_chars, self.desk.stable_chars(profile, fmt), request.moving_chars
        blocks = {
            "instructions": chars["system"], "fields": stable.get("fields", 0),
            "directories": stable.get("directories", 0), "history": stable.get("history", 0),
            "recent": moving.get("recent", 0), "corrections": moving.get("corrections", 0),
            "focus": moving.get("pointer", 0), "mail": chars["mail"],
        }
        return DeskStats(rows=len(desk.history) + len(desk.recent), recent=len(desk.recent),
                         corrections=len(desk.corrections), version=base.version,
                         est_tokens=estimate_tokens(chars["system"] + chars["stable"] + chars["moving"]),
                         blocks=PromptBlocks(**{k: _part_tokens(v) for k, v in blocks.items()}))


def _part_tokens(chars: int) -> int:
    return estimate_tokens(chars) - estimate_tokens(0)  # the estimate adds a request's overhead; a part has none
