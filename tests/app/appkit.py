"""Helpers for the app tests: a made-up order mail, Savant's canned answer to it, and fake model clients."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from sub_qperator.engine.client import RawAnswer
from sub_qperator.engine.triage import Triage
from sub_qperator.types import Mail, Profile

TABLES = Path(__file__).parent / "fixtures" / "tables"
SNAPSHOT = Path(__file__).resolve().parents[2] / "web" / "src" / "api" / "openapi.json"

ORDER_BODY = """Hello desk,

Please book one truck for our order PO 4500012345.
Loading at our Genk plant on 08.12.2026 from 08:00.
Delivery to the Milan hub on 10.12.2026.
24.000 kg steel coils, 12 coils.

Kind regards,
Jan Peeters
Acme Steel NV"""

PASTED = f"From: Jan Peeters <jan.peeters@acme.example>\nSubject: Transport order PO 4500012345\n\n{ORDER_BODY}"

PLAN = """From: Jan Peeters <jan.peeters@acme.example>
Subject: Plan week 50, PO 4500012345

Hello desk, please book these trucks for PO 4500012345, each 24.000 kg steel coils, 12 coils.
Load 1: our Genk plant on 08.12.2026 from 08:00, to the Milan hub on 10.12.2026.
Load 2: our Genk plant on 09.12.2026 from 08:00, to the Milan hub on 11.12.2026.
Load 3: our Genk plant on 10.12.2026 from 08:00, to the Milan hub on 14.12.2026.
"""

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


def order(profile: Profile, load: int = 1, **overrides: dict[str, Any]) -> dict[str, Any]:
    """One order of Savant's answer, every field filled and one flagged: load 1 is ``ORDER_BODY``'s, 2 and 3 the plan's."""
    load_day, unload_day = {1: ("08", "10"), 2: ("09", "11"), 3: ("10", "14")}[load]
    fields = {
        "customer_code": said("ACME01", "directory", "acme.example"),
        "invoice_party_code": said("ACME01", "history", past=["ON-1025", "ON-1022"]),
        "customer_reference": said("4500012345", "mail", "PO 4500012345"),
        "office_code": said("GNK", "history", past=["ON-1025"]),
        "department_code": said("ROAD", "history", past=["ON-1025"]),
        "load_indicator": said("FTL", "history", past=["ON-1025"]),
        "equipment_type": said("COIL TRAILER", "history", note="the usual trailer"),
        "load_site_code": said("S001", "directory", "Genk plant"),
        "load_date": said(f"2026-12-{load_day}", "mail", f"{load_day}.12.2026"),
        "load_time": said("08:00", "mail", "08:00"),
        "load_reference": said("4500012345", "history", past=["ON-1025"]),
        "unload_site_code": said("S004", "directory", "Milan hub"),
        "unload_date": said(f"2026-12-{unload_day}", "mail", f"{unload_day}.12.2026"),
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
    return {**fields, **overrides, "label": f"Load {load}: Genk to Milan, {load_day} Dec"}


def answer(profile: Profile, *orders: dict[str, Any]) -> dict[str, Any]:
    """Savant's whole answer: the mail's sentence and its orders (the first load by default)."""
    return {"summary": "Steel coils from Acme's Genk plant to the Milan hub.", "orders": list(orders) or [order(profile)]}


def loads(profile: Profile, n: int) -> str:
    """An answer of the plan's first ``n`` loads, as the client returns it."""
    return json.dumps(answer(profile, *(order(profile, k) for k in range(1, n + 1))))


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
                 max_tokens: int, cache_key: str | None) -> RawAnswer:
        self.calls.append(Call(messages, cache_key, effort))
        if self.error:
            return RawAnswer(latency_ms=5, model=self.model, error=self.error)
        return RawAnswer(content=self.content, reasoning="thought it through", finish_reason="stop",
                         usage=dict(USAGE), latency_ms=1234, model=self.model)


def fake_client(profile: Profile) -> FakeClient:
    return FakeClient(content=loads(profile, 1))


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


def bench_run(folder: Path, profile: Profile, *, old: bool = False) -> tuple[Path, Path]:
    """A benchmark run (one answered mail) and its mails folder; ``old`` writes the one-order engine's record."""
    mails, run = folder / "mails", folder / "runs" / "full-dev-csv-low-r1-p1"
    mails.mkdir()
    run.mkdir(parents=True)
    (mails / "dev-001.eml").write_bytes(eml())
    (mails / "dev-002.eml").write_bytes(eml(subject="Unanswered", message_id="<other@acme.example>"))
    raw = answer(profile)
    if old:  # one order's fields and the sentence, at the top of the answer
        raw = {**{k: v for k, v in raw["orders"][0].items() if k != "label"}, "summary": raw["summary"]}
    body = {"raw": json.dumps(raw), "reasoning": "read the desk", "request": {"model": "subq-savant-1.4"}, "error": None,
            "usage": {**USAGE, "latency_ms": 41_000, "attempts": 1, "finish_reason": "stop", "cost_usd": 0.0071}}
    record = {"mail_id": "dev-001", "extraction" if old else "reading": body}
    (run / "dev-001.json").write_text(json.dumps(record), encoding="utf-8")
    return run, mails


def export_problems(folder: Path) -> list[str]:
    """What a static export gets wrong: a listed file missing, or a JSON page that is not what its route answers."""
    spec = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    routes = [(re.compile("^" + "[^/]+".join(map(re.escape, re.split(r"\{[^}]+\}", path))) + "$"), ops["get"])
              for path, ops in spec["paths"].items() if "get" in ops]
    problems = []
    for api_path, file in json.loads((folder / "index.json").read_text(encoding="utf-8")).items():
        content = next(op for pattern, op in routes if pattern.match(api_path))["responses"]["200"]["content"]
        if not (folder / file).is_file():
            problems.append(f"{api_path}: {file} is missing")
        elif "application/json" in content:
            schema = {**content["application/json"]["schema"], "components": spec["components"]}
            data = json.loads((folder / file).read_text(encoding="utf-8"))
            problems += [f"{api_path} {e.json_path}: {e.message}" for e in Draft202012Validator(schema).iter_errors(data)]
    return problems


def use(api: Any, method: str) -> None:
    """Read with ``method`` from now on (the default is keyed_rules: the mail alone, then the order)."""
    settings = api.get("/api/settings").json()
    assert api.put("/api/settings", json={**settings, "method": method}).status_code == 200


def text_of(message: dict[str, Any]) -> str:
    content = message["content"]
    return content if isinstance(content, str) else next(p["text"] for p in content if p.get("type") == "text")
