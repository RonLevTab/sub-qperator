"""Read a mail against the whole desk: build the request, stay inside the limits, call Savant, keep its orders."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from contextdesk.app.models import OrderRecord, OrderStatus, RunRecord, StoredMail
from contextdesk.app.repositories.files import MailFiles, SetupFiles
from contextdesk.app.repositories.mails import MailRepo
from contextdesk.app.repositories.orders import OrderRepo
from contextdesk.app.repositories.runs import RunRepo
from contextdesk.app.repositories.settings import SettingsRepo
from contextdesk.app.services.desk import DeskCache
from contextdesk.app.services.memory import DeskMemory
from contextdesk.app.services.usage import Budget
from contextdesk.app.services.values import customer_key
from contextdesk.app.shared.errors import Held
from contextdesk.app.shared.logging import logger
from contextdesk.engine import call, shape
from contextdesk.engine.client import LLMClient, RawAnswer
from contextdesk.engine.limits import TokenGate, estimate_tokens
from contextdesk.engine.prompt import Request, build_messages
from contextdesk.engine.shape import PRICES
from contextdesk.profile import profile_hash
from contextdesk.types import Extraction, Mail, Profile, Reading

log = logger("reading")

MAX_OUTPUT_TOKENS = 48000  # what call() allows for the orders of one mail; priced as the worst case before a call


def worst_case(tokens: int) -> Decimal:
    return (Decimal(tokens) * PRICES["input"] + Decimal(MAX_OUTPUT_TOKENS) * PRICES["output"]) / Decimal(1_000_000)


def readable(error: str) -> str:
    """The reason an operator can act on, from the client's or the shaper's error."""
    if "HTTP 401" in error or "AuthenticationError" in error:
        return "SubQ refused the API key."
    if "RateLimit" in error or "HTTP 429" in error:
        return "SubQ kept refusing the call as over its limits; run it again later."
    if "Timeout" in error:
        return "Savant did not answer in time; run it again."
    if error.startswith("answer does not match"):
        return "Savant's answer did not fit the order's fields."
    if error == "the answer holds no order":
        return "Savant found no order to book in this mail."
    return error[:300]


@contextmanager
def _gated(gate: TokenGate, tokens: int) -> Iterator[None]:
    gate.acquire(tokens)
    try:
        yield
    finally:
        gate.release(tokens)


class Reader:
    def __init__(self, *, orders: OrderRepo, mails: MailRepo, runs: RunRepo, mail_files: MailFiles,
                 setup: SetupFiles, desk: DeskCache, memory: DeskMemory, settings: SettingsRepo, budget: Budget,
                 gate: TokenGate, client: LLMClient | None, tx: Callable[[], Any],
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self.orders = orders
        self.mails = mails
        self.runs = runs
        self.mail_files = mail_files
        self.setup = setup
        self.desk = desk
        self.memory = memory
        self.settings = settings
        self.budget = budget
        self.gate = gate
        self.client = client
        self.tx = tx
        self.clock = clock

    def claim(self) -> OrderRecord | None:
        return self.orders.claim() if self.client is not None else None

    def recover(self) -> int:
        return self.orders.requeue_all("running", "The app restarted while this mail was being read.")

    def read(self, order: OrderRecord) -> OrderStatus:
        """Read a claimed order's mail and keep its orders: review, failed, or held by the budget."""
        stored = self.mails.get(order.mail_id)
        if stored is None:
            self.orders.set_status(order.id, "failed", "The order's mail is missing.")
            return "failed"
        previous = self._previous(order.mail_id) if order.rerun_note else []
        try:
            reading = self.read_mail(stored.mail, self.blobs(stored), note=order.rerun_note if previous else None,
                                     previous=previous or None, order_id=order.id)
        except Held as exc:
            self.orders.set_status(order.id, "held", exc.message)
            return "held"
        except Exception as exc:  # a bug must not leave the order running forever
            log.exception("reading order %s failed", order.id)
            self.orders.set_status(order.id, "failed", f"The reading failed: {type(exc).__name__}: {exc}"[:300])
            return "failed"
        return self._keep(order, reading)

    def read_mail(self, mail: Mail, blobs: dict[str, bytes], *, note: str | None = None,
                  previous: list[dict[str, Any]] | None = None, order_id: int | None = None,
                  effort: str | None = None) -> Reading:
        """One reading, recorded in the usage ledger. Raises ``Held`` when the budget refuses it."""
        if self.client is None:
            raise Held("No model is set up: give a SubQ API key, or import recorded answers.")
        profile = self.setup.profile()
        settings = self.settings.get()
        effort = effort or settings.effort
        desk = self.memory.desk(profile, self.desk.base(profile), mail, settings.focus_rows)
        request = build_messages(profile, desk, mail, history_format=settings.history_format, note=note,
                                 previous=previous, blobs=blobs,
                                 stable=self.desk.stable(profile, settings.history_format))
        tokens = estimate_tokens(sum(request.block_chars.values())) + sum(len(b) // 3 for b in blobs.values())
        started = self.clock()
        with self.budget.reserve(worst_case(tokens)), _gated(self.gate, tokens):
            raw = self._call(profile, request, effort)
        reading = shape(profile, desk, mail, raw, request, effort=effort)
        self._ledger(order_id, reading, raw, tokens, started, effort)
        return reading

    def blobs(self, stored: StoredMail) -> dict[str, bytes]:
        """The bytes of the attachments Savant reads itself (PDF, Word, images)."""
        parts = {a.sha256: self.mail_files.part(stored.id, a.sha256) for a in stored.mail.attachments if a.to_model}
        return {digest: data for digest, data in parts.items() if data is not None}

    def _previous(self, mail_id: str) -> list[dict[str, Any]]:
        """Savant's last reading of the mail, one values dict per order, for a run again with a note."""
        rows = self.orders.siblings(mail_id)
        return [r.extraction.values for r in rows if r.extraction is not None and not r.extraction.error]

    def _call(self, profile: Profile, request: Request, effort: str) -> RawAnswer:
        assert self.client is not None
        try:
            return call(profile, request, self.client, effort=effort, max_tokens=MAX_OUTPUT_TOKENS)
        except Exception as exc:  # the client's own failures come back as an answer with an error
            log.exception("model call failed")
            return RawAnswer(None, None, None, {}, 0, 1, getattr(self.client, "model", "unknown"),
                             error=f"{type(exc).__name__}: {exc}")

    def _ledger(self, order_id: int | None, reading: Reading, raw: RawAnswer, tokens: int, started: datetime,
                effort: str) -> None:
        usage, meta = reading.usage, reading.request
        replayed = bool(raw.extra.get("replayed"))
        assert usage is not None and meta is not None
        self.runs.add(RunRecord(
            order_id=order_id, purpose="read", model=raw.model, effort=effort, cache_key=meta.cache_key,
            prompt_version=meta.prompt_version, est_tokens=tokens, prompt_tokens=usage.prompt_tokens,
            cached_tokens=usage.cached_tokens, completion_tokens=usage.completion_tokens,
            reasoning_tokens=usage.reasoning_tokens, cost_usd=float(usage.cost_usd), latency_ms=usage.latency_ms,
            attempts=usage.attempts, finish_reason=usage.finish_reason, ok=reading.error is None,
            error=reading.error, replayed=replayed, started_at=started,
        ))
        if not replayed:
            self.budget.record({"order_id": order_id, **usage.model_dump(mode="json"), "error": reading.error})

    def _keep(self, order: OrderRecord, reading: Reading) -> OrderStatus:
        """The mail's orders onto its rows by index: rows added or removed to fit, an approved row never touched."""
        if reading.error and order.extraction is not None and not order.extraction.error:
            reason = f"The new reading failed ({readable(reading.error)}); the previous reading stays."
            self.orders.set_status(order.id, "review", reason)
            return "review"
        profile = self.setup.profile()
        extractions = reading.extractions()
        with self.tx():
            rows = {r.order_index: r.id for r in self.orders.siblings(order.mail_id)}
            for extraction in extractions:
                row = rows.get(extraction.order_index) or self.orders.add(order.mail_id, extraction.order_index)
                self._save(profile, row, extraction, reading.summary)
            self.orders.remove_unapproved(order.mail_id, len(extractions))
        return "failed" if reading.error else "review"

    def _save(self, profile: Profile, order_id: int, extraction: Extraction, mail_summary: str) -> None:
        key = customer_key(profile)
        self.orders.save_reading(
            order_id, status="failed" if extraction.error else "review",
            reason=readable(extraction.error) if extraction.error else None, extraction=extraction,
            mail_summary=mail_summary, profile_hash=profile_hash(profile),
            customer_code=extraction.values.get(key) if key else None, flag_count=extraction.flag_count,
            habit_count=sum(e.source == "history" for e in extraction.evidence.values()),
        )
