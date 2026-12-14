"""Shape Savant's answer into a typed order. Pure: no network, so it can run again on stored answers.

Shape, do not block: a value that fails a check is kept and its field carries a flag with the reason;
the review page shows it amber. The one exception is a "mail only" field (a date) filled from the
history: the value goes, the flag says what it was, because a date is never the desk's habit.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from pydantic import ValidationError

from sub_qperator.desk import directory_keys
from sub_qperator.engine.checks import (
    Basis,
    cited,
    empty_with_source,
    mail_only,
    no_source,
    parsed,
    quote,
    required,
    value_flags,
)
from sub_qperator.engine.client import RawAnswer
from sub_qperator.engine.limits import cost_usd
from sub_qperator.engine.prompt import Request
from sub_qperator.engine.schema import answer_model
from sub_qperator.quotes import find_quote
from sub_qperator.types import (
    Desk,
    Evidence,
    Extraction,
    FieldAnswer,
    FieldDef,
    Mail,
    Profile,
    Reading,
    RequestMeta,
    Usage,
)

SCHEMA_MISMATCH = "answer does not match the schema"
NO_ORDER = "the answer holds no order"


def _history_index(profile: Profile, desk: Desk) -> dict[str, dict[str, Any]]:
    table = profile.history
    if table is None:
        return {}
    return {str(r.get(table.key)): r for r in [*desk.history, *desk.recent]}


def shape_field(field: FieldDef, answer: FieldAnswer, basis: Basis) -> tuple[Any, Evidence]:
    """One field's typed value, and the flag of every check it fails, in the order the checks run."""
    value, unread = parsed(field, answer.value, basis.mail_date)
    value, dropped = mail_only(field, answer, value)
    value, flags = value_flags(field, value, basis.codes)
    span = find_quote(answer.quote, basis.mail_text) if answer.quote.strip() else None
    found = [
        unread, empty_with_source(answer), no_source(answer, value), dropped, *flags,
        quote(field, answer, value, span, basis.mail_date, basis.unread_files), cited(field, answer, value, basis),
        required(field, value),
    ]
    evidence = Evidence(source=answer.source, raw=answer.value, quote=answer.quote, quote_span=span,
                        past_orders=list(answer.past_orders), note=answer.note, flags=[f for f in found if f])
    return value, evidence


def usage_of(raw: RawAnswer) -> Usage:
    return Usage(
        prompt_tokens=raw.usage.get("prompt_tokens", 0),
        cached_tokens=raw.usage.get("cached_tokens", 0),
        completion_tokens=raw.usage.get("completion_tokens", 0),
        reasoning_tokens=raw.usage.get("reasoning_tokens", 0),
        latency_ms=raw.latency_ms,
        attempts=raw.attempts,
        finish_reason=raw.finish_reason,
        cost_usd=cost_usd(raw.usage),
    )


def meta_of(raw: RawAnswer, request: Request, effort: str) -> RequestMeta:
    return RequestMeta(
        model=raw.model,
        effort=effort,
        history_format=request.history_format,
        cache_key=request.cache_key,
        prompt_version=request.prompt_version,
        block_chars=request.block_chars,
        history_rows=request.history_rows,
    )


def shape(profile: Profile, desk: Desk, mail: Mail, raw: RawAnswer, request: Request, *, effort: str) -> Reading:
    reading = Reading(request=meta_of(raw, request, effort), usage=usage_of(raw), raw=raw.content, reasoning=raw.reasoning)
    if raw.error or not raw.content:
        reading.error = raw.error or f"no answer (finish_reason {raw.finish_reason})"
        return reading
    try:
        answer = answer_model(profile).model_validate_json(raw.content)
    except ValidationError as exc:
        reading.error = f"{SCHEMA_MISMATCH}: {str(exc)[:500]}"
        return reading
    reading.summary = answer.summary
    if not answer.orders:
        reading.error = NO_ORDER
        return reading
    basis = Basis(
        mail_text=mail.text(),
        mail_date=mail.received_at.date(),
        codes=directory_keys(profile, desk),
        orders=_history_index(profile, desk),
        own_ref_key=next((f.key for f in profile.fields if f.role == "customer_reference"), None),
        unread_files=tuple(a.filename for a in mail.attachments if a.to_model and not a.text),
    )
    reading.orders = [_shape_order(profile, order, basis) for order in answer.orders]
    return reading


def _shape_order(profile: Profile, answer: Any, basis: Basis) -> Extraction:
    basis = replace(basis, order={f.key: getattr(answer, f.key).value for f in profile.fields})
    values: dict[str, Any] = {}
    evidence: dict[str, Evidence] = {}
    for f in profile.fields:
        values[f.key], evidence[f.key] = shape_field(f, getattr(answer, f.key), basis)
    typed = profile.order_model().model_validate(values)
    return Extraction(values=typed.model_dump(mode="json"), evidence=evidence, summary=answer.label)
