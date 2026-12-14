"""The three reading methods: one request (pointer), or a mail-only first reading that keys the second."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import pytest
from appkit import PASTED, FakeClient, loads, text_of, use
from fastapi.testclient import TestClient

from sub_qperator.app.container import Services
from sub_qperator.app.services import reading as reading_module
from sub_qperator.engine.client import RawAnswer
from sub_qperator.engine.pointer import SELECTION
from sub_qperator.types import Desk, Profile

LANE = [f"ON-{n}" for n in range(1028, 1000, -3)]  # ACME01's S001 to S004 orders, newest first


@dataclass
class ScriptedClient(FakeClient):
    """Answers each call with the next of ``script``; the last one stays."""

    script: list[str] = field(default_factory=list)

    def complete(self, messages: list[dict[str, Any]], **kw: Any) -> RawAnswer:
        if self.script:  # the last answer stays
            self.content = self.script.pop(0)
        return super().complete(messages, **kw)


@pytest.fixture
def desks(monkeypatch: pytest.MonkeyPatch) -> list[Desk]:
    """The desk each request was built from."""
    seen: list[Desk] = []
    real = reading_module.read

    def spy(profile, desk, *args, **kw):
        seen.append(desk)
        return real(profile, desk, *args, **kw)

    monkeypatch.setattr(reading_module, "read", spy)
    return seen


def paste_and_read(api: TestClient, services: Services) -> int:
    order_id = api.post("/api/mails", json={"text": PASTED}).json()["order_id"]
    services.worker.drain()
    return order_id


def read_again(api: TestClient, services: Services, order_id: int) -> None:
    mail_id = api.get(f"/api/orders/{order_id}").json()["mail"]["id"]
    services.reader.read_mail(services.reader.mails.get(mail_id).mail, {})


def all_text(call) -> str:
    return "\n".join(text_of(m) for m in call.messages)


@pytest.mark.parametrize(("method", "calls"), [("pointer", 1), ("keyed_pointer", 2), ("keyed", 2)])
def test_requests_per_method_and_both_in_the_ledger(api, services, fake, method, calls):
    use(api, method)
    order_id = paste_and_read(api, services)
    assert len(fake.calls) == calls
    runs = [r for r in services.reader.runs.all() if r.order_id == order_id]
    assert len(runs) == calls and all(r.purpose == "read" and r.ok for r in runs)
    assert api.get(f"/api/orders/{order_id}").json()["status"] == "review"


@pytest.mark.parametrize("method", ["keyed_pointer", "keyed"])
def test_the_first_request_holds_no_past_orders(api, services, fake, desks, method):
    use(api, method)
    paste_and_read(api, services)
    first = fake.calls[0]
    assert desks[0].history == [] and desks[0].pointer == []
    assert "No past orders are given for this mail." in text_of(first.messages[1])
    assert "ON-10" not in all_text(first)
    assert len(first.messages) == 3  # no moving block: no pointer
    assert first.cache_key != fake.calls[1].cache_key


def test_keyed_pointer_points_at_the_lane_over_the_whole_desk(api, services, fake, desks):
    use(api, "pointer")
    order_id = paste_and_read(api, services)
    use(api, "keyed_pointer")
    read_again(api, services, order_id)
    pointer_call, keyed_call = fake.calls[0], fake.calls[2]

    second = desks[-1]
    assert [r["order_no"] for r in second.pointer][: len(LANE)] == LANE
    assert len(second.history) == 30 and [r["code"] for r in second.sender_records] == ["ACME01"]
    assert keyed_call.messages[1] == pointer_call.messages[1]  # the same stable block as pointer
    moving = text_of(keyed_call.messages[2])
    own = moving.split("## The sender's newest orders (10), newest first\n", 1)[1]
    assert own.splitlines()[1].startswith(LANE[0] + ",")


def test_keyed_pointer_cuts_the_pointer_at_focus_rows(api, services, desks):
    settings = api.get("/api/settings").json()
    api.put("/api/settings", json={**settings, "method": "keyed_pointer", "focus_rows": 4})
    paste_and_read(api, services)
    assert [r["order_no"] for r in desks[-1].pointer] == LANE[:4]


def test_keyed_reads_only_the_fitted_lane_rows(api, services, fake, desks, monkeypatch):
    offered: list[list[str]] = []
    real = reading_module.fit_history

    def spy(profile, desk, rows, mail, **kw):
        offered.append([r["order_no"] for r in rows])
        return real(profile, desk, rows, mail, **kw)

    monkeypatch.setattr(reading_module, "fit_history", spy)
    use(api, "keyed")
    paste_and_read(api, services)
    assert offered[0][: len(LANE)] == LANE
    second = desks[-1]
    assert second.history_scope == SELECTION and second.pointer == []
    assert [r["order_no"] for r in second.history][: len(LANE)] == LANE
    assert f"## History: orders, {SELECTION}" in text_of(fake.calls[1].messages[1])


def test_keyed_rules_is_the_default_and_pointer_is_unchanged_when_chosen(api, services, fake, desks):
    assert api.get("/api/settings").json()["method"] == "keyed_rules"
    order_id = paste_and_read(api, services)
    first, second = fake.calls  # the mail alone, then the order with the lane's past orders
    assert desks[0].history == [] and "No past orders are given for this mail." in text_of(first.messages[1])
    assert desks[1].history_scope == SELECTION and first.cache_key != second.cache_key

    use(api, "pointer")
    read_again(api, services, order_id)
    pointer = fake.calls[2]
    assert len(fake.calls) == 3  # pointer: one request
    profile = services.reader.setup.profile()
    assert pointer.messages[1]["content"] == services.reader.desk.stable(profile, "csv")
    assert "## Other past orders like this mail" in text_of(pointer.messages[2])


@pytest.mark.parametrize("method", ["keyed_pointer", "keyed"])
def test_a_first_reading_with_no_orders_still_keys_on_the_mails_words(api, services, profile: Profile, desks,
                                                                     method):
    empty = json.dumps({"summary": "Nothing to book.", "orders": []})
    scripted = ScriptedClient(content=loads(profile, 1), script=[empty, empty, loads(profile, 1)])
    services.reader.client = scripted
    use(api, method)
    order_id = paste_and_read(api, services)
    assert len(scripted.calls) == 3  # the first request asked twice, then the second
    assert len([r for r in services.reader.runs.all() if r.order_id == order_id]) == 2
    second = desks[-1]
    rows = second.pointer if method == "keyed_pointer" else second.history
    assert rows  # keyed on the mail's words alone


@pytest.mark.parametrize("method", ["keyed_pointer", "keyed"])
def test_a_rerun_note_goes_to_the_second_request_only(api, services, fake, method):
    use(api, method)
    order_id = paste_and_read(api, services)
    api.post(f"/api/orders/{order_id}/rerun", json={"note": "The weight is 23.5 t."})
    services.worker.drain()
    first, second = fake.calls[-2:]
    assert "The weight is 23.5 t." not in all_text(first) and "Your previous reading" not in all_text(first)
    assert "The weight is 23.5 t." in text_of(second.messages[-1])
    assert "Your previous reading" in text_of(second.messages[-1])


def test_the_method_round_trips_and_an_unknown_one_is_refused(api):
    settings = api.get("/api/settings").json()
    assert settings["method"] == "keyed_rules"
    for method in ("keyed_pointer", "keyed", "pointer", "keyed_mailbox", "keyed_rules"):
        assert api.put("/api/settings", json={**settings, "method": method}).json()["method"] == method
        assert api.get("/api/settings").json()["method"] == method
    refused = api.put("/api/settings", json={**settings, "method": "vector"})
    assert refused.status_code == 422 and refused.json()["detail"][0]["loc"] == ["body", "method"]
