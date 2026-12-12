"""Shape Savant's answer into a typed order. Pure: no network, so it can run again on stored answers.

Shape, do not block: a value that fails a check is kept and its field carries a flag with the reason;
the review page shows it amber. The one exception is a "mail only" field (a date) filled from the
history: the value goes, the flag says what it was, because a date is never the desk's habit.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from pydantic import ValidationError

from contextdesk.desk import directory_keys
from contextdesk.engine.client import RawAnswer
from contextdesk.engine.prompt import Request
from contextdesk.engine.schema import answer_model
from contextdesk.fieldtypes import Unreadable, canonical, parse, read_surface
from contextdesk.quotes import find_quote, ref_shape
from contextdesk.types import (
    Desk,
    Evidence,
    Extraction,
    FieldAnswer,
    FieldDef,
    Flag,
    Mail,
    Profile,
    RequestMeta,
    Usage,
)

PRICES = {"input": Decimal("0.10"), "cached": Decimal("0.01"), "output": Decimal("0.50")}


def cost_usd(usage: dict[str, int], prices: dict[str, Decimal] = PRICES) -> Decimal:
    """List price of one call: uncached input, cached input and output (reasoning bills as output)."""
    prompt = usage.get("prompt_tokens", 0)
    cached = min(usage.get("cached_tokens", 0), prompt)
    output = usage.get("completion_tokens", 0)
    total = (prompt - cached) * prices["input"] + cached * prices["cached"] + output * prices["output"]
    return (total / Decimal(1_000_000)).quantize(Decimal("0.000001"))


def _history_index(profile: Profile, desk: Desk) -> dict[str, dict[str, Any]]:
    table = profile.history
    if table is None:
        return {}
    return {str(r.get(table.key)): r for r in [*desk.history, *desk.recent]}


def _same(field: FieldDef, a: Any, b: Any) -> bool:
    if a is None or b is None:
        return a is b
    if field.type == "reference":
        return ref_shape(str(a)) == ref_shape(str(b))
    if field.type in ("text", "code", "enum"):
        return str(a).strip().casefold() == str(b).strip().casefold()
    return a == b


def shape_field(
    field: FieldDef,
    answer: FieldAnswer,
    *,
    mail_text: str,
    mail_date: Any,
    codes: dict[str, dict[str, str]],
    orders: dict[str, dict[str, Any]],
    order: dict[str, Any],
    own_ref_key: str | None = None,
) -> tuple[Any, Evidence]:
    flags: list[Flag] = []
    evidence = Evidence(
        source=answer.source,
        raw=answer.value,
        quote=answer.quote,
        past_orders=list(answer.past_orders),
        note=answer.note,
    )
    value: Any = None
    if answer.value.strip():
        try:
            parsed = parse(field, answer.value, ref=mail_date)
            value = parsed.value
            if parsed.reformatted:
                flags.append(Flag(code="reformatted", message=f"Written as {answer.value!r}, read as {canonical(value)}.", level="info"))
        except Unreadable as exc:
            code = "not_allowed" if field.type == "enum" else "bad_format"
            flags.append(Flag(code=code, message=f"{answer.value!r} cannot be read as a {field.type}: {exc}"))
    if value is None and answer.source != "empty" and not flags:
        flags.append(Flag(code="empty_with_source", message=f"Empty, though the source says {answer.source}.", level="info"))
    if value is not None and answer.source == "empty":
        flags.append(Flag(code="no_source", message="A value with no source."))

    if value is not None and field.mail_only and answer.source == "history":
        flags.append(Flag(code="mail_only_from_history", message=f"{canonical(value)} came from the history; this field is the mail's only, so it stays empty."))
        value = None

    if value is not None and field.type == "code" and field.table:
        known = codes.get(field.table, {})
        exact = known.get(str(value).casefold())
        if exact is None:
            flags.append(Flag(code="unknown_code", message=f"{value} is not a code in {field.table}."))
        elif exact != value:
            value = exact

    if value is not None and isinstance(value, (int, Decimal)):
        number = Decimal(value)
        if (field.min is not None and number < field.min) or (field.max is not None and number > field.max):
            flags.append(Flag(code="out_of_range", message=f"{canonical(value)} is outside {field.min} to {field.max}."))
    if value is not None and isinstance(value, str) and field.max_length and len(value) > field.max_length:
        flags.append(Flag(code="too_long", message=f"Longer than {field.max_length} characters."))

    if answer.quote.strip():
        span = find_quote(answer.quote, mail_text)
        evidence.quote_span = span
        if span is None and answer.source in ("mail", "directory"):
            flags.append(Flag(code="quote_not_found", message="The quote is not in the mail."))
        elif span is not None and value is not None and answer.source == "mail":
            said = read_surface(field, answer.quote, mail_date)
            if said is not None and not _same(field, said, value):
                flags.append(Flag(code="quote_disagrees", message=f"The mail says {canonical(said)}; the value is {canonical(value)}."))
    elif answer.source == "mail" and value is not None:
        flags.append(Flag(code="quote_missing", message="From the mail, but no quote."))

    if answer.source == "history" and value is not None:
        cited = [o for o in answer.past_orders if o]
        unknown = [o for o in cited if o not in orders]
        if not cited:
            flags.append(Flag(code="no_evidence", message="From the history, but no past order is cited."))
        if unknown:
            flags.append(Flag(code="unknown_order", message=f"Not in the history: {', '.join(unknown[:5])}."))
        carried = [o for o in cited if o in orders and _carries(field, orders[o], value, order, own_ref_key)]
        if cited and not unknown and not carried:
            flags.append(Flag(code="orders_disagree", message="None of the cited orders carries this value."))

    if field.required and value is None:
        flags.append(Flag(code="required_empty", message="A mandatory field is empty."))
    evidence.flags = flags
    return value, evidence


def _carries(field: FieldDef, row: dict[str, Any], value: Any, order: dict[str, Any], own_ref_key: str | None) -> bool:
    """Does a cited past order back this value? References follow a shape or a rule, not a copy."""
    past = row.get(field.key)
    if field.type == "reference":
        if past is not None and ref_shape(str(past)) == ref_shape(str(value)):
            return True
        own_ref = row.get(own_ref_key) if own_ref_key else None
        return own_ref is not None and past == own_ref and own_ref_key is not None and value == order.get(own_ref_key)
    return _same(field, past, value)


def shape(profile: Profile, desk: Desk, mail: Mail, raw: RawAnswer, request: Request, *, effort: str) -> Extraction:
    usage = Usage(
        prompt_tokens=raw.usage.get("prompt_tokens", 0),
        cached_tokens=raw.usage.get("cached_tokens", 0),
        completion_tokens=raw.usage.get("completion_tokens", 0),
        reasoning_tokens=raw.usage.get("reasoning_tokens", 0),
        latency_ms=raw.latency_ms,
        attempts=raw.attempts,
        finish_reason=raw.finish_reason,
        cost_usd=cost_usd(raw.usage),
    )
    meta = RequestMeta(
        model=raw.model,
        effort=effort,
        history_format=request.history_format,
        cache_key=request.cache_key,
        prompt_version=request.prompt_version,
        block_chars=request.block_chars,
        history_rows=request.history_rows,
    )
    empty = Extraction(values={}, evidence={}, request=meta, usage=usage, raw=raw.content, reasoning=raw.reasoning)
    if raw.error or not raw.content:
        empty.error = raw.error or f"no answer (finish_reason {raw.finish_reason})"
        return empty
    try:
        answer = answer_model(profile).model_validate_json(raw.content)
    except ValidationError as exc:
        empty.error = f"answer does not match the schema: {str(exc)[:500]}"
        return empty

    mail_text = mail.text()
    mail_date = mail.received_at.date()
    codes = directory_keys(profile, desk)
    orders = _history_index(profile, desk)
    values: dict[str, Any] = {}
    evidence: dict[str, Evidence] = {}
    stated = {f.key: getattr(answer, f.key).value for f in profile.fields}
    own_ref_key = next((f.key for f in profile.fields if f.role == "customer_reference"), None)
    for f in profile.fields:
        value, ev = shape_field(
            f,
            getattr(answer, f.key),
            mail_text=mail_text,
            mail_date=mail_date,
            codes=codes,
            orders=orders,
            order=stated,
            own_ref_key=own_ref_key,
        )
        values[f.key] = value
        evidence[f.key] = ev
    typed = profile.order_model().model_validate(values)
    return Extraction(
        values=typed.model_dump(mode="json"),
        evidence=evidence,
        summary=getattr(answer, "summary", ""),
        request=meta,
        usage=usage,
        raw=raw.content,
        reasoning=raw.reasoning,
    )
