from __future__ import annotations

import hashlib
from datetime import timedelta
from email.message import EmailMessage

from sub_qperator.mail import html_to_text, parse_mime, parse_text


def _message(**headers: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = headers.get("From", "Jan Peeters <jan@acme.be>")
    msg["To"] = headers.get("To", "orders@desk.example")
    msg["Subject"] = headers.get("Subject", "Transport order")
    msg["Date"] = headers.get("Date", "Tue, 08 Dec 2026 09:15:00 +0100")
    return msg


def test_plain() -> None:
    msg = _message()
    msg.set_content("Please load 24 t on 08.12.2026.\n")
    mail, blobs = parse_mime(msg.as_bytes())
    assert mail.body == "Please load 24 t on 08.12.2026."
    assert mail.sender == "Jan Peeters <jan@acme.be>"
    assert mail.to == ["orders@desk.example"]
    assert mail.subject == "Transport order"
    assert mail.attachments == [] and blobs == {}
    assert mail.id == hashlib.sha256(msg.as_bytes()).hexdigest()[:16]


def test_html_only_strips_tags_and_separates_cells() -> None:
    msg = _message()
    msg.set_content(
        "<html><head><style>p{}</style></head><body><p>Hello&nbsp;desk</p>"
        "<table><tr><td>Weight</td><td>24 t</td></tr><tr><td>Date</td><td>08.12.2026</td></tr></table>"
        "<script>alert(1)</script></body></html>",
        subtype="html",
    )
    mail, _ = parse_mime(msg.as_bytes())
    assert "<" not in mail.body and "alert" not in mail.body and "p{}" not in mail.body
    assert "Weight | 24 t |" in mail.body
    assert "Date | 08.12.2026 |" in mail.body
    assert "Hello" in mail.body


def test_alternative_prefers_plain() -> None:
    msg = _message()
    msg.set_content("plain version")
    msg.add_alternative("<p>html version</p>", subtype="html")
    mail, _ = parse_mime(msg.as_bytes())
    assert mail.body == "plain version"


def _forwarded() -> bytes:
    inner = _message(From="Maria <maria@beta.it>", Subject="Ordine 77")
    inner.set_content("Carico 12 bancali il 9 dicembre.")
    outer = _message(Subject="Fwd: Ordine 77")
    outer.set_content("See below.")
    outer.add_attachment(inner)
    return outer.as_bytes()


def test_forwarded_message_body_is_inlined() -> None:
    mail, _ = parse_mime(_forwarded())
    assert mail.body.startswith("See below.")
    assert "Carico 12 bancali il 9 dicembre." in mail.body
    assert mail.attachments == []


def test_forwarded_message_headers_are_inlined() -> None:
    mail, _ = parse_mime(_forwarded())
    assert "---------- Forwarded message ----------" in mail.body
    assert "From: Maria <maria@beta.it>" in mail.body
    assert "Subject: Ordine 77" in mail.body
    assert "Carico 12 bancali il 9 dicembre." in mail.body
    assert mail.attachments == []


def test_csv_attachment_read_inline() -> None:
    msg = _message()
    msg.set_content("Lines attached.")
    msg.add_attachment("sku,qty\nA,1\n", subtype="csv", filename="lines.csv")
    mail, blobs = parse_mime(msg.as_bytes())
    (att,) = mail.attachments
    assert att.filename == "lines.csv" and att.content_type == "text/csv"
    assert att.text.replace("\r\n", "\n") == "sku,qty\nA,1\n"
    assert att.to_model is False and blobs == {}
    assert "=== Attachment: lines.csv ===" in mail.text()


def test_pdf_and_png_kept_as_blobs() -> None:
    pdf, png = b"%PDF-1.4 fake order", b"\x89PNG\r\n\x1a\nfake"
    msg = _message()
    msg.set_content("Order attached.")
    msg.add_attachment(pdf, maintype="application", subtype="pdf", filename="order.pdf")
    msg.add_attachment(png, maintype="image", subtype="png", filename="shot.png")
    mail, blobs = parse_mime(msg.as_bytes())
    by_name = {a.filename: a for a in mail.attachments}
    assert by_name["order.pdf"].to_model and by_name["shot.png"].to_model
    assert by_name["order.pdf"].text is None
    assert by_name["order.pdf"].size == len(pdf)
    assert blobs[hashlib.sha256(pdf).hexdigest()] == pdf
    assert blobs[hashlib.sha256(png).hexdigest()] == png


def test_latin1_body() -> None:
    msg = _message()
    msg.set_content("Gewicht 24 t, Ansprechpartner Müller, Straße 5", charset="latin-1")
    raw = msg.as_bytes()
    mail, _ = parse_mime(raw)
    assert "Müller" in mail.body and "Straße" in mail.body


def test_date_keeps_its_zone() -> None:
    msg = _message(Date="Tue, 08 Dec 2026 09:15:00 +0100")
    msg.set_content("x")
    mail, _ = parse_mime(msg.as_bytes())
    assert mail.received_at.utcoffset() == timedelta(hours=1)
    assert mail.received_at.hour == 9


def test_thread_headers() -> None:
    msg = _message()
    msg["Message-ID"] = "<b@acme.be>"
    msg["In-Reply-To"] = "<a@desk.example>"
    msg["References"] = "<root@acme.be> <a@desk.example>"
    msg.set_content("reply")
    mail, _ = parse_mime(msg.as_bytes())
    assert mail.message_id == "<b@acme.be>"
    assert mail.in_reply_to == "<a@desk.example>"
    assert mail.references == ["<root@acme.be>", "<a@desk.example>"]


def test_unsafe_attachment_name_cleaned() -> None:
    msg = _message()
    msg.set_content("x")
    msg.add_attachment(b"data", maintype="application", subtype="octet-stream", filename="../evil\\name.bin")
    mail, _ = parse_mime(msg.as_bytes())
    assert "/" not in mail.attachments[0].filename and "\\" not in mail.attachments[0].filename


def test_parse_text_with_headers() -> None:
    mail = parse_text("From: jan@acme.be\nSubject: Order 5\nDate: Tue, 08 Dec 2026 09:15:00 +0100\n\nLoad 24 t.\n")
    assert mail.sender == "jan@acme.be"
    assert mail.subject == "Order 5"
    assert mail.received_at.utcoffset() == timedelta(hours=1)
    assert mail.body == "Load 24 t."
    assert mail.connector == "paste"


def test_parse_text_without_headers() -> None:
    mail = parse_text("Load 24 t.", sender="x@y.be", subject="S")
    assert mail.sender == "x@y.be" and mail.subject == "S" and mail.body == "Load 24 t."
    assert mail.received_at.tzinfo is not None


def test_html_to_text_unescapes() -> None:
    assert html_to_text("A &amp; B<br>C") == "A & B\nC"
