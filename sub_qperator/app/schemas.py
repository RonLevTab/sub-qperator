"""The API's request and response models. FastAPI turns them into the OpenAPI the frontend's types come from."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from sub_qperator.app.models import OrderStatus, RuleAlert, StoredRulebook
from sub_qperator.engine.triage import Triage
from sub_qperator.types import ChangeReport, FieldType, Flag, Origin, Profile, Source, TableRole

JsonValue = str | int | float | bool | None


class ErrorItem(BaseModel):
    loc: list[str | int]
    msg: str
    type: str


class LineError(BaseModel):
    line: int | None
    message: str


class ErrorBody(BaseModel):
    """Every 4xx answer in FastAPI's shape: ``detail`` holds the field errors, a template's line, or a sentence."""

    detail: list[ErrorItem] | LineError | str
    message: str


# --- health and usage ---------------------------------------------------------------------------


class BudgetOut(BaseModel):
    cap: float
    spent: float
    free: bool


class PromptBlocks(BaseModel):
    """Estimated tokens of each part of one request, the newest mail included."""

    instructions: int
    fields: int
    directories: int
    history: int
    recent: int
    corrections: int
    focus: int
    mail: int


class DeskStats(BaseModel):
    rows: int
    recent: int
    corrections: int
    est_tokens: int
    version: str
    blocks: PromptBlocks


class Health(BaseModel):
    ok: bool
    llm: Literal["live", "replay", "none"]
    model: str | None
    free: bool
    triage: bool
    budget: BudgetOut
    desk: DeskStats
    queue: dict[str, int]
    note: str


class UsageDay(BaseModel):
    day: date
    calls: int
    cost_usd: float
    prompt_tokens: int
    cached_tokens: int


class UsageSummary(BaseModel):
    calls: int
    failed_calls: int
    replayed_calls: int
    triage_calls: int
    spent_list_price: float
    live_spent_usd: float
    cached_share: float
    mean_latency_s: float
    by_day: list[UsageDay]


# --- mails and orders ---------------------------------------------------------------------------


class PasteMail(BaseModel):
    text: str = Field(min_length=1)
    sender: str = ""
    subject: str = ""


class TypedOrder(BaseModel):
    values: dict[str, str] = Field(default_factory=dict, description="Field key to the value typed, in the field's own form.")
    note: str = ""


class MailCreated(BaseModel):
    mail_id: str
    order_id: int
    duplicate: bool = False


class OrderListItem(BaseModel):
    id: int
    order_index: int
    order_count: int
    label: str | None
    status: OrderStatus
    status_reason: str | None
    received_at: datetime
    sender: str
    subject: str
    customer_code: str | None
    customer_name: str | None
    order_no: str | None
    flags: int
    habit_fields: int
    filled: int
    total: int
    prompt_tokens: int | None
    cached_tokens: int | None
    latency_s: float | None
    cost_usd: float | None
    triage_reason: str | None
    triage_category: str | None
    started_at: datetime | None


class OrderList(BaseModel):
    items: list[OrderListItem]
    counts: dict[str, int]
    total: int


class HabitValue(BaseModel):
    value: str
    count: int


class FieldOut(BaseModel):
    key: str
    label: str
    type: FieldType
    group: str
    required: bool
    origin: Origin
    hint: str
    values: list[str]
    table: str | None
    min: float | None
    max: float | None
    max_length: int | None
    value: JsonValue
    model_value: JsonValue
    source: Source
    quote: str
    quote_span: tuple[int, int] | None
    past_orders: list[str]
    note: str
    flags: list[Flag]
    edited: bool
    master: dict[str, str] | None
    habit: list[HabitValue]


class AttachmentOut(BaseModel):
    n: int
    filename: str
    content_type: str
    size: int
    to_model: bool


class MailOut(BaseModel):
    id: str
    sender: str
    to: list[str]
    cc: list[str]
    subject: str
    received_at: datetime
    text: str
    attachments: list[AttachmentOut]


class UsageOut(BaseModel):
    prompt_tokens: int
    cached_tokens: int
    completion_tokens: int
    reasoning_tokens: int
    latency_ms: int
    latency_s: float
    cost_usd: float
    attempts: int
    model: str | None
    effort: str | None
    cache_key: str | None
    replayed: bool
    shared_by: int = Field(description="The orders this one read of the mail served; the totals are the call's.")
    history_rows: int = Field(default=0, description="The past orders the request carried.")


class DeliveryOut(BaseModel):
    connector: str
    ok: bool
    detail: str
    paths: list[str]


class Sibling(BaseModel):
    """One order of the same mail, for moving between them."""

    id: int
    order_index: int
    status: OrderStatus
    label: str | None


class OrderDetail(BaseModel):
    id: int
    order_index: int
    order_count: int
    label: str | None
    mail_summary: str | None
    siblings: list[Sibling]
    status: OrderStatus
    status_reason: str | None
    order_no: str | None
    summary: str
    customer_name: str | None
    error: str | None
    mail: MailOut
    fields: list[FieldOut]
    evidence: dict[str, dict[str, JsonValue]]
    usage: UsageOut | None
    outputs: list[str]
    started_at: datetime | None
    approved_at: datetime | None
    rerun_note: str | None
    triage: Triage | None
    deliveries: list[DeliveryOut]
    rule_alert: RuleAlert | None = None
    rulebook_id: int | None = None


class ValuesIn(BaseModel):
    values: dict[str, JsonValue] = Field(default_factory=dict)


class FieldsOut(BaseModel):
    fields: list[FieldOut]


class OutputFile(BaseModel):
    name: str
    filename: str
    error: str | None = None


class MemoryOut(BaseModel):
    row_added: bool
    corrections: int


class ApproveOut(BaseModel):
    order_no: str
    outputs: list[OutputFile]
    memory: MemoryOut
    deliveries: list[DeliveryOut]


class RerunIn(BaseModel):
    note: str = ""


class OrderState(BaseModel):
    id: int
    status: OrderStatus


# --- setup --------------------------------------------------------------------------------------


class ProfileOut(BaseModel):
    profile: Profile
    hash: str
    warnings: list[str] = Field(default_factory=list)


class TableInfo(BaseModel):
    name: str
    role: TableRole
    file: str
    exists: bool
    rows: int
    columns: list[str]
    est_tokens: int
    synced_from: str | None = Field(default=None, description="The variable naming its database, when it is copied from one.")


class TableUpload(BaseModel):
    table: TableInfo
    problems: list[str]


class TableRows(BaseModel):
    name: str
    columns: list[str]
    rows: list[dict[str, str]]
    total: int


class ConnectorOut(BaseModel):
    kind: str
    name: str
    enabled: bool
    settings: dict[str, str | int | bool]
    secret_env: dict[str, str]
    secrets_set: dict[str, bool]
    hook_path: str | None = None


class ConnectorTest(BaseModel):
    ok: bool
    detail: str
    messages: int | None = None


MailProvider = Literal["microsoft", "google"]


class MailAccount(BaseModel):
    """A mailbox that signs in with one click: whether the app is set up, and which address is connected."""

    provider: MailProvider
    label: str
    configured: bool
    client_id_env: str
    connected: bool
    address: str | None = None
    connector: str | None = None


class OAuthStart(BaseModel):
    url: str


class PreviewIn(BaseModel):
    output: str
    order_id: int
    template: str | None = Field(default=None, description="Unsaved template text, rendered in place of the stored one.")


class PreviewOut(BaseModel):
    filename: str
    media_type: str
    text: str


class TemplateIn(BaseModel):
    text: str


class TemplateOut(BaseModel):
    name: str
    text: str


class ChangesOut(BaseModel):
    """The latest "What changed" report: one answer per watched field, each over the whole desk."""

    reports: list[ChangeReport] = Field(default_factory=list)
    fields: list[str] = Field(default_factory=list)
    orders: int = 0
    at: datetime | None = None
    running: bool = False


class RulesOut(BaseModel):
    """The desk's notices: the build in use, its notices, and whether a new build is on its way."""

    current: StoredRulebook | None = None
    building: bool = False
    stale: bool = False
    last_error: str | None = None
