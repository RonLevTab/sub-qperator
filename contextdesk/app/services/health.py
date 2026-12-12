"""Is the app able to read mail, with which model, and how large is the desk it reads?"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Literal

from contextdesk.app.repositories.files import SetupFiles
from contextdesk.app.repositories.mails import MailRepo
from contextdesk.app.repositories.orders import OrderRepo
from contextdesk.app.repositories.settings import SettingsRepo
from contextdesk.app.schemas import DeskStats, Health, PromptBlocks
from contextdesk.app.services.desk import DeskCache
from contextdesk.app.services.memory import DeskMemory
from contextdesk.app.services.usage import Budget
from contextdesk.engine.limits import estimate_tokens
from contextdesk.engine.prompt import Request, build_messages
from contextdesk.types import Mail

Llm = Literal["live", "replay", "none"]

NOTES: dict[str, str] = {
    "live": "Reading with Savant.",
    "replay": "No API key: mails are answered from recorded Savant readings; a mail without one fails.",
    "none": "No API key and no recorded readings: mails wait in the queue until a key is set.",
}

# the titled parts of the desk's messages, by the heading the prompt gives each
SECTIONS = {"## Fields": "fields", "## Directory": "directories", "## History": "history",
            "## Orders approved": "recent", "## Operator corrections": "corrections", "## The sender": "focus",
            "## Other past orders": "focus"}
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

    def health(self) -> Health:
        return Health(
            ok=True, llm=self.llm, model=self.model, free=self.budget.free,
            triage=self.triage and self.settings.get().triage_enabled, budget=self.budget.status(),
            desk=self.desk_stats(), queue=self.orders.counts(search=None, codes=[]), note=NOTES[self.llm],
        )

    def desk_stats(self) -> DeskStats:
        """The size of one request part by part, on the newest mail (an empty one before the first)."""
        profile = self.setup.profile()
        base = self.desk.base(profile)
        settings = self.settings.get()
        newest = self.mails.newest()
        mail = newest.mail if newest else EMPTY_MAIL
        desk = self.memory.desk(profile, base, mail, settings.focus_rows)
        fmt = settings.history_format
        request = build_messages(profile, desk, mail, history_format=fmt, stable=self.desk.stable(profile, fmt))
        chars = request.block_chars
        blocks = {"instructions": chars["system"], **_sections(request), "mail": chars["mail"]}
        return DeskStats(rows=len(desk.history) + len(desk.recent), recent=len(desk.recent),
                         corrections=len(desk.corrections), version=base.version,
                         est_tokens=estimate_tokens(chars["system"] + chars["stable"] + chars["moving"]),
                         blocks=PromptBlocks(**{k: _part_tokens(v) for k, v in blocks.items()}))


def _part_tokens(chars: int) -> int:
    return estimate_tokens(chars) - estimate_tokens(0)  # the estimate adds a request's overhead; a part has none


def _sections(request: Request) -> dict[str, int]:
    """Characters in each titled part of the messages between the instructions and the mail."""
    sizes = dict.fromkeys(SECTIONS.values(), 0)
    for message in request.messages[1:-1]:
        for part in re.split(r"\n\n(?=## )", message["content"]):
            name = next((v for k, v in SECTIONS.items() if part.startswith(k)), None)
            if name is not None:
                sizes[name] += len(part)
    return sizes
