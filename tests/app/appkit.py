"""Helpers for the app tests: a made-up order mail, Savant's canned answer to it, and fake model clients."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from contextdesk.engine.client import RawAnswer
from contextdesk.engine.triage import Triage
from contextdesk.types import Mail, Profile

TABLES = Path(__file__).parent / "fixtures" / "tables"

ORDER_BODY = """Hello desk,

Please book one truck for our order PO 4500012345.
Loading at our Genk plant on 08.12.2026 from 08:00.
Delivery to the Milan hub on 10.12.2026.
24.000 kg steel coils, 12 coils.

Kind regards,
Jan Peeters
Acme Steel NV"""

PASTED = f"From: Jan Peeters <jan.peeters@acme.example>\nSubject: Transport order PO 4500012345\n\n{ORDER_BODY}"

USAGE = {"prompt_tokens": 61_000, "cached_tokens": 58_000, "completion_tokens": 900, "reasoning_tokens": 400}


def eml(subject: str = "Transport order PO 4500012345", body: str = ORDER_BODY, *,
        sender: str = "Jan Peeters <jan.peeters@acme.example>", message_id: str = "<po-4500012345@acme.example>",
        attachments: tuple[tuple[str, str, bytes], ...] = ()) -> bytes:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = "orders@desk.example"
    msg["Subject"] = subject
    msg["Date"] = "Mon, 07 Dec 2026 09:14:00 +0100"
    msg["Message-ID"] = message_id
    msg.set_content(body)
    for filename, content_type, data in attachments:
        maintype, subtype = content_type.split("/")
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)
    return msg.as_bytes()


def said(value: str = "", source: str = "empty", quote: str = "", past: list[str] | None = None,
         note: str = "") -> dict[str, Any]:
    return {"value": value, "source": source, "quote": quote, "past_orders": past or [], "note": note}


def answer(profile: Profile, **overrides: dict[str, Any]) -> dict[str, Any]:
    """Savant's answer to ``ORDER_BODY``: every field of the road-freight profile, one of them flagged."""
    fields = {
        "customer_code": said("ACME01", "directory", "acme.example"),
        "invoice_party_code": said("ACME01", "history", past=["ON-1025", "ON-1022"]),
        "customer_reference": said("4500012345", "mail", "PO 4500012345"),
        "office_code": said("GNK", "history", past=["ON-1025"]),
        "department_code": said("ROAD", "history", past=["ON-1025"]),
        "load_indicator": said("FTL", "history", past=["ON-1025"]),
        "equipment_type": said("COIL TRAILER", "history", note="the usual trailer"),
        "load_site_code": said("S001", "directory", "Genk plant"),
        "load_date": said("2026-12-08", "mail", "08.12.2026"),
        "load_time": said("08:00", "mail", "08:00"),
        "load_reference": said("4500012345", "history", past=["ON-1025"]),
        "unload_site_code": said("S004", "directory", "Milan hub"),
        "unload_date": said("2026-12-10", "mail", "10.12.2026"),
        "unload_time": said(note="the mail gives no time"),
        "unload_reference": said(),
        "goods_description": said("STEEL COILS", "history", past=["ON-1025"]),
        "product_group": said("STEEL", "history", past=["ON-1025"]),
        "package_type": said("COIL", "mail", "12 coils"),
        "package_count": said("12", "mail", "12 coils"),
        "gross_weight_kg": said("24000", "mail", "24.000 kg"),
        "loading_meters": said("13.6", "history", past=["ON-1025"]),
    }
    assert set(fields) == set(profile.keys)
    return {**fields, **overrides, "summary": "Steel coils from Acme's Genk plant to the Milan hub."}


@dataclass
class Call:
    messages: list[dict[str, Any]]
    cache_key: str | None
    effort: str


@dataclass
class FakeClient:
    """An ``LLMClient`` that records each request and answers with ``content`` (or ``error``)."""

    content: str = ""
    error: str | None = None
    model: str = "fake-savant"
    calls: list[Call] = field(default_factory=list)

    def complete(self, messages: list[dict[str, Any]], *, response_format: dict[str, Any] | None, effort: str,
                 max_tokens: int, cache_key: str | None, metadata: dict[str, str] | None = None) -> RawAnswer:
        self.calls.append(Call(messages, cache_key, effort))
        if self.error:
            return RawAnswer(None, None, None, {}, 5, 1, self.model, error=self.error)
        return RawAnswer(self.content, "thought it through", "stop", dict(USAGE), 1234, 1, self.model)


def fake_client(profile: Profile, **overrides: dict[str, Any]) -> FakeClient:
    return FakeClient(content=json.dumps(answer(profile, **overrides)))


@dataclass
class FakeClassifier:
    """Says not_order for a subject with 'newsletter' in it; raises when ``fail``."""

    fail: bool = False
    model: str = "fake-snap"
    seen: list[str] = field(default_factory=list)

    def classify(self, mail: Mail) -> Triage:
        self.seen.append(mail.subject)
        if self.fail:
            raise ConnectionError("snap is down")
        if "newsletter" in mail.subject.lower():
            return Triage(decision="not_order", category="newsletter_or_marketing", confidence=0.97,
                          order_probability=0.01, reason="A newsletter.", model=self.model, latency_ms=900)
        return Triage(decision="order", category="transport_order", confidence=0.95, order_probability=0.95,
                      reason="Asks the forwarder to transport goods.", model=self.model, latency_ms=800)


def bench_run(folder: Path, profile: Profile) -> tuple[Path, Path]:
    """A benchmark run folder holding one answered mail, and the mails folder it was run on (one unanswered)."""
    mails, run = folder / "mails", folder / "runs" / "full-dev-csv-low-r1-p1"
    mails.mkdir()
    run.mkdir(parents=True)
    (mails / "dev-001.eml").write_bytes(eml())
    (mails / "dev-002.eml").write_bytes(eml(subject="Unanswered", message_id="<other@acme.example>"))
    extraction = {"raw": json.dumps(answer(profile)), "reasoning": "read the desk",
                  "usage": {**USAGE, "latency_ms": 41_000, "attempts": 1, "finish_reason": "stop", "cost_usd": 0.0071},
                  "request": {"model": "subq-savant-1.4"}, "error": None}
    (run / "dev-001.json").write_text(json.dumps({"mail_id": "dev-001", "extraction": extraction}), encoding="utf-8")
    return run, mails


def text_of(message: dict[str, Any]) -> str:
    content = message["content"]
    return content if isinstance(content, str) else next(p["text"] for p in content if p.get("type") == "text")
