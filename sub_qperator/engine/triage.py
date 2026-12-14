"""Is this mail an order? A cheap gate before the whole-desk read, on SubQ Snap's Decisions API.

Snap answers a ``choice`` question with a probability per category and bills input tokens only.
Anything uncertain goes on to Savant: dropping a real order costs more than one extra reading.
"""

from __future__ import annotations

import os
import time
from typing import Literal, Protocol

import httpx
from pydantic import BaseModel

from sub_qperator.engine.client import backoff, subq_url
from sub_qperator.types import Mail

CATEGORIES: dict[str, str] = {
    "transport_order": "Asks the forwarder to transport goods: a new order, a booking or a transport order, also when the details are in an attachment.",
    "order_change": "Changes or cancels a transport that was already ordered.",
    "quote_request": "Asks for a price or an offer; nothing is booked yet.",
    "invoice_or_payment": "An invoice, credit note, payment reminder or remittance advice.",
    "status_question": "Asks where a shipment is or when it arrives.",
    "notice": "Tells the desk about a change from some day on: a site's equipment rules or opening, an invoice address, a product's new name, an office or team taking over customers, or a delay or withdrawal of such a change.",
    "newsletter_or_marketing": "A newsletter, advertising, an invitation or an automatic notification.",
    "other": "Anything else: an out-of-office reply, an internal note, spam.",
}
ORDER_CATEGORIES = frozenset({"transport_order", "order_change"})
QUESTION = "What is this email, sent to a freight forwarder's order desk?"
MAX_STATE_CHARS = 60_000
ATTEMPTS = 4


class Triage(BaseModel):
    decision: Literal["order", "not_order"]
    category: str
    confidence: float
    order_probability: float
    reason: str
    model: str
    latency_ms: int = 0


class Classifier(Protocol):
    def classify(self, mail: Mail) -> Triage: ...


def state_of(mail: Mail) -> str:
    names = ", ".join(a.filename for a in mail.attachments) or "none"
    return f"Attachments: {names}\n{mail.text()}"[:MAX_STATE_CHARS]


def failed(exc: Exception, model: str) -> Triage:
    """No answer: the mail is read, since dropping a real order costs more than one extra reading."""
    return Triage(decision="order", category="unknown", confidence=0.0, order_probability=1.0,
                  reason=f"Triage failed ({type(exc).__name__}), so the mail is read.", model=model)


def decide(category: str, confidence: float, probabilities: dict[str, float], model: str, *, min_order_share: float) -> Triage:
    # Only the chance of an order counts: doubt between two kinds of non-order mail is no reason to read.
    order_p = sum(p for c, p in probabilities.items() if c in ORDER_CATEGORIES)
    is_order = category in ORDER_CATEGORIES or order_p >= min_order_share
    reason = CATEGORIES.get(category, category) if not is_order or category in ORDER_CATEGORIES else (
        f"Read anyway: looks like {category.replace('_', ' ')}, but could be an order ({order_p:.0%})."
    )
    return Triage(
        decision="order" if is_order else "not_order",
        category=category,
        confidence=confidence,
        order_probability=order_p,
        reason=reason,
        model=model,
    )


class SnapClassifier:
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str = "subq-snap-1.3",
        min_order_share: float = 0.25,
        timeout_s: float = 30,
    ) -> None:
        self.model = model
        self.min_order_share = min_order_share
        self._url = subq_url(base_url) + "/systemone"
        self._http = httpx.Client(
            timeout=timeout_s, headers={"Authorization": f"Bearer {api_key or os.environ['SUBQ_API_KEY']}"}
        )

    def classify(self, mail: Mail) -> Triage:
        body = {
            "model": self.model,
            "state": state_of(mail),
            "questions": {"kind": {"type": "choice", "instructions": QUESTION, "criteria": CATEGORIES}},
        }
        started = time.monotonic()
        try:
            answer = self._post(body)["answers"]["kind"]
            triage = decide(
                answer["choice"], float(answer.get("confidence", 0.0)), answer.get("probabilities", {}), self.model,
                min_order_share=self.min_order_share,
            )
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            triage = failed(exc, self.model)
        triage.latency_ms = int((time.monotonic() - started) * 1000)
        return triage

    def _post(self, body: dict) -> dict:
        response = self._http.post(self._url, json=body)
        for attempt in range(1, ATTEMPTS):
            if response.status_code != 429 and response.status_code < 500:
                break
            time.sleep(backoff(attempt))
            response = self._http.post(self._url, json=body)
        response.raise_for_status()
        return response.json()
