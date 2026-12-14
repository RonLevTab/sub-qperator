"""keyed_mailbox: the keyed method's two requests, the second with the desk's mailbox before the mail."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from appkit import PASTED, text_of
from test_reading_methods import all_text, paste_and_read, use

from sub_qperator.app.container import Services
from sub_qperator.app.models import StoredMail
from sub_qperator.app.repositories.mails import as_entry
from sub_qperator.app.services import reading as reading_module
from sub_qperator.types import Attachment, Mail

HEADING = "## The desk's mailbox:"
NOTICE = "From 1 December the Genk plant loads on mega trailers only."
T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def mail(n: int, at: datetime, body: str = "", **kw) -> Mail:
    return Mail(id=f"m{n}", sender=f"s{n}@example.com", subject=f"Subject {n}", received_at=at,
                body=body or f"Body {n}", **kw)


def store(services: Services, m: Mail) -> None:
    assert services.reader.mails.add(StoredMail(id=m.id, connector="upload", sha256=f"sha-{m.id}", raw_path="x",
                                                mail=m, created_at=m.received_at))


def write_mailbox(services: Services, *entries: dict) -> None:
    path: Path = services.reader.setup.mailbox
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")


def entry(date: str, text: str, subject: str = "s") -> dict:
    return {"date": date, "from": "x@example.com", "subject": subject, "text": text}


def test_as_entry_gives_minute_date_and_attachment_text():
    m = mail(1, datetime(2026, 12, 1, 9, 5, 42, tzinfo=UTC), "Hello", attachments=[
        Attachment(filename="a.txt", content_type="text/plain", size=1, sha256="h", text=" sheet "),
        Attachment(filename="logo.png", content_type="image/png", size=1, sha256="i")])
    e = as_entry(m)
    assert e == {"id": m.id, "date": "2026-12-01T09:05+00:00", "from": "s1@example.com", "subject": "Subject 1",
                 "text": "Hello\n\n=== Attachment: a.txt ===\nsheet"}


def test_before_keeps_earlier_mails_oldest_first_and_excludes_the_mail(services):
    for n in range(4):
        store(services, mail(n, T0 + timedelta(hours=n)))
    got = services.reader.mails.before(T0 + timedelta(hours=3), "m1", 10_000)
    assert [e["subject"] for e in got] == ["Subject 0", "Subject 2"]  # m3 is not before, m1 excluded


def test_before_cap_keeps_the_newest(services):
    for n in range(4):
        store(services, mail(n, T0 + timedelta(hours=n), "x" * 100))
    per_mail = 100 + len("Subject 0") + 80
    got = services.reader.mails.before(T0 + timedelta(days=1), "none", 2 * per_mail)
    assert [e["subject"] for e in got] == ["Subject 2", "Subject 3"]


def test_reader_mailbox_leaves_out_later_imported_mails_and_merges_by_date(services):
    store(services, mail(1, T0 + timedelta(days=1)))
    write_mailbox(services, entry("2026-11-30", "old notice"), entry("2026-12-02T10:00", "in between"),
                  entry("2026-12-05", "after"), entry("2026-12-05T08:00+00:00", "same day, later"))
    current = mail(9, datetime(2026, 12, 5, 7, 0, tzinfo=UTC))
    got = services.reader.mailbox(current)
    assert [e["text"] for e in got] == ["old notice", "Body 1", "in between"]


def test_reader_mailbox_cap_keeps_stored_first_then_the_newest_imported(services, monkeypatch):
    store(services, mail(1, T0, "s" * 100))
    stored_size = 100 + len("Subject 1") + 80
    imported_size = 50 + 1 + 80
    monkeypatch.setattr(reading_module, "MAILBOX_CHARS", stored_size + 2 * imported_size)
    write_mailbox(services, *(entry(f"2026-11-0{d}", str(d) * 50) for d in range(1, 5)))
    got = services.reader.mailbox(mail(9, T0 + timedelta(days=1)))
    assert [e["text"][0] for e in got] == ["3", "4", "s"]


def test_keyed_mailbox_sends_the_mailbox_in_the_second_request_only(api, services, fake):
    write_mailbox(services, entry("2026-01-05", NOTICE, "Genk equipment"))
    use(api, "keyed_mailbox")
    order_id = paste_and_read(api, services)
    assert len(fake.calls) == 2
    first, second = fake.calls
    assert HEADING not in all_text(first) and NOTICE not in all_text(first)
    assert "No past orders are given for this mail." in text_of(first.messages[1])
    assert HEADING in all_text(second) and NOTICE in all_text(second)
    assert "Genk equipment" in text_of(second.messages[1])  # in the stable block
    runs = [r for r in services.reader.runs.all() if r.order_id == order_id]
    assert len(runs) == 2 and api.get(f"/api/orders/{order_id}").json()["status"] == "review"


def test_keyed_sends_no_mailbox(api, services, fake):
    write_mailbox(services, entry("2026-01-05", NOTICE))
    use(api, "keyed")
    paste_and_read(api, services)
    assert not any(NOTICE in all_text(c) for c in fake.calls)


def test_keyed_mailbox_holds_an_earlier_stored_mail(api, services, fake):
    use(api, "keyed_mailbox")
    api.post("/api/mails", json={"text": PASTED.replace("PO 4500012345", "PO 1") + "\nEarlier stored text."})
    services.worker.drain()
    fake.calls.clear()
    paste_and_read(api, services)
    assert "Earlier stored text." in all_text(fake.calls[1])


def test_keyed_mailbox_round_trips_in_settings(api):
    settings = api.get("/api/settings").json()
    assert api.put("/api/settings", json={**settings, "method": "keyed_mailbox"}).json()["method"] == "keyed_mailbox"
    assert api.get("/api/settings").json()["method"] == "keyed_mailbox"


def test_an_imported_mail_later_in_another_time_zone_is_left_out(services):
    write_mailbox(services, entry("2026-12-05T08:30+00:00", "later in UTC"))
    current = mail(9, datetime(2026, 12, 5, 9, 0, tzinfo=timezone(timedelta(hours=1))))  # 08:00 UTC
    assert services.reader.mailbox(current) == []
