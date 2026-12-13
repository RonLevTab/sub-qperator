"""The app's records: what the repositories keep and the services hand to each other."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from qperator.engine.pointer import POINTER_ROWS
from qperator.engine.triage import Triage
from qperator.types import Extraction, Mail, Rule, Usage

OrderStatus = Literal["received", "queued", "running", "review", "approved", "failed", "held", "not_order"]
STATUSES: tuple[OrderStatus, ...] = ("received", "queued", "running", "review", "approved", "failed", "held", "not_order")
Purpose = Literal["triage", "read", "rulebook"]
ReadingMethod = Literal["pointer", "keyed_pointer", "keyed", "keyed_mailbox", "keyed_rules"]


class AppSettings(BaseModel):
    effort: Literal["low", "high", "max"] = "low"
    history_format: Literal["csv", "jsonl", "grouped"] = "csv"
    budget_cap_usd: float = Field(default=5.0, ge=0)
    reply_on_approve: bool = False
    poll_seconds: int = Field(default=30, ge=5, le=3600)
    triage_enabled: bool = True
    focus_rows: int = Field(default=POINTER_ROWS, ge=0, le=2000, description="Past orders most like the mail; 0 = off.")
    method: ReadingMethod = Field(default="pointer", description=(
        "pointer: the whole desk and the past orders most like the mail. keyed_pointer: a first reading of the mail "
        "alone finds the customer and lane, then the whole desk with that lane's orders as the pointer. keyed: the "
        "same first reading, then only the lane's orders that fit a 128k window. keyed_mailbox: those orders and the "
        "desk's whole mailbox (imported and received mail before this one), so a notice from anyone applies. keyed_rules: "
        "those orders and the desk's notices, written down by Savant from one read of the whole mailbox, in force on the "
        "mail's day."))


class StoredMail(BaseModel):
    id: str
    connector: str
    ref: str | None = None
    sha256: str
    raw_path: str
    mail: Mail
    created_at: datetime


class OrderRecord(BaseModel):
    id: int
    mail_id: str
    order_index: int = 0
    order_count: int = 1
    mail_summary: str | None = None
    status: OrderStatus
    status_reason: str | None = None
    attempts: int = 0
    rerun_note: str | None = None
    profile_hash: str | None = None
    triage: Triage | None = None
    extraction: Extraction | None = None
    draft: dict[str, Any] | None = None
    approved: dict[str, Any] | None = None
    order_no: str | None = None
    customer_code: str | None = None
    flag_count: int = 0
    habit_count: int = 0
    queued_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    approved_at: datetime | None = None
    rulebook_id: int | None = None
    rule_alert: RuleAlert | None = None
    created_at: datetime
    updated_at: datetime


class RuleAlert(BaseModel):
    """A rule that came into force after the order was read and would change it."""

    rulebook_id: int
    rule_id: str
    field: str
    value: str
    message: str


class StoredRulebook(BaseModel):
    """One build of the desk's rulebook as kept: building, ready (in use when newest) or failed."""

    id: int
    status: Literal["building", "ready", "failed"]
    method: str
    mails: int = 0
    mails_through: datetime | None = None
    summary: str = ""
    error: str | None = None
    usage: Usage | None = None
    started_at: datetime
    finished_at: datetime | None = None
    rules: list[Rule] = Field(default_factory=list)


class OrderSummary(BaseModel):
    """One queue row: the order's columns and its mail's, without the reading's long texts."""

    id: int
    mail_id: str
    order_index: int = 0
    order_count: int = 1
    label: str | None = None
    status: OrderStatus
    status_reason: str | None = None
    sender: str
    subject: str
    received_at: datetime
    customer_code: str | None = None
    order_no: str | None = None
    flag_count: int = 0
    habit_count: int = 0
    started_at: datetime | None = None
    triage: Triage | None = None
    usage: Usage | None = None
    draft: dict[str, Any] | None = None
    approved: dict[str, Any] | None = None
    extracted: dict[str, Any] | None = None


class RunRecord(BaseModel):
    """One model call in the usage ledger, failures included."""

    order_id: int | None = None
    purpose: Purpose
    model: str | None = None
    effort: str | None = None
    cache_key: str | None = None
    prompt_version: str | None = None
    est_tokens: int = 0
    prompt_tokens: int = 0
    cached_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    attempts: int = 1
    finish_reason: str | None = None
    ok: bool
    error: str | None = None
    replayed: bool = False
    started_at: datetime


class DeskRow(BaseModel):
    """An approved order as a history row; ``values`` is the JSON form of the profile's order model."""

    order_id: int
    order_no: str
    customer_code: str | None = None
    order_date: date
    values: dict[str, Any]
    created_at: datetime


class DeliveryRecord(BaseModel):
    order_id: int
    connector: str
    ok: bool
    detail: str = ""
    paths: list[str] = Field(default_factory=list)
    created_at: datetime


@dataclass(frozen=True)
class FilePayload:
    """A file to download: a rendered output, a raw mail or an attachment."""

    filename: str
    media_type: str
    content: bytes
