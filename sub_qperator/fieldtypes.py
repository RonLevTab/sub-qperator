"""Field types: how a value is written on the wire, read into Python, and printed back.

Savant writes every value as a string in one canonical form per type (dates ``YYYY-MM-DD``, times
``HH:MM``, weights whole kilograms, decimals with a dot). ``parse`` turns that string into the typed
value and accepts a few near forms, saying so. ``read_surface`` reads what a mail itself printed
("24.000 kg", "Tue 8 Dec", "13,6 ldm") so a value can be checked against its own quote. ``TYPES`` holds,
per type, all of it: the form the prompt states, the type an order holds, and the reader.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, time
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Annotated, Any

from pydantic import PlainSerializer

if TYPE_CHECKING:
    from sub_qperator.types import FieldDef


@dataclass(frozen=True)
class Parsed:
    value: Any
    reformatted: bool = False


class Unreadable(ValueError):
    """The text is not a value of this type."""


_MONTHS: dict[str, int] = {}
for _month, _names in enumerate(
    [
        "january jan januari januar janvier janv gennaio gen",
        "february feb februari februar fevrier fevr février févr febbraio",
        "march mar maart mrt marz maerz märz mär mrz mars marzo",
        "april apr avril aprile",
        "may mei mai maggio mag",
        "june jun juni juin giugno giu",
        "july jul juli juillet juil luglio lug",
        "august aug augustus aout août agosto ago",
        "september sep sept septembre settembre set",
        "october oct oktober okt octobre ottobre ott",
        "november nov novembre",
        "december dec dezember dez decembre décembre déc dicembre dic",
    ],
    start=1,
):
    for _name in _names.split():
        _MONTHS[_name] = _month

_MONTH_ALT = "|".join(sorted((re.escape(m) for m in _MONTHS), key=len, reverse=True))
_ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ][\d:.+\-Z]*)?$")
_NUM_DATE = re.compile(r"(?<!\d)(\d{1,2})[./-](\d{1,2})(?:[./-](\d{2,4}))?(?!\d)")
_WORD_DATE = re.compile(rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th|e|er|\.)?\s*(?:de\s+)?({_MONTH_ALT})\b\.?,?\s*(\d{{4}})?", re.IGNORECASE)
_WORD_DATE_EN = re.compile(rf"\b({_MONTH_ALT})\b\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s*(\d{{4}})?", re.IGNORECASE)
_TIME = re.compile(r"(?<!\d)(\d{1,2})(?:[:.hHu](\d{2})|\s*(?:h|uur|uhr)\b)(?!\d)", re.IGNORECASE)
_NUMBER = re.compile(r"\d+(?:[.,]\d+|[ \u00a0\u202f]\d{3}(?!\d))*")
_UNIT_KG = re.compile(r"^\s*(?:kg|kgs|kilo|kilos|kilogram|kilogramm|kilogrammes?|chilogrammi)\b", re.IGNORECASE)
_UNIT_T = re.compile(r"^\s*(?:t|to|ton|tons|tonne|tonnes|tonnen|tonnellate|mt)\b\.?", re.IGNORECASE)


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKC", text).strip()


def _number(text: str, *, decimal_unit: bool = False) -> Decimal:
    """Read one written number. A lone separator before exactly three digits groups thousands,
    unless the unit is one where decimals are the norm (tonnes, metres)."""
    s = re.sub(r"[\u00a0\u202f]", " ", text.strip())
    if re.fullmatch(r"\d{1,3}( \d{3})+", s):
        return Decimal(s.replace(" ", ""))
    s = s.replace(" ", "")
    if "," in s and "." in s:
        mark = "," if s.rfind(",") > s.rfind(".") else "."
        other = "." if mark == "," else ","
        s = s.replace(other, "").replace(mark, ".")
    elif "," in s or "." in s:
        sep = "," if "," in s else "."
        parts = s.split(sep)
        if len(parts) > 2 and all(len(p) == 3 for p in parts[1:]) or len(parts) == 2 and len(parts[1]) == 3 and not decimal_unit and len(parts[0]) <= 3:
            s = "".join(parts)
        elif len(parts) == 2:
            s = parts[0] + "." + parts[1]
        else:
            raise Unreadable(text)
    try:
        return Decimal(s)
    except InvalidOperation as exc:
        raise Unreadable(text) from exc


def _resolve_year(day: int, month: int, ref: date | None) -> date:
    if ref is None:
        raise Unreadable("no year and no mail date to place it")
    for year in (ref.year, ref.year + 1, ref.year - 1):
        try:
            candidate = date(year, month, day)
        except ValueError:
            continue
        if -120 <= (candidate - ref).days <= 300:
            return candidate
    raise Unreadable(f"{day}/{month} is far from the mail's date")


def _full_year(year: str) -> int:
    value = int(year)
    return value + 2000 if value < 100 else value


def read_date(text: str, ref: date | None = None) -> date:
    """A date as a mail or a person writes it: ISO, day first with dots, slashes or dashes, or a
    month name in English, Dutch, German, French or Italian. A missing year is placed near ``ref``."""
    s = _fold(text)
    m = _ISO_DATE.match(s)
    if m:
        try:
            return date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError as exc:
            raise Unreadable(text) from exc
    for pattern, order in ((_WORD_DATE, "dmy"), (_WORD_DATE_EN, "mdy"), (_NUM_DATE, "dmy")):
        for m in pattern.finditer(s):
            try:
                if pattern is _NUM_DATE:
                    day, month, year = int(m[1]), int(m[2]), m[3]
                elif order == "dmy":
                    day, month, year = int(m[1]), _MONTHS[m[2].lower()], m[3]
                else:
                    day, month, year = int(m[2]), _MONTHS[m[1].lower()], m[3]
                if not (1 <= month <= 12 and 1 <= day <= 31):
                    continue
                if year:
                    return date(_full_year(year), month, day)
                return _resolve_year(day, month, ref)
            except (ValueError, KeyError, Unreadable):
                continue
    raise Unreadable(text)


def read_time(text: str) -> time:
    s = _fold(text)
    if re.fullmatch(r"\d{4}", s):
        hours, minutes = int(s[:2]), int(s[2:])
        if hours < 24 and minutes < 60:
            return time(hours, minutes)
    m = _TIME.search(s)
    if not m:
        raise Unreadable(text)
    hours, minutes = int(m[1]), int(m[2] or 0)
    if hours > 23 or minutes > 59:
        raise Unreadable(text)
    return time(hours, minutes)


def read_weight(text: str) -> int:
    """Whole kilograms from "24000", "24.000 kg", "24 t", "23,5 to". Two numbers with no unit is unreadable."""
    s = _fold(text)
    found: list[Decimal] = []
    for m in _NUMBER.finditer(s):
        rest = s[m.end():]
        if _UNIT_T.match(rest):
            return int((_number(m[0], decimal_unit=True) * 1000).to_integral_value())
        if _UNIT_KG.match(rest):
            return int(_number(m[0]).to_integral_value())
        found.append(_number(m[0]))
    if len(found) == 1:
        return int(found[0].to_integral_value())
    raise Unreadable(text)


def read_integer(text: str) -> int:
    numbers = _NUMBER.findall(_fold(text))
    if len(numbers) != 1:
        raise Unreadable(text)
    value = _number(numbers[0])
    if value != value.to_integral_value():
        raise Unreadable(text)
    return int(value)


def read_decimal(text: str) -> Decimal:
    numbers = _NUMBER.findall(_fold(text))
    if len(numbers) != 1:
        raise Unreadable(text)
    return _number(numbers[0], decimal_unit=True).quantize(Decimal("0.01")).normalize()


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def canonical(value: Any) -> str:
    """The typed value back to its wire form, the form the prompt's history rows use too."""
    if value is None:
        return ""
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, time):
        return value.strftime("%H:%M")
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    return str(value)


Clock = Annotated[time, PlainSerializer(canonical, return_type=str, when_used="json")]
Number = Annotated[Decimal, PlainSerializer(lambda d: float(d), return_type=float, when_used="json")]


@dataclass(frozen=True)
class Reader:
    """How a value is read: its canonical form as is, any near form (and what a mail printed) by ``near``."""

    exact: re.Pattern[str]
    from_exact: Callable[[str], Any]
    near: Callable[[str, date | None], Any]


@dataclass(frozen=True)
class TypeSpec:
    """One field type: the form Savant writes it in, its type in an order (so its JSON form), its reader."""

    form: str
    model: Any
    reader: Reader | None = None  # None: text, its spacing tidied; an enum, one of its values


TYPES: dict[str, TypeSpec] = {
    "text": TypeSpec("Text in the desk's own words.", str),
    "reference": TypeSpec(
        "A reference made of this mail's own numbers, as printed or in the shape the desk writes this customer's "
        "references; never a past order's.", str),
    "code": TypeSpec("A code from the {table} table.", str),
    "enum": TypeSpec("One of the allowed values.", str),
    "date": TypeSpec(
        "One day, as an ISO 8601 date YYYY-MM-DD; a day named in words counts from the mail's date, and a week or "
        "a span is no single day.",
        date, Reader(re.compile(r"^\d{4}-\d{2}-\d{2}$"), date.fromisoformat, read_date)),
    "time": TypeSpec("A 24-hour time, HH:MM.", Clock,
                     Reader(re.compile(r"^\d{2}:\d{2}$"), time.fromisoformat, lambda text, ref: read_time(text))),
    "integer": TypeSpec("A whole number, digits only.", int,
                        Reader(re.compile(r"^\d{1,9}$"), int, lambda text, ref: read_integer(text))),
    "weight": TypeSpec("Whole kilograms, digits only.", int,
                       Reader(re.compile(r"^\d{1,7}$"), int, lambda text, ref: read_weight(text))),
    "decimal": TypeSpec("A number with a dot for decimals.", Number,
                        Reader(re.compile(r"^\d{1,6}(\.\d{1,3})?$"), lambda text: Decimal(text).normalize(),
                               lambda text, ref: read_decimal(text))),
}


def parse(field: FieldDef, raw: str, ref: date | None = None) -> Parsed:
    """The wire string to the typed value. ``""`` is None. Raises ``Unreadable``."""
    s = raw.strip()
    if s == "":
        return Parsed(None)
    reader = TYPES[field.type].reader
    if reader is None:
        return _allowed(field, s) if field.type == "enum" else Parsed(_clean_text(s), _clean_text(s) != s)
    if not reader.exact.match(s):
        return Parsed(reader.near(s, ref), True)
    try:
        return Parsed(reader.from_exact(s))
    except ValueError as exc:  # the canonical shape of no real value, as 2026-02-31
        raise Unreadable(s) from exc


def _allowed(field: FieldDef, s: str) -> Parsed:
    if s in field.values:
        return Parsed(s)
    folded = {v.casefold(): v for v in field.values}
    if s.casefold() in folded:
        return Parsed(folded[s.casefold()], True)
    raise Unreadable(f"{s!r} is not one of the allowed values")


def read_surface(field: FieldDef, quote: str, ref: date | None = None) -> Any | None:
    """What a quote from the mail says, in the field's type; None when it cannot be told."""
    reader = TYPES[field.type].reader
    if reader is None or not quote.strip():
        return None
    try:
        return reader.near(quote, ref)
    except Unreadable:
        return None


__all__ = [
    "TYPES",
    "Clock",
    "Number",
    "Parsed",
    "Reader",
    "TypeSpec",
    "Unreadable",
    "canonical",
    "parse",
    "read_date",
    "read_decimal",
    "read_integer",
    "read_surface",
    "read_time",
    "read_weight",
]
