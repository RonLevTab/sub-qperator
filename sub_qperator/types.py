"""The data model: one typed source of truth for every structure SUB-Qperator reads or writes.

JSON is only the wire and storage form. Everything enters through ``model_validate`` and leaves
through ``model_dump(mode="json")``. Order values are typed by a model generated from the profile
(``Profile.order_model``), so a date is a ``datetime.date`` and a weight an ``int`` in code, and a
``"YYYY-MM-DD"`` string or a JSON number on the wire.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, create_model, field_validator, model_validator

from sub_qperator.fieldtypes import TYPES, Number
from sub_qperator.files import plain_name

FieldType = Literal["text", "reference", "code", "enum", "date", "time", "integer", "weight", "decimal"]
Source = Literal["mail", "history", "directory", "notice", "empty"]
Origin = Literal["mail", "either", "habit"]
TableRole = Literal["history", "directory"]
OutputKind = Literal["json", "csv", "tms_xml", "iftmin", "jinja"]
ConnectorKind = Literal["webhook", "imap", "folder", "graph", "gmail", "smtp", "outbox", "http"]
FlagLevel = Literal["warn", "info"]
RuleCover = Literal["sites", "customers", "countries", "all"]
RuleState = Literal["in_force", "postponed", "withdrawn"]

SOURCES: tuple[str, ...] = ("mail", "history", "directory", "notice", "empty")
KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,47}$")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- Configuration: what the person defines ---------------------------------------------------


class FieldDef(Strict):
    """One field of the order the desk keys."""

    key: str
    label: str
    type: FieldType
    group: str = "Order"
    required: bool = False
    origin: Origin = "either"
    values: list[str] = Field(default_factory=list)
    table: str | None = None
    fill: dict[str, str] = Field(default_factory=dict)
    min: Decimal | None = None
    max: Decimal | None = None
    max_length: int | None = None
    role: str | None = None
    hint: str = ""

    @field_validator("key")
    @classmethod
    def _key_shape(cls, key: str) -> str:
        if not KEY_PATTERN.match(key):
            raise ValueError("a field key is snake_case: a lowercase letter, then letters, digits or _")
        return key

    @model_validator(mode="after")
    def _type_settings(self) -> FieldDef:
        if self.type == "enum" and not self.values:
            raise ValueError(f"enum field {self.key} needs values")
        if self.type != "enum" and self.values:
            raise ValueError(f"only an enum field has values ({self.key})")
        if self.type == "code" and not self.table:
            raise ValueError(f"code field {self.key} needs a table")
        if self.type != "code" and (self.table or self.fill):
            raise ValueError(f"only a code field has a table or fill ({self.key})")
        if self.type in ("date",) and self.origin == "habit":
            raise ValueError(f"a date never comes from habit ({self.key})")
        return self

    @property
    def mail_only(self) -> bool:
        return self.origin == "mail"


ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
_SQL_COMMENT = re.compile(r"--[^\n]*|/\*.*?\*/", re.DOTALL)
_SQL_STRING = re.compile(r"'(?:[^']|'')*'")
_SQL_WRITES = re.compile(
    r"\b(insert|update|delete|merge|upsert|drop|alter|create|truncate|grant|revoke|copy|call|exec|execute|into|lock"
    r"|attach|pragma)\b", re.IGNORECASE)


def read_only_query(query: str) -> str:
    """One SELECT (or WITH ... SELECT) statement, else ValueError. A read-only database user is still the guard."""
    bare = _SQL_STRING.sub("''", _SQL_COMMENT.sub(" ", query)).strip().rstrip(";").strip()
    if not bare:
        raise ValueError("the query is empty")
    if ";" in bare:
        raise ValueError("the query is one statement")
    if bare.split(None, 1)[0].lower() not in ("select", "with"):
        raise ValueError("the query starts with SELECT or WITH")
    write = _SQL_WRITES.search(bare)
    if write:
        raise ValueError(f"the query only reads: {write.group(0).upper()} is not allowed")
    return query


class TableSource(Strict):
    """Where a table's rows are copied from: one read-only query on the desk's own database.

    ``url_env`` names the environment variable that holds the database URL (SQLAlchemy form, such as
    ``postgresql+psycopg://reader@host/desk``); the URL and its password never sit in the profile.
    """

    kind: Literal["sql"] = "sql"
    url_env: str
    query: str

    @field_validator("url_env")
    @classmethod
    def _env_name(cls, name: str) -> str:
        if not ENV_NAME.match(name):
            raise ValueError(f"url_env is the name of an environment variable, such as DESK_DB_URL: {name!r}")
        return name

    @field_validator("query")
    @classmethod
    def _reads(cls, query: str) -> str:
        return read_only_query(query)


class TableDef(Strict):
    """A context table: the desk's history or one of its directories."""

    name: str
    role: TableRole
    file: str
    key: str
    customer: str | None = None
    date: str | None = None
    domain: str | None = None
    description: str = ""
    source: TableSource | None = None

    @field_validator("file")
    @classmethod
    def _plain_file(cls, file: str) -> str:
        if not plain_name(file):
            raise ValueError(f"a table file is a plain file name in the tables folder, such as orders.csv: {file!r}")
        return file

    @model_validator(mode="after")
    def _history_columns(self) -> TableDef:
        if self.role == "history" and not (self.customer and self.date):
            raise ValueError(f"history table {self.name} names its customer and date columns")
        return self


class OutputDef(Strict):
    name: str
    kind: OutputKind
    template: str | None = None
    filename: str = "{order_no}.{ext}"
    enabled: bool = True
    options: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _template(self) -> OutputDef:
        if self.kind == "jinja" and not self.template:
            raise ValueError(f"jinja output {self.name} needs a template")
        return self


class ConnectorDef(Strict):
    """A mail source or a delivery target. Secrets are named by environment variable, never stored."""

    kind: ConnectorKind
    name: str
    enabled: bool = True
    settings: dict[str, str | int | bool] = Field(default_factory=dict)
    secret_env: dict[str, str] = Field(default_factory=dict)


class Profile(Strict):
    """Everything the person defines: the fields, the tables they rest on, the outputs."""

    name: str
    version: int = 1
    description: str = ""
    order_no_prefix: str = "CD-"
    tables: list[TableDef]
    fields: list[FieldDef]
    outputs: list[OutputDef] = Field(default_factory=list)
    watch: list[str] = Field(default_factory=list)  # the fields "What changed" asks the whole desk about

    @model_validator(mode="after")
    def _consistent(self) -> Profile:
        keys = [f.key for f in self.fields]
        if len(keys) != len(set(keys)):
            raise ValueError("field keys must be unique")
        names = [t.name for t in self.tables]
        if len(names) != len(set(names)):
            raise ValueError("table names must be unique")
        histories = [t for t in self.tables if t.role == "history"]
        if len(histories) > 1:
            raise ValueError("a profile has at most one history table")
        directories = {t.name for t in self.tables if t.role == "directory"}
        for f in self.fields:
            if f.type == "code" and f.table not in directories:
                raise ValueError(f"field {f.key} points to {f.table}, which is not a directory table")
        roles = [f.role for f in self.fields if f.role]
        if len(roles) != len(set(roles)):
            raise ValueError("field roles must be unique")
        unknown = [k for k in self.watch if k not in keys]
        if unknown:
            raise ValueError(f"watch names fields the profile does not have: {', '.join(unknown)}")
        return self

    def field(self, key: str) -> FieldDef:
        for f in self.fields:
            if f.key == key:
                return f
        raise KeyError(key)

    @property
    def keys(self) -> list[str]:
        return [f.key for f in self.fields]

    @property
    def history(self) -> TableDef | None:
        return next((t for t in self.tables if t.role == "history"), None)

    @property
    def directories(self) -> list[TableDef]:
        return [t for t in self.tables if t.role == "directory"]

    @property
    def customer_key(self) -> str | None:
        """The field that holds the customer: the history's customer column, else the field whose role is customer."""
        history = self.history
        if history is not None and history.customer in self.keys:
            return history.customer
        return next((f.key for f in self.fields if f.role == "customer"), None)

    @property
    def customers(self) -> TableDef | None:
        """The directory the customer's codes come from."""
        key = self.customer_key
        table = self.field(key).table if key else None
        return self.table(table) if table else None

    def table(self, name: str) -> TableDef:
        for t in self.tables:
            if t.name == name:
                return t
        raise KeyError(name)

    def order_model(self) -> type[BaseModel]:
        """The typed model of one order's values, generated from the fields."""
        return _order_model(self)


_ORDER_MODELS: dict[str, type[BaseModel]] = {}


def _order_model(profile: Profile) -> type[BaseModel]:
    signature = profile.model_dump_json(include={"name", "version", "fields"})
    cached = _ORDER_MODELS.get(signature)
    if cached is not None:
        return cached
    fields: dict[str, Any] = {f.key: (TYPES[f.type].model | None, None) for f in profile.fields}
    model = create_model(  # type: ignore[call-overload]
        f"Order_{re.sub(r'[^A-Za-z0-9]', '_', profile.name)}",
        __config__=ConfigDict(extra="forbid"),
        **fields,
    )
    _ORDER_MODELS[signature] = model
    return model


# --- Mail: what arrives ------------------------------------------------------------------------


class Attachment(Strict):
    filename: str
    content_type: str
    size: int
    sha256: str
    text: str | None = None
    path: str | None = None
    to_model: bool = False


class Mail(Strict):
    """One message, whichever connector brought it. ``text`` is what Savant reads and quotes are found in."""

    id: str
    message_id: str | None = None
    in_reply_to: str | None = None
    references: list[str] = Field(default_factory=list)
    sender: str
    to: list[str] = Field(default_factory=list)
    cc: list[str] = Field(default_factory=list)
    subject: str = ""
    received_at: datetime
    body: str
    attachments: list[Attachment] = Field(default_factory=list)
    connector: str = "upload"

    @field_validator("received_at")
    @classmethod
    def _aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("received_at must carry its time zone")
        return value

    @property
    def sender_domain(self) -> str:
        address = re.findall(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)", self.sender)
        return address[-1].lower() if address else ""

    def text(self) -> str:
        """The one canonical text: header lines, the body, then each attachment read as text."""
        head = [f"From: {self.sender}"]
        if self.to:
            head.append(f"To: {', '.join(self.to)}")
        if self.cc:
            head.append(f"Cc: {', '.join(self.cc)}")
        head += [f"Date: {self.received_at.isoformat()}", f"Subject: {self.subject}"]
        out = "\n".join(head) + "\n\n" + self.body.strip()
        for a in self.attachments:
            if a.text:
                out += f"\n\n=== Attachment: {a.filename} ===\n{a.text.strip()}"
        return out


# --- The desk: the context ---------------------------------------------------------------------


class Correction(Strict):
    """An operator's change to what Savant filled, kept as memory for the next orders."""

    order_no: str
    customer_code: str | None = None
    field: str
    model_value: str
    human_value: str
    at: datetime


@dataclass
class Desk:
    """The context Savant reads: typed rows, as dicts for speed (14k rows)."""

    history: list[dict[str, Any]]
    directories: dict[str, list[dict[str, Any]]]
    recent: list[dict[str, Any]] = field(default_factory=list)
    corrections: list[Correction] = field(default_factory=list)
    history_scope: str = "every order the desk keyed"
    pointer: list[dict[str, Any]] = field(default_factory=list)
    sender_records: list[dict[str, Any]] = field(default_factory=list)
    mailbox: list[dict[str, Any]] = field(default_factory=list)  # what the desk was sent besides orders, oldest first
    rules: list[Rule] = field(default_factory=list)  # the rulebook's rules a reading is shown, already picked by day


# --- What Savant answers, and what code makes of it ---------------------------------------------


class FieldAnswer(Strict):
    """One field as Savant writes it on the wire: strings in canonical forms, "" for nothing."""

    value: str
    source: Source
    quote: str
    past_orders: list[str]
    note: str


class Flag(Strict):
    code: str
    message: str
    level: FlagLevel = "warn"


class Evidence(Strict):
    """Where a value came from and what the checks found. The typed value lives in the order."""

    source: Source
    raw: str
    quote: str = ""
    quote_span: tuple[int, int] | None = None
    past_orders: list[str] = Field(default_factory=list)
    note: str = ""
    flags: list[Flag] = Field(default_factory=list)


class Usage(Strict):
    prompt_tokens: int = 0
    cached_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    latency_ms: int = 0
    attempts: int = 1
    finish_reason: str | None = None
    cost_usd: Number = Decimal(0)


class RequestMeta(Strict):
    model: str
    effort: str
    history_format: str
    cache_key: str
    prompt_version: str
    block_chars: dict[str, int] = Field(default_factory=dict)
    history_rows: int = 0


class Extraction(Strict):
    """One order of one reading. ``values`` is the JSON form of ``profile.order_model()``."""

    values: dict[str, Any]
    evidence: dict[str, Evidence]
    summary: str = ""
    order_index: int = 0
    order_count: int = 1
    request: RequestMeta | None = None
    usage: Usage | None = None
    raw: str | None = None
    reasoning: str | None = None
    error: str | None = None

    def typed(self, profile: Profile) -> BaseModel:
        return profile.order_model().model_validate(self.values)

    @property
    def flag_count(self) -> int:
        return sum(1 for e in self.evidence.values() for f in e.flags if f.level == "warn")


class Change(Strict):
    """One lasting change in how the desk keys a field, as Savant found it, and what the checks found."""

    customer_code: str
    customer_name: str = ""
    scope: str = ""
    old: str = ""
    new: str = ""
    since: date | None = None
    last_old_order: str = ""
    first_new_order: str = ""
    note: str = ""
    flags: list[Flag] = Field(default_factory=list)


class ChangeReport(Strict):
    """One question about the whole desk: every change in how it keys one field, and what the call cost."""

    field: str
    summary: str = ""
    changes: list[Change] = Field(default_factory=list)
    request: RequestMeta | None = None
    usage: Usage | None = None
    raw: str | None = None
    error: str | None = None


class Reading(Strict):
    """One reading of one mail: the orders it asks for, in the mail's order, and what the call cost."""

    orders: list[Extraction] = Field(default_factory=list)
    summary: str = ""
    request: RequestMeta | None = None
    usage: Usage | None = None
    raw: str | None = None
    reasoning: str | None = None
    error: str | None = None

    def extractions(self) -> list[Extraction]:
        """Each order on its own, carrying the call's request, usage and error."""
        call = {"request": self.request, "usage": self.usage, "raw": self.raw, "reasoning": self.reasoning, "error": self.error}
        if not self.orders:
            return [Extraction(values={}, evidence={}, summary=self.summary, **call)]
        n = len(self.orders)
        return [o.model_copy(update={**call, "order_index": i, "order_count": n}) for i, o in enumerate(self.orders)]


class Rule(Strict):
    """One notice in the desk's rulebook: which orders it covers, the field it sets, and the days it holds."""

    id: str
    field: str
    covers: RuleCover
    codes: list[str] = Field(default_factory=list)  # site, customer or country codes; none when it covers every order
    replaces: str = ""  # the value it replaces when it replaces only one
    value: str
    starts: date | None = None
    ends: date | None = None
    state: RuleState = "in_force"
    mail: str = ""  # the heading of the mail that set it: date | from | subject
    mail_id: str = ""
    quote: str = ""
    later: str = ""  # the later mails that postponed, changed or withdrew it, and their words
    note: str = ""
    flags: list[Flag] = Field(default_factory=list)

    @property
    def verified(self) -> bool:
        return not any(f.level == "warn" for f in self.flags)


class Rulebook(Strict):
    """What one read of the desk's mailbox found: the rules, and what the calls cost."""

    rules: list[Rule] = Field(default_factory=list)
    summary: str = ""
    method: str = "whole"
    mails: int = 0
    through: datetime | None = None  # the newest mail read
    calls: int = 0
    request: RequestMeta | None = None
    usage: Usage | None = None
    raw: str | None = None
    error: str | None = None
