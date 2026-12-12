"""Several loads in one mail: a list or a grid in the body, or a spreadsheet or a PDF table attached."""

from __future__ import annotations

import io
import re
import zipfile
from datetime import UTC, datetime
from typing import Any

COLUMNS = ("principal", "ref", "date", "time", "from", "to", "unload_date", "unload_time", "load_ref", "unload_ref",
           "goods", "package", "weight", "ldm", "equipment", "li")
LABELS = {"principal": "label_principal", "date": "label_load_date", "time": "label_load_time",
          "from": "label_load_site", "to": "label_unload_site", "unload_date": "label_unload_date",
          "unload_time": "label_unload_time", "ref": "label_customer_reference", "load_ref": "label_load_reference",
          "unload_ref": "label_unload_reference", "goods": "label_goods", "package": "label_package",
          "weight": "label_weight", "ldm": "label_loading_meters", "equipment": "label_equipment",
          "li": "label_load_indicator"}
STAMP = (2026, 12, 1, 0, 0, 0)
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PAGE_WIDTH = 277  # A4 landscape inside 10 mm margins


def text(value: Any) -> str:
    """A cell as a parser reads it."""
    return "" if value is None else str(value)


def columns(rows: list[dict[str, Any]]) -> list[str]:
    return [c for c in COLUMNS if any(text(row.get(c)) for row in rows)]


def body_list(rows: list[dict[str, Any]], cols: list[str], labels: dict[str, str]) -> list[str]:
    return [f"{n}) " + " | ".join(f"{labels[c]}: {text(row[c])}" for c in cols if text(row.get(c)))
            for n, row in enumerate(rows, 1)]


def grid(rows: list[dict[str, Any]], cols: list[str], labels: dict[str, str]) -> list[str]:
    head = [labels[c] for c in cols]
    body = [[text(row.get(c)) for c in cols] for row in rows]
    widths = [max(len(h), *(len(r[i]) for r in body)) for i, h in enumerate(head)]

    def line(cells: list[str]) -> str:
        return " | ".join(x.ljust(w) for x, w in zip(cells, widths)).rstrip()

    return [line(head), "-" * len(line(head)), *(line(r) for r in body)]


def xlsx(title: str, rows: list[dict[str, Any]], cols: list[str], labels: dict[str, str]) -> bytes:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = re.sub(r"[\\/*?:\[\]]", " ", title)[:31]
    sheet.append([labels[c] for c in cols])
    for row in rows:
        sheet.append([row.get(c) for c in cols])
    book.properties.created = book.properties.modified = datetime(*STAMP)
    buffer = io.BytesIO()
    book.save(buffer)
    return stable_zip(buffer.getvalue())


def stable_zip(data: bytes) -> bytes:
    """The same workbook as the same bytes: fixed entry times and a fixed modified stamp."""
    source = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            payload = source.read(info.filename)
            if info.filename == "docProps/core.xml":
                payload = re.sub(rb"(<dcterms:modified[^>]*>)[^<]*", rb"\g<1>2026-12-01T00:00:00Z", payload)
            target.writestr(zipfile.ZipInfo(info.filename, date_time=STAMP), payload, zipfile.ZIP_DEFLATED)
    return out.getvalue()


def pdf(title: str, rows: list[dict[str, Any]], cols: list[str], labels: dict[str, str]) -> bytes | None:
    """A one-page table in the PDF core font; None when a cell is not Latin-1 or the table cannot fit."""
    from fpdf import FPDF

    table = [[labels[c] for c in cols], *([text(row.get(c)) for c in cols] for row in rows)]
    try:
        "".join([title, *(x for r in table for x in r)]).encode("latin-1")
    except UnicodeEncodeError:
        return None
    doc = FPDF(orientation="L", format="A4")
    doc.set_compression(False)
    doc.set_creation_date(datetime(*STAMP, tzinfo=UTC))
    doc.set_margins(10, 10)
    doc.add_page()
    doc.set_font("Helvetica", "B", 12)
    doc.cell(0, 8, title)
    doc.ln(12)
    for size in (8, 7, 6):
        doc.set_font("Helvetica", size=size)
        widths = [max(doc.get_string_width(r[i]) for r in table) + 3 for i in range(len(cols))]
        if sum(widths) <= PAGE_WIDTH:
            break
    else:
        return None
    for r in table:
        for cell, width in zip(r, widths):
            doc.cell(width, 6, cell, border=1)
        doc.ln(6)
    return bytes(doc.output())


def pdf_strings(data: bytes) -> list[str]:
    """The text an uncompressed PDF draws, one string per shown cell."""
    out = []
    for raw in re.findall(rb"\(((?:\\.|[^\\)])*)\) ?Tj", data):
        out.append(re.sub(rb"\\(.)", rb"\1", raw).decode("latin-1"))
    return out
