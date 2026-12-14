"""The review queue as the operator sees it: the rows, one order with its evidence, and its files."""

from __future__ import annotations

import shutil
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from sub_qperator.app.models import FilePayload, OrderRecord, OrderStatus, OrderSummary, StoredMail
from sub_qperator.app.repositories.deliveries import DeliveryRepo
from sub_qperator.app.repositories.files import MailFiles, SetupFiles
from sub_qperator.app.repositories.mails import MailRepo
from sub_qperator.app.repositories.orders import OrderRepo
from sub_qperator.app.repositories.runs import RunRepo
from sub_qperator.app.schemas import (
    AttachmentOut,
    DeliveryOut,
    FieldOut,
    HabitValue,
    MailOut,
    OrderDetail,
    OrderList,
    OrderListItem,
    PreviewOut,
    Sibling,
    UsageOut,
)
from sub_qperator.app.services.delivery import Delivery, template_of
from sub_qperator.app.services.desk import BaseDesk, DeskCache, recency
from sub_qperator.app.services.memory import DeskMemory
from sub_qperator.app.services.values import as_json, check, first_set, jsonable, typed
from sub_qperator.app.shared.errors import BadTemplate, NotFound
from sub_qperator.desk import directory_keys
from sub_qperator.fieldtypes import canonical
from sub_qperator.files import plain_name
from sub_qperator.render import MEDIA_TYPES
from sub_qperator.types import Evidence, FieldDef, Flag, OutputDef, Profile

HABIT_ORDERS = 20


def _customer_names(profile: Profile, base: BaseDesk) -> dict[str, str]:
    key, table = profile.customer_key, profile.customers
    if key is None or table is None:
        return {}
    column = profile.field(key).fill.get("name", "name")
    return {str(r.get(table.key)): str(r.get(column) or "") for r in base.desk.directories.get(table.name, [])}


class Queue:
    def __init__(self, *, orders: OrderRepo, mails: MailRepo, runs: RunRepo, deliveries: DeliveryRepo,
                 mail_files: MailFiles, setup: SetupFiles, desk: DeskCache, memory: DeskMemory,
                 delivery: Delivery) -> None:
        self.orders = orders
        self.mails = mails
        self.runs = runs
        self.deliveries = deliveries
        self.mail_files = mail_files
        self.setup = setup
        self.desk = desk
        self.memory = memory
        self.delivery = delivery

    def search(self, *, status: OrderStatus | None, q: str | None, limit: int, offset: int) -> OrderList:
        profile = self.setup.profile()
        names = _customer_names(profile, self.desk.base(profile))
        search = (q or "").strip() or None
        codes = [code for code, name in names.items() if search and search.casefold() in name.casefold()]
        rows = self.orders.summaries(status=status, search=search, codes=codes, limit=limit, offset=offset)
        counts = self.orders.counts(search=search, codes=codes)
        items = [_item(profile, names, row) for row in rows]
        return OrderList(items=items, counts=counts, total=counts.get(status, 0) if status else sum(counts.values()))

    def order(self, order_id: int) -> OrderRecord:
        order = self.orders.get(order_id)
        if order is None:
            raise NotFound(f"No order {order_id}.")
        return order

    def stored_mail(self, mail_id: str) -> StoredMail:
        stored = self.mails.get(mail_id)
        if stored is None:
            raise NotFound(f"No mail {mail_id}.")
        return stored

    def detail(self, order_id: int) -> OrderDetail:
        order = self.order(order_id)
        stored = self.stored_mail(order.mail_id)
        profile = self.setup.profile()
        base = self.desk.base(profile)
        fields = self.fields(profile, order)
        extraction = order.extraction
        key = profile.history.key if profile.history else ""
        recent = {str(r.get(key)): r for r in self.memory.recent(profile, base)}
        cited = sorted({o for f in fields for o in f.past_orders})
        rows = {no: row for no in cited if (row := base.orders.get(no) or recent.get(no))}
        customer = next((f.value for f in fields if f.key == profile.customer_key), None)
        run = self.runs.latest(order.mail_id)
        label = extraction.summary if extraction else None
        return OrderDetail(
            id=order.id,
            order_index=order.order_index,
            order_count=order.order_count,
            label=label,
            mail_summary=order.mail_summary,
            siblings=[Sibling(id=r.id, order_index=r.order_index, status=r.status,
                              label=r.extraction.summary if r.extraction else None)
                      for r in self.orders.siblings(order.mail_id)],
            status=order.status,
            status_reason=order.status_reason,
            order_no=order.order_no,
            rule_alert=order.rule_alert,
            rulebook_id=order.rulebook_id,
            summary=order.mail_summary or label or "",
            customer_name=_customer_names(profile, base).get(str(customer)) if customer else None,
            error=extraction.error if extraction else None,
            mail=_mail(stored),
            fields=fields,
            evidence={no: {k: jsonable(v) for k, v in row.items()} for no, row in rows.items()},
            usage=_usage(order, run.replayed if run else False),
            outputs=[o.name for o in profile.outputs if o.enabled],
            started_at=order.started_at,
            approved_at=order.approved_at,
            rerun_note=order.rerun_note,
            triage=order.triage,
            deliveries=[DeliveryOut(connector=d.connector, ok=d.ok, detail=d.detail, paths=d.paths)
                        for d in self.deliveries.for_order(order_id)],
        )

    def fields(self, profile: Profile, order: OrderRecord) -> list[FieldOut]:
        """Each field with its value, Savant's value, the evidence, the checks and the customer's habit."""
        base = self.desk.base(profile)
        reading = order.extraction
        read = typed(profile, reading.values if reading else None)
        current = typed(profile, first_set(order.draft, order.approved, reading.values if reading else None))
        shown = as_json(profile, current)
        said = as_json(profile, read)
        codes = directory_keys(profile, base.desk)
        key = profile.customer_key
        history = self._customer_rows(profile, base, current.get(key) if key else None)
        out = []
        for f in profile.fields:
            evidence = reading.evidence.get(f.key) if reading else None
            edited = canonical(current[f.key]) != canonical(read[f.key])
            out.append(_field(f, shown[f.key], said[f.key], evidence, edited,
                              _flags(f, current[f.key], evidence, edited, codes),
                              _master(profile, f, current[f.key], base), _habit(history, f.key)))
        return out

    def output(self, order_id: int, name: str) -> FilePayload:
        """An output's file: the one the approval wrote, else rendered now from the draft or the reading."""
        order = self.order(order_id)
        profile = self.setup.profile()
        output = _output(profile, name)
        stored = self.delivery.stored(order.order_no, name) if order.order_no else None
        if stored is not None:
            media = MEDIA_TYPES.get(stored.suffix.lstrip(".").lower(), "application/octet-stream")
            return FilePayload(stored.name, media, stored.read_bytes())
        rendered = self.delivery.render(output, self._context(profile, order))
        return FilePayload(rendered.filename, rendered.media_type, rendered.content.encode("utf-8"))

    def preview(self, name: str, order_id: int, template: str | None) -> PreviewOut:
        """An output rendered for one order, with unsaved template text in place of the stored template if given."""
        profile = self.setup.profile()
        output = _output(profile, name)
        context = self._context(profile, self.order(order_id))
        file = template_of(output)
        if template is None or file is None:
            rendered = self.delivery.render(output, context)
        elif not plain_name(file):
            raise BadTemplate(f"The template name {file!r} is not a plain file name.")
        else:
            with tempfile.TemporaryDirectory(prefix="sub-qperator-preview-") as folder:
                if self.setup.templates.exists():
                    shutil.copytree(self.setup.templates, folder, dirs_exist_ok=True)
                (Path(folder) / file).write_text(template, encoding="utf-8")
                rendered = self.delivery.render(output, context, Path(folder))
        return PreviewOut(filename=rendered.filename, media_type=rendered.media_type, text=rendered.content)

    def raw_mail(self, mail_id: str) -> FilePayload:
        stored = self.stored_mail(mail_id)
        suffix = Path(stored.raw_path).suffix
        kind = "message/rfc822" if suffix == ".eml" else "text/plain; charset=utf-8"
        return FilePayload(f"{mail_id}{suffix}", kind, self.mail_files.raw(stored))

    def attachment(self, mail_id: str, n: int) -> FilePayload:
        stored = self.stored_mail(mail_id)
        if not 0 <= n < len(stored.mail.attachments):
            raise NotFound(f"Mail {mail_id} has no attachment {n}.")
        a = stored.mail.attachments[n]
        data = self.mail_files.part(mail_id, a.sha256)
        if data is None and a.text is None:
            raise NotFound(f"The bytes of {a.filename} were not kept.")
        return FilePayload(a.filename, a.content_type, data if data is not None else (a.text or "").encode("utf-8"))

    def _context(self, profile: Profile, order: OrderRecord) -> dict[str, Any]:
        reading = order.extraction
        values = typed(profile, first_set(order.draft, order.approved, reading.values if reading else None))
        return self.delivery.context(
            profile, values, order_no=order.order_no or f"{profile.order_no_prefix}DRAFT-{order.id}",
            mail=self.stored_mail(order.mail_id).mail, evidence=reading.evidence if reading else {},
            directories=self.desk.base(profile).desk.directories,
        )

    def _customer_rows(self, profile: Profile, base: BaseDesk, customer: Any) -> list[dict[str, Any]]:
        table = profile.history
        if table is None or customer is None:
            return []
        recent = [r for r in self.memory.recent(profile, base) if r.get(table.customer or "") == customer]
        rows = recent + base.by_customer.get(str(customer), [])
        return sorted(rows, key=lambda r: recency(table, r), reverse=True)[:HABIT_ORDERS]


def _output(profile: Profile, name: str) -> OutputDef:
    output = next((o for o in profile.outputs if o.name == name), None)
    if output is None:
        raise NotFound(f"No output named {name!r}.")
    return output


def _item(profile: Profile, names: dict[str, str], row: OrderSummary) -> OrderListItem:
    values = first_set(row.draft, row.approved, row.extracted)
    usage = row.usage
    return OrderListItem(
        id=row.id, order_index=row.order_index, order_count=row.order_count, label=row.label,
        status=row.status, status_reason=row.status_reason, received_at=row.received_at,
        sender=row.sender, subject=row.subject, customer_code=row.customer_code,
        customer_name=names.get(row.customer_code or ""), order_no=row.order_no, flags=row.flag_count,
        habit_fields=row.habit_count, filled=sum(values.get(k) not in (None, "") for k in profile.keys),
        total=len(profile.keys), prompt_tokens=usage.prompt_tokens if usage else None,
        cached_tokens=usage.cached_tokens if usage else None,
        latency_s=round(usage.latency_ms / 1000, 1) if usage else None,
        cost_usd=round(float(usage.cost_usd) / max(row.order_count, 1), 6) if usage else None,  # this order's share
        triage_reason=row.triage.reason if row.triage else None,
        triage_category=row.triage.category if row.triage else None,
        started_at=row.started_at,
    )


def _mail(stored: StoredMail) -> MailOut:
    m = stored.mail
    return MailOut(
        id=stored.id, sender=m.sender, to=m.to, cc=m.cc, subject=m.subject, received_at=m.received_at, text=m.text(),
        attachments=[AttachmentOut(n=n, filename=a.filename, content_type=a.content_type, size=a.size,
                                   to_model=a.to_model) for n, a in enumerate(m.attachments)],
    )


def _usage(order: OrderRecord, replayed: bool) -> UsageOut | None:
    reading = order.extraction
    if reading is None or reading.usage is None:
        return None
    u, meta = reading.usage, reading.request
    return UsageOut(
        prompt_tokens=u.prompt_tokens, cached_tokens=u.cached_tokens, completion_tokens=u.completion_tokens,
        reasoning_tokens=u.reasoning_tokens, latency_ms=u.latency_ms, latency_s=round(u.latency_ms / 1000, 1),
        cost_usd=float(u.cost_usd), attempts=u.attempts, model=meta.model if meta else None,
        effort=meta.effort if meta else None, cache_key=meta.cache_key if meta else None, replayed=replayed,
        shared_by=order.order_count, history_rows=meta.history_rows if meta else 0,
    )


def _field(f: FieldDef, value: Any, model_value: Any, evidence: Evidence | None, edited: bool, flags: list[Flag],
           master: dict[str, str] | None, habit: list[HabitValue]) -> FieldOut:
    return FieldOut(
        key=f.key, label=f.label, type=f.type, group=f.group, required=f.required, origin=f.origin, hint=f.hint,
        values=f.values, table=f.table, min=float(f.min) if f.min is not None else None,
        max=float(f.max) if f.max is not None else None, max_length=f.max_length, value=value,
        model_value=model_value, source=evidence.source if evidence else "empty",
        quote=evidence.quote if evidence else "", quote_span=evidence.quote_span if evidence else None,
        past_orders=evidence.past_orders if evidence else [], note=evidence.note if evidence else "",
        flags=flags, edited=edited, master=master, habit=habit,
    )


def _flags(f: FieldDef, value: Any, evidence: Evidence | None, edited: bool,
           codes: dict[str, dict[str, str]]) -> list[Flag]:
    """Savant's flags while the value is Savant's; once a person changed it, the checks of the new value."""
    if evidence is not None and not edited:
        return evidence.flags
    return check(f, value, codes)[1]


def _master(profile: Profile, f: FieldDef, value: Any, base: BaseDesk) -> dict[str, str] | None:
    if f.type != "code" or not f.fill or f.table is None or value is None:
        return None
    key = profile.table(f.table).key
    record = next((r for r in base.desk.directories.get(f.table, [])
                   if str(r.get(key, "")).casefold() == str(value).casefold()), None)
    return {k: str(v) for k, v in record.items() if v is not None} if record else None


def _habit(rows: list[dict[str, Any]], key: str) -> list[HabitValue]:
    counts = Counter(canonical(r.get(key)) for r in rows if r.get(key) not in (None, ""))
    return [HabitValue(value=value, count=n) for value, n in counts.most_common(3)]
