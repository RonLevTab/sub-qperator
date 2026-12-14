"""Read a mail against the whole desk: build the request, stay inside the limits, call Savant, keep its orders."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

from sub_qperator.app.models import OrderRecord, OrderStatus, RunRecord, StoredMail
from sub_qperator.app.repositories.files import MailFiles, SetupFiles
from sub_qperator.app.repositories.mails import MailRepo
from sub_qperator.app.repositories.orders import OrderRepo
from sub_qperator.app.repositories.runs import RunRepo
from sub_qperator.app.repositories.settings import SettingsRepo
from sub_qperator.app.services.desk import DeskCache
from sub_qperator.app.services.memory import DeskMemory
from sub_qperator.app.services.usage import Budget
from sub_qperator.app.shared.errors import Held
from sub_qperator.app.shared.logging import logger
from sub_qperator.desk import load_mailbox
from sub_qperator.engine import read
from sub_qperator.engine.client import KEY_REFUSED, RATE_LIMITED, TIMED_OUT, LLMClient, RawAnswer, http_error
from sub_qperator.engine.limits import BudgetExceeded, TokenGate
from sub_qperator.engine.pointer import POINTER_ROWS, fit_history, order_keys
from sub_qperator.engine.prompt import stable_block
from sub_qperator.engine.shape import NO_ORDER, SCHEMA_MISMATCH
from sub_qperator.profile import profile_hash
from sub_qperator.types import Desk, Extraction, Mail, Profile, Reading, Rule

MAIL_ONLY = "no past orders"
MAILBOX_CHARS = 6_000_000  # about 1.7M tokens of mail, newest kept

log = logger("reading")


REASONS: tuple[tuple[tuple[str, ...], str], ...] = (
    ((http_error(401), KEY_REFUSED), "SubQ refused the API key."),
    ((RATE_LIMITED, http_error(429)), "SubQ kept refusing the call as over its limits; run it again later."),
    ((TIMED_OUT, http_error(408)), "Savant did not answer in time; run it again."),
    ((SCHEMA_MISMATCH,), "Savant's answer did not fit the order's fields."),
    ((NO_ORDER,), "Savant found no order to book in this mail."),
)


def _moment(text: Any, zone: Any) -> datetime:
    """A mailbox date as a moment: one with no offset in the mail's own zone, a day alone at its end (it cannot be
    known to come before a mail that day), one that cannot be read the oldest."""
    try:
        moment = datetime.fromisoformat(str(text))
    except ValueError:
        return datetime.min.replace(tzinfo=UTC)
    if len(str(text)) == 10:
        moment += timedelta(days=1, microseconds=-1)
    return moment if moment.tzinfo else moment.replace(tzinfo=zone or UTC)


def readable(error: str) -> str:
    """The reason an operator can act on, from how the engine's error begins."""
    return next((reason for starts, reason in REASONS if error.startswith(starts)), error[:300])


class Reader:
    def __init__(self, *, orders: OrderRepo, mails: MailRepo, runs: RunRepo, mail_files: MailFiles,
                 setup: SetupFiles, desk: DeskCache, memory: DeskMemory, settings: SettingsRepo, budget: Budget,
                 gate: TokenGate, client: LLMClient | None, tx: Callable[[], Any],
                 rules: Callable[[Mail], tuple[int | None, list[Rule]]] = lambda mail: (None, []),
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
        self.rules = rules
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
        book_id, rules = self.rules(stored.mail) if self.settings.get().method == "keyed_rules" else (None, [])
        try:
            reading = self.read_mail(stored.mail, self.blobs(stored), note=order.rerun_note,
                                     previous=previous or None, order_id=order.id, rules=rules)
        except Held as exc:
            self.orders.set_status(order.id, "held", exc.message)
            return "held"
        except Exception as exc:  # a bug must not leave the order running forever
            log.exception("reading order %s failed", order.id)
            self.orders.set_status(order.id, "failed", f"The reading failed: {type(exc).__name__}: {exc}"[:300])
            return "failed"
        return self._keep(order, reading, book_id)

    def read_mail(self, mail: Mail, blobs: dict[str, bytes], *, note: str | None = None,
                  previous: list[dict[str, Any]] | None = None, order_id: int | None = None,
                  effort: str | None = None, rules: list[Rule] | None = None) -> Reading:
        """One reading, recorded in the usage ledger. Raises ``Held`` when the budget refuses it."""
        if self.client is None:
            raise Held("No model is set up: give a SubQ API key, or import recorded answers.")
        profile = self.setup.profile()
        settings = self.settings.get()
        effort = effort or settings.effort
        fmt = settings.history_format
        base = self.desk.base(profile)
        if settings.method == "pointer":
            desk, stable = self.memory.desk(profile, base, mail, settings.focus_rows), self.desk.stable(profile, fmt)
        else:
            first = self._ask(profile, self._mail_only(base.desk), mail, blobs, effort, fmt, order_id,
                              stable=stable_block(profile, self._mail_only(base.desk), fmt))
            rows = base.retriever.keyed_rows(order_keys(profile, [o.values for o in first.orders]), mail.text())
            desk = self.memory.desk(profile, base)
            if settings.method == "keyed_pointer":
                desk = replace(desk, pointer=rows[: settings.focus_rows or POINTER_ROWS],
                               sender_records=base.retriever.sender_records(mail.sender_domain))
                stable = self.desk.stable(profile, fmt)
            else:
                desk, stable = fit_history(profile, desk, rows, mail, history_format=fmt), None
                if settings.method == "keyed_mailbox":
                    desk = replace(desk, mailbox=self.mailbox(mail))
                elif settings.method == "keyed_rules":
                    desk = replace(desk, rules=rules if rules is not None else self.rules(mail)[1])
        return self._ask(profile, desk, mail, blobs, effort, fmt, order_id, stable=stable, note=note, previous=previous)

    def mailbox(self, mail: Mail) -> list[dict[str, Any]]:
        """What the desk was sent before this mail."""
        return self.mailbox_before(mail.received_at, mail.id)

    def mailbox_before(self, at: datetime, exclude: str | None = None) -> list[dict[str, Any]]:
        """What the desk was sent before ``at``: the imported mailbox and the stored mails, newest kept, once each,
        oldest first."""
        stored = self.mails.before(at, exclude or "", MAILBOX_CHARS)
        room = MAILBOX_CHARS - sum(len(m["text"]) + len(m["subject"]) + 80 for m in stored)
        zone = at.tzinfo
        seen = {(m["from"], m["subject"], _moment(m["date"], zone)) for m in stored}
        imported, used = [], 0
        for m in sorted(load_mailbox(self.setup.mailbox), key=lambda m: _moment(m.get("date"), zone), reverse=True):
            moment = _moment(m.get("date"), zone)
            if moment >= at or (m.get("from"), m.get("subject"), moment) in seen:
                continue
            used += len(str(m.get("text", ""))) + len(str(m.get("subject", ""))) + 80
            if used > room:
                break
            imported.append(m)
        return sorted([*imported, *stored], key=lambda m: _moment(m.get("date"), zone))

    @staticmethod
    def _mail_only(desk: Desk) -> Desk:
        """The directories without a past order: the first reading, which finds the customer and lane to key on."""
        return Desk(history=[], directories=desk.directories, history_scope=MAIL_ONLY)

    def _ask(self, profile: Profile, desk: Desk, mail: Mail, blobs: dict[str, bytes], effort: str, fmt: Any,
             order_id: int | None, *, stable: str | None, note: str | None = None,
             previous: list[dict[str, Any]] | None = None) -> Reading:
        started = self.clock()
        try:
            reading, raw, request = read(profile, desk, mail, self.client, effort=effort, blobs=blobs, note=note,
                                         previous=previous, history_format=fmt, stable=stable, gate=self.gate,
                                         budget=self.budget.guard())
        except BudgetExceeded as exc:
            raise Held(f"Held by the budget: {exc}.") from exc
        self._ledger(order_id, reading, raw, request.est_tokens, started, effort)
        return reading

    def blobs(self, stored: StoredMail) -> dict[str, bytes]:
        """The bytes of the attachments Savant reads itself (PDF, Word, images)."""
        parts = {a.sha256: self.mail_files.part(stored.id, a.sha256) for a in stored.mail.attachments if a.to_model}
        return {digest: data for digest, data in parts.items() if data is not None}

    def _previous(self, mail_id: str) -> list[dict[str, Any]]:
        """Savant's last reading of the mail, one values dict per order, for a run again with a note."""
        rows = self.orders.siblings(mail_id)
        return [r.extraction.values for r in rows if r.extraction is not None and not r.extraction.error]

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

    def _keep(self, order: OrderRecord, reading: Reading, book_id: int | None = None) -> OrderStatus:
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
                self._save(profile, row, extraction, reading.summary, book_id)
            self.orders.remove_unapproved(order.mail_id, len(extractions))
        return "failed" if reading.error else "review"

    def _save(self, profile: Profile, order_id: int, extraction: Extraction, mail_summary: str,
              book_id: int | None = None) -> None:
        key = profile.customer_key
        self.orders.save_reading(
            order_id, status="failed" if extraction.error else "review",
            reason=readable(extraction.error) if extraction.error else None, extraction=extraction,
            mail_summary=mail_summary, profile_hash=profile_hash(profile),
            customer_code=extraction.values.get(key) if key else None, flag_count=extraction.flag_count,
            habit_count=sum(e.source == "history" for e in extraction.evidence.values()), rulebook_id=book_id,
        )
