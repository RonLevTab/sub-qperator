"""The checks a value must pass, each named once: Savant's answers and an operator's values pass the same ones.

A failed check is a Flag; the value stays (shape, do not block). Two checks also correct the value: a code
comes back in its directory's spelling, and a "mail only" value taken from the history is dropped.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from sub_qperator.fieldtypes import Unreadable, canonical, parse, read_surface
from sub_qperator.quotes import ref_shape
from sub_qperator.types import FieldAnswer, FieldDef, Flag

Codes = dict[str, dict[str, str]]
Row = dict[str, Any]


@dataclass(frozen=True)
class Basis:
    """What an answer's values are checked against: the mail, the directories' codes, the history, the order."""

    mail_text: str
    mail_date: date
    codes: Codes
    orders: dict[str, Row]
    own_ref_key: str | None = None
    order: Row = field(default_factory=dict)
    unread_files: tuple[str, ...] = ()  # sent to Savant as files (a PDF, a scan) with no text here to search


# --- any value, Savant's or an operator's ----------------------------------------------------------


def known_code(field: FieldDef, value: Any, codes: Codes) -> tuple[Any, Flag | None]:
    """A code in its directory's spelling; one the directory does not hold is kept and flagged."""
    if value is None or field.type != "code" or not field.table:
        return value, None
    exact = codes.get(field.table, {}).get(str(value).casefold())
    if exact is None:
        return value, Flag(code="unknown_code", message=f"{value} is not a code in {field.table}.")
    return exact, None


def in_range(field: FieldDef, value: Any) -> Flag | None:
    if not isinstance(value, int | Decimal) or isinstance(value, bool):
        return None
    number = Decimal(value)
    if (field.min is not None and number < field.min) or (field.max is not None and number > field.max):
        return Flag(code="out_of_range", message=f"{canonical(value)} is outside {field.min} to {field.max}.")
    return None


def short_enough(field: FieldDef, value: Any) -> Flag | None:
    if isinstance(value, str) and field.max_length and len(value) > field.max_length:
        return Flag(code="too_long", message=f"Longer than {field.max_length} characters.")
    return None


def required(field: FieldDef, value: Any) -> Flag | None:
    if field.required and value is None:
        return Flag(code="required_empty", message="A mandatory field is empty.")
    return None


def value_flags(field: FieldDef, value: Any, codes: Codes) -> tuple[Any, list[Flag]]:
    """A known code, in range, not too long: the checks of any value, whoever wrote it."""
    value, unknown = known_code(field, value, codes)
    return value, [f for f in (unknown, in_range(field, value), short_enough(field, value)) if f]


# --- Savant's answer: its form, its source, its quote, the past orders it cites --------------------


def parsed(field: FieldDef, raw: str, mail_date: date) -> tuple[Any, Flag | None]:
    """The answer's string typed; a near form is read and said, text that is not of the type is flagged."""
    if not raw.strip():
        return None, None
    try:
        read = parse(field, raw, ref=mail_date)
    except Unreadable as exc:
        code = "not_allowed" if field.type == "enum" else "bad_format"
        return None, Flag(code=code, message=f"{raw!r} cannot be read as a {field.type}: {exc}")
    if read.reformatted:
        return read.value, Flag(code="reformatted", message=f"Written as {raw!r}, read as {canonical(read.value)}.",
                                level="info")
    return read.value, None


def empty_with_source(answer: FieldAnswer) -> Flag | None:
    if answer.value.strip() or answer.source == "empty":
        return None
    return Flag(code="empty_with_source", message=f"Empty, though the source says {answer.source}.", level="info")


def no_source(answer: FieldAnswer, value: Any) -> Flag | None:
    if value is not None and answer.source == "empty":
        return Flag(code="no_source", message="A value with no source.")
    return None


def mail_only(field: FieldDef, answer: FieldAnswer, value: Any) -> tuple[Any, Flag | None]:
    """A "mail only" value (a date) taken from the history is dropped: a date is never the desk's habit."""
    if value is None or not field.mail_only or answer.source != "history":
        return value, None
    message = f"{canonical(value)} came from the history; this field is the mail's only, so it stays empty."
    return None, Flag(code="mail_only_from_history", message=message)


def quote(field: FieldDef, answer: FieldAnswer, value: Any, span: tuple[int, int] | None,
          mail_date: date, unread_files: tuple[str, ...] = ()) -> Flag | None:
    """A value from the mail is quoted, the quote is in the mail, and it says the value."""
    if not answer.quote.strip():
        missing = answer.source == "mail" and value is not None
        return Flag(code="quote_missing", message="From the mail, but no quote.") if missing else None
    if span is None:
        if answer.source not in ("mail", "directory"):
            return None
        if unread_files:
            return Flag(code="quote_in_file", level="info",
                        message=f"Not in the mail's text; Savant read {', '.join(unread_files)} as a file, which is not searched here.")
        return Flag(code="quote_not_found", message="The quote is not in the mail.")
    said = read_surface(field, answer.quote, mail_date) if value is not None and answer.source == "mail" else None
    if said is not None and not _same(field, said, value):
        return Flag(code="quote_disagrees", message=f"The mail says {canonical(said)}; the value is {canonical(value)}.")
    return None


def cited(field: FieldDef, answer: FieldAnswer, value: Any, basis: Basis) -> Flag | None:
    """A value from the history cites past orders the history holds, and one of them carries it."""
    if answer.source != "history" or value is None:
        return None
    orders = [o for o in answer.past_orders if o]
    unknown = [o for o in orders if o not in basis.orders]
    if not orders:
        return Flag(code="no_evidence", message="From the history, but no past order is cited.")
    if unknown:
        return Flag(code="unknown_order", message=f"Not in the history: {', '.join(unknown[:5])}.")
    if not any(_carries(field, basis.orders[o], value, basis) for o in orders):
        return Flag(code="orders_disagree", message="None of the cited orders carries this value.")
    return None


def _same(field: FieldDef, a: Any, b: Any) -> bool:
    if a is None or b is None:
        return a is b
    if field.type == "reference":
        return ref_shape(str(a)) == ref_shape(str(b))
    if field.type in ("text", "code", "enum"):
        return str(a).strip().casefold() == str(b).strip().casefold()
    return a == b


def _carries(field: FieldDef, row: Row, value: Any, basis: Basis) -> bool:
    """Does a cited past order back this value? References follow a shape or a rule, not a copy."""
    past = row.get(field.key)
    if field.type != "reference":
        return _same(field, past, value)
    if past is not None and ref_shape(str(past)) == ref_shape(str(value)):
        return True
    own = basis.own_ref_key
    return own is not None and row.get(own) is not None and past == row.get(own) and value == basis.order.get(own)
