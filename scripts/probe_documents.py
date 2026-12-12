"""Can Savant read the order when it is only in an attachment? One mail per document type.

    uv run python scripts/probe_documents.py
"""

from __future__ import annotations

import io
import json
import sys
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from contextdesk.engine import extract  # noqa: E402
from contextdesk.engine.client import SubQClient, load_env  # noqa: E402
from contextdesk.mail import parse_mime  # noqa: E402
from contextdesk.profile import load_profile  # noqa: E402
from scripts.probe import filler_desk  # noqa: E402

LINES = [
    ("Transport order", "PO-778812"),
    ("Loading date", "15.12.2026, from 07:30"),
    ("Loading place", "Site 12, Havenstraat 40, 3600 Genk, BE"),
    ("Delivery place", "Site 40, Via Milano 3, 28100 Novara, IT"),
    ("Goods", "PVC granules, 26 pallets"),
    ("Gross weight", "18.450 kg"),
]
EXPECTED = {"customer_reference": "PO-778812", "load_date": "2026-12-15", "load_time": "07:30",
            "gross_weight_kg": 18450, "package_count": 26}


def text_pdf() -> bytes:
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(0, 10, "Probe Customer 3 BV - Transport order", new_x="LMARGIN", new_y="NEXT")
    for label, value in LINES:
        pdf.cell(0, 8, f"{label}: {value}", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def order_png() -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1400, 520), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("arial.ttf", 34)
    except OSError:
        font = ImageFont.load_default()
    draw.text((40, 30), "Probe Customer 3 BV - Transport order", fill="black", font=font)
    for i, (label, value) in enumerate(LINES):
        draw.text((40, 100 + i * 62), f"{label}: {value}", fill="black", font=font)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def scanned_pdf() -> bytes:
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.image(io.BytesIO(order_png()), x=10, y=10, w=190)
    return bytes(pdf.output())


def docx() -> bytes:
    from docx import Document

    doc = Document()
    doc.add_heading("Probe Customer 3 BV - Transport order", level=1)
    table = doc.add_table(rows=0, cols=2)
    for label, value in LINES:
        cells = table.add_row().cells
        cells[0].text, cells[1].text = label, value
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def xlsx() -> bytes:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "Order"
    sheet.append(["Field", "Value"])
    for label, value in LINES:
        sheet.append([label, value])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


DOCS = {
    "text-pdf": ("order.pdf", "application", "pdf", text_pdf),
    "scanned-pdf": ("order-scan.pdf", "application", "pdf", scanned_pdf),
    "word": ("order.docx", "application", "vnd.openxmlformats-officedocument.wordprocessingml.document", docx),
    "excel": ("order.xlsx", "application", "vnd.openxmlformats-officedocument.spreadsheetml.sheet", xlsx),
    "photo": ("order.png", "image", "png", order_png),
}


def mail_with(kind: str) -> bytes:
    filename, main, sub, make = DOCS[kind]
    m = EmailMessage()
    m["From"] = "Jan Peeters <j.peeters@probe3.example>"
    m["To"] = "orders@desk.example"
    m["Subject"] = "New transport order"
    m["Date"] = datetime(2026, 12, 7, 9, 14, tzinfo=timezone.utc).strftime("%a, %d %b %Y %H:%M:%S %z")
    m.set_content("Hello,\n\nplease find our transport order attached.\n\nKind regards,\nJan")
    m.add_attachment(make(), maintype=main, subtype=sub, filename=filename)
    return bytes(m)


def main() -> None:
    load_env(ROOT / ".env")
    profile = load_profile(ROOT / "profiles" / "road-freight.yaml")
    desk = filler_desk(profile, 200)
    client = SubQClient()
    report = {}
    for kind in DOCS:
        mail, blobs = parse_mime(mail_with(kind))
        extraction, raw, _ = extract(profile, desk, mail, client, effort="low", blobs=blobs)
        got = {k: extraction.values.get(k) for k in EXPECTED}
        right = sum(1 for k, v in EXPECTED.items() if got.get(k) == v)
        report[kind] = {"right": f"{right}/{len(EXPECTED)}", "got": got, "error": extraction.error,
                        "prompt_tokens": raw.usage.get("prompt_tokens"), "latency_s": round(raw.latency_ms / 1000)}
        print(kind, json.dumps(report[kind], default=str), flush=True)
    (ROOT / "runs" / "probes").mkdir(parents=True, exist_ok=True)
    (ROOT / "runs" / "probes" / "documents.json").write_text(json.dumps(report, indent=1, default=str))


if __name__ == "__main__":
    main()
