from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest

from sub_qperator.engine import triage as triage_module
from sub_qperator.engine.triage import SnapClassifier
from sub_qperator.types import Mail

MAIL = Mail(id="m1", sender="a@b.c", subject="Transport", received_at=datetime(2026, 12, 1, tzinfo=UTC),
            body="Please load 24 t at Genk.")
ANSWER = {"answers": {"kind": {"choice": "transport_order", "confidence": 0.9,
                               "probabilities": {"transport_order": 0.9, "other": 0.1}}}}


@pytest.fixture
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    waits: list[float] = []
    monkeypatch.setattr(triage_module.time, "sleep", waits.append)
    return waits


def _snap(*responses: httpx.Response) -> tuple[SnapClassifier, list[httpx.Request]]:
    queue, seen = list(responses), []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return queue.pop(0)

    snap = SnapClassifier(api_key="k", base_url="http://subq.test/v1/")
    snap._http = httpx.Client(transport=httpx.MockTransport(handler))
    return snap, seen


def test_snap_is_asked_again_after_a_server_error(sleeps: list[float]) -> None:
    snap, seen = _snap(httpx.Response(503), httpx.Response(200, json=ANSWER))
    result = snap.classify(MAIL)
    assert (result.decision, result.category) == ("order", "transport_order")
    assert [str(r.url) for r in seen] == ["http://subq.test/v1/systemone"] * 2
    assert len(sleeps) == 1


def test_a_snap_that_keeps_failing_means_the_mail_is_read(sleeps: list[float]) -> None:
    snap, seen = _snap(*(httpx.Response(429) for _ in range(4)))
    result = snap.classify(MAIL)
    assert (result.decision, result.category, result.model) == ("order", "unknown", "subq-snap-1.3")
    assert result.reason == "Triage failed (HTTPStatusError), so the mail is read."
    assert len(seen) == 4 and len(sleeps) == 3


def test_an_answer_without_a_choice_means_the_mail_is_read(sleeps: list[float]) -> None:
    snap, _ = _snap(httpx.Response(200, json={"answers": {"kind": {}}}))
    result = snap.classify(MAIL)
    assert (result.decision, result.reason) == ("order", "Triage failed (KeyError), so the mail is read.")
