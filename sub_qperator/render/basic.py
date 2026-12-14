"""JSON and CSV, and the option reader every renderer shares."""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import date, time
from decimal import Decimal
from typing import Any

from sub_qperator.fieldtypes import canonical

_TRUE = {"true", "yes", "on", "1"}
_DELIMITER_NAMES = {"tab": "\t", "\\t": "\t"}
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
_PLAIN_NUMBER = re.compile(r"[+-]?\d+(?:\.\d+)?")


def option_on(options: dict[str, str], name: str) -> bool:
    return options.get(name, "").strip().lower() in _TRUE


def excel_cell(text: str) -> str:
    """Text a spreadsheet would run as a formula gets a leading apostrophe, so it shows as text.
    A number is left alone: -12.5 is a number, not a formula."""
    if text.startswith(_FORMULA_START) and not _PLAIN_NUMBER.fullmatch(text):
        return "'" + text
    return text


def json_value(value: Any) -> Any:
    """Numbers stay numbers (a decimal as a float, as the order model's JSON form has it); dates and
    times become their canonical text."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (date, time)):
        return canonical(value)
    return value


def render_json(context: dict[str, Any]) -> str:
    mail = context["mail"]
    document = {
        "order_no": context["order_no"],
        "profile": context["profile"],
        "created_at": context["now"].isoformat(timespec="seconds"),
        "values": {key: json_value(value) for key, value in context["order"].items()},
        "master": context["master"],
        "provenance": {
            key: {"source": f["source"], "quote": f["quote"], "past_orders": f["past_orders"]}
            for key, f in context["fields"].items()
            if f["source"] is not None
        },
        "mail": None if mail is None else {**mail, "received_at": mail["received_at"].isoformat()},
    }
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def render_csv(context: dict[str, Any], options: dict[str, str]) -> str:
    """One header row and one data row. Lines end in ``\\n``: the writer decides the platform's ends.
    For Excel (``excel_safe``, which follows ``bom`` unless set) no cell can run as a formula: the
    values come from mails, and opening the file must never execute one."""
    raw = options.get("delimiter", ",")
    delimiter = _DELIMITER_NAMES.get(raw, raw)
    if len(delimiter) != 1 or delimiter in '"\r\n':
        raise ValueError(f"a CSV delimiter is one character other than a quote or a line break, not {raw!r}")
    keys = list(context["order"])
    header = ["order_no", *keys]
    row = [context["order_no"], *(context["values"][key] for key in keys)]
    for key, field in context["fields"].items():
        record = context["master"].get(key, {})
        for name in field["fill"]:
            header.append(f"{key}__{name}")
            row.append(record.get(name, ""))
    if option_on(options, "excel_safe" if "excel_safe" in options else "bom"):
        row = [excel_cell(cell) for cell in row]
    buffer = io.StringIO()
    csv.writer(buffer, delimiter=delimiter, lineterminator="\n").writerows([header, row])
    return ("\N{BYTE ORDER MARK}" if option_on(options, "bom") else "") + buffer.getvalue()
