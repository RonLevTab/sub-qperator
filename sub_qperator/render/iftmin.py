"""A simplified IFTMIN: the UN/EDIFACT D.96A forwarding instruction, built segment by segment.

Simplified, not a certified implementation: the segments a one-line road order needs, in the
order of the D.96A segment table, with no code list checked beyond the qualifiers written here.
Every component is made Latin-1-safe ASCII for UNOC (NFKD, combining marks dropped, a few letters
spelled out: Köln is Koln, Straße is Strasse), cut to 35 characters and release-escaped
(``? + : '`` each get a ``?``). Segments end with ``'`` and a newline, for reading.

Decisions:

- Parties (NAD, group 11), each with the desk's code (agency 91, assigned by the seller) and the
  name and address of its directory record: CZ consignor = the customer, IV invoicee = the invoice
  party, SF ship from = the pickup site, ST ship to = the delivery site.
- Dates (header DTM): 137 this message, 200 pick-up, 2 delivery; CCYYMMDD (102), or CCYYMMDDHHMM
  (203) when the stop has a time. Moments are written in their own zone, with no offset.
- The equipment goes in EQD's size-and-type description (C224), not its identification (C237):
  a booking names the kind of trailer, not a trailer.
- Free text (FTX) is split at spaces over up to five 35-character components.
- Every value no segment carries (a field without a role, or one whose role has no segment here,
  such as the office or a stop's reference) goes out as header free text FTX+AAI+++key=value, so
  nothing on the order is left out of the file.
- The interchange reference is the order number's letters and digits (an..14).
"""

from __future__ import annotations

import re
import textwrap
import unicodedata
from datetime import date, time
from decimal import Decimal
from typing import Any

from sub_qperator.fieldtypes import canonical

WIDTH = 35
FREE_TEXT_PARTS = 5
_RELEASE = re.compile(r"([?+:'])")
# Letters and marks NFKD leaves alone; the rest of what is not ASCII becomes "?".
_SPELLED = str.maketrans(
    {
        "ß": "ss", "ẞ": "SS", "æ": "ae", "Æ": "AE", "ø": "o", "Ø": "O", "œ": "oe", "Œ": "OE",
        "ł": "l", "Ł": "L", "đ": "d", "Đ": "D", "ð": "d", "Ð": "D", "þ": "th", "Þ": "Th", "ı": "i",
        "‘": "'", "’": "'", "‚": "'", "“": '"', "”": '"', "„": '"',
        "\N{HYPHEN}": "-", "\N{EN DASH}": "-", "\N{EM DASH}": "-", "\N{MINUS SIGN}": "-", "\N{EURO SIGN}": "EUR",
    }
)  # fmt: skip


def release(text: str) -> str:
    """EDIFACT release escaping: a ``?`` before each ``?``, ``+``, ``:`` and ``'``."""
    return _RELEASE.sub(r"?\1", text)


def ascii_text(value: Any) -> str:
    text = unicodedata.normalize("NFKD", canonical(value)).translate(_SPELLED)
    text = " ".join("".join(c for c in text if not unicodedata.combining(c)).split())
    text = "".join(c for c in text if c.isprintable())
    return text.encode("ascii", "replace").decode("ascii")


def segment(tag: str, *elements: Any) -> str:
    """One segment; a tuple is a composite element. Every component is made safe here, then empty
    components and elements at the end are dropped, as the syntax asks."""
    parts = [tag]
    for element in elements:
        components = [release(ascii_text(c)[:WIDTH]) for c in (element if isinstance(element, tuple) else (element,))]
        while components and not components[-1]:
            components.pop()
        parts.append(":".join(components))
    while len(parts) > 1 and not parts[-1]:
        parts.pop()
    return "+".join(parts) + "'"


def _free_text(text: str) -> tuple[str, ...]:
    lines = textwrap.wrap(ascii_text(text), WIDTH, break_long_words=True, break_on_hyphens=False)
    return tuple(lines[:FREE_TEXT_PARTS])


def render_iftmin(context: dict[str, Any], options: dict[str, str]) -> str:
    roles, order, master = context["roles"], context["order"], context["master"]
    written: set[str] = set()

    def take(role: str, *types: type) -> Any:
        """The value with this role, marked as written; None when empty or not of these types."""
        key = roles.get(role)
        value = order.get(key) if key else None
        if value is None or value == "" or not isinstance(value, types):
            return None
        written.add(key)
        return value

    def party(qualifier: str, role: str) -> list[str]:
        code = take(role, str)
        if code is None:
            return []
        record = master.get(roles[role], {})
        name, street, city = record.get("name"), record.get("street"), record.get("city")
        postcode, country = record.get("postcode"), record.get("country")
        return [segment("NAD", qualifier, (code, "", "91"), "", name, street, city, "", postcode, country)]

    def when(qualifier: str, stop: str) -> list[str]:
        day = take(f"{stop}.date", date)
        if day is None:
            return []
        clock = take(f"{stop}.time", time)
        if clock is None:
            return [segment("DTM", (qualifier, day.strftime("%Y%m%d"), "102"))]
        return [segment("DTM", (qualifier, day.strftime("%Y%m%d") + clock.strftime("%H%M"), "203"))]

    now = context["now"]
    head = [
        segment("BGM", "610", context["order_no"], "9"),
        segment("DTM", ("137", now.strftime("%Y%m%d%H%M"), "203")),
        *when("200", "pickup"),
        *when("2", "delivery"),
    ]
    groups: list[str] = []
    reference = take("customer_reference", str)
    if reference:
        groups.append(segment("RFF", ("CU", reference)))
    groups.append(segment("TDT", "20", "", "3"))
    for qualifier, role in (
        ("CZ", "customer"),
        ("IV", "invoice_party"),
        ("SF", "pickup.site"),
        ("ST", "delivery.site"),
    ):
        groups += party(qualifier, role)
    count = take("goods.package_count", int)
    package = take("goods.package_type", str)
    description = take("goods.description", str)
    weight = take("goods.gross_weight_kg", int, Decimal)
    metres = take("goods.loading_meters", int, Decimal)
    if any(value is not None for value in (count, package, description, weight, metres)):
        groups.append(segment("GID", "1", (count, package)))
        if description:
            groups.append(segment("FTX", "AAA", "", "", _free_text(description)))
        if weight is not None:
            groups.append(segment("MEA", "WT", "G", ("KGM", weight)))
        if metres is not None:
            groups.append(segment("MEA", "AAE", "LMT", ("MTR", metres)))
    equipment = take("equipment", str)
    if equipment:
        groups.append(segment("EQD", "TE", "", ("", "", "", equipment)))
    # Header free text sits after the dates in the segment table; it is built last, from what is left.
    free = [
        segment("FTX", "AAI", "", "", _free_text(f"{key}={text}"))
        for key, text in context["values"].items()
        if text and key not in written
    ]

    message = [segment("UNH", "1", ("IFTMIN", "D", "96A", "UN")), *head, *free, *groups]
    message.append(segment("UNT", len(message) + 1, "1"))
    control = re.sub(r"[^0-9A-Za-z]", "", context["order_no"])[-14:] or now.strftime("%y%m%d%H%M%S")
    sender = options.get("sender") or "SUB-QPERATOR"
    recipient = options.get("recipient") or "TMS"
    interchange = [
        "UNA:+.? '",
        segment("UNB", ("UNOC", "3"), sender, recipient, (now.strftime("%y%m%d"), now.strftime("%H%M")), control),
        *message,
        segment("UNZ", "1", control),
    ]
    return "\n".join(interchange) + "\n"
