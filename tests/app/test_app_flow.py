"""A mail's way through the app: pasted, triaged, read, reviewed, approved into the desk's memory."""

from __future__ import annotations

import json

import pytest
from appkit import PASTED, FakeClient, eml, text_of, use
from fastapi.testclient import TestClient

from sub_qperator.app.container import Services
from sub_qperator.app.schemas import UsageOut
from sub_qperator.app.services import health as health_module
from sub_qperator.app.services.reading import readable
from sub_qperator.engine.client import KEY_REFUSED, RATE_LIMITED, TIMED_OUT, http_error
from sub_qperator.engine.shape import NO_ORDER, SCHEMA_MISMATCH


def paste(api: TestClient, text: str = PASTED) -> int:
    answer = api.post("/api/mails", json={"text": text})
    assert answer.status_code == 200, answer.text
    return answer.json()["order_id"]


def field(detail: dict, key: str) -> dict:
    return next(f for f in detail["fields"] if f["key"] == key)


def test_a_pasted_mail_reaches_review_with_typed_fields_flags_and_quote_spans(api: TestClient, services: Services):
    order_id = paste(api)
    assert api.get(f"/api/orders/{order_id}").json()["started_at"] is None
    assert services.worker.drain() == 2  # queued without triage, then the reading

    detail = api.get(f"/api/orders/{order_id}").json()
    assert detail["status"] == "review" and detail["started_at"] is not None
    assert api.get(f"/api/mails/{detail['mail']['id']}/raw").status_code == 200
    assert detail["triage"] is None  # pasted by an operator: an order by intent, not triaged
    assert field(detail, "load_date")["value"] == "2026-12-08"
    assert field(detail, "gross_weight_kg")["value"] == 24000
    assert field(detail, "loading_meters")["value"] == 13.6
    assert field(detail, "load_time")["value"] == "08:00"

    start, end = field(detail, "load_date")["quote_span"]
    assert detail["mail"]["text"][start:end] == "08.12.2026"
    assert [f["code"] for f in field(detail, "equipment_type")["flags"]] == ["no_evidence"]
    assert field(detail, "customer_code")["master"]["name"] == "Acme Steel NV"
    assert detail["customer_name"] == "Acme Steel NV"
    assert field(detail, "equipment_type")["habit"][0] == {"value": "COIL TRAILER", "count": 9}
    assert set(detail["evidence"]) == {"ON-1022", "ON-1025"}
    assert detail["usage"]["prompt_tokens"] == 61_000 and detail["usage"]["replayed"] is False

    listed = api.get("/api/orders").json()
    item = listed["items"][0]
    assert (item["flags"], item["filled"], item["total"]) == (1, 19, 21)
    assert item["started_at"] == detail["started_at"]
    assert item["triage_reason"] is None
    assert listed["counts"]["review"] == 1
    assert api.get("/api/orders", params={"q": "acme steel"}).json()["total"] == 1
    assert api.get("/api/orders", params={"q": "nobody"}).json()["total"] == 0


def test_a_draft_with_a_bad_date_is_refused_with_the_field_path(api: TestClient, services: Services):
    order_id = paste(api)
    services.worker.drain()
    refused = api.patch(f"/api/orders/{order_id}/draft", json={"values": {"load_date": "2026-13-45"}})
    assert refused.status_code == 422
    assert refused.json()["detail"][0]["loc"] == ["body", "values", "load_date"]

    saved = api.patch(f"/api/orders/{order_id}/draft", json={"values": {"package_count": 14}})
    assert saved.status_code == 200
    count = next(f for f in saved.json()["fields"] if f["key"] == "package_count")
    assert (count["value"], count["model_value"], count["edited"]) == (14, 12, True)
    assert field(api.get(f"/api/orders/{order_id}").json(), "package_count")["value"] == 14


def test_approve_renders_delivers_and_remembers_only_what_changed(api: TestClient, services: Services):
    order_id = paste(api)
    services.worker.drain()
    approved = api.post(f"/api/orders/{order_id}/approve",
                        json={"values": {"gross_weight_kg": 23500, "unload_reference": "MIL-77"}})
    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["order_no"] == "CD-1001"
    assert body["memory"] == {"row_added": True, "corrections": 2}
    assert all(o["error"] is None for o in body["outputs"]), body["outputs"]
    assert [d["connector"] for d in body["deliveries"]] == ["outbox"] and body["deliveries"][0]["ok"]

    rows = services.reader.memory.repo.rows()
    assert [(r.order_no, r.values["gross_weight_kg"]) for r in rows] == [("CD-1001", 23500)]
    changed = {(c.field, c.model_value, c.human_value) for c in services.reader.memory.repo.corrections()}
    assert changed == {("gross_weight_kg", "24000", "23500"), ("unload_reference", "", "MIL-77")}

    download = api.get(f"/api/orders/{order_id}/outputs/json")
    assert download.status_code == 200
    assert "CD-1001" in download.text and "attachment" in download.headers["content-disposition"]
    assert api.get(f"/api/orders/{order_id}").json()["status"] == "approved"
    assert api.post(f"/api/orders/{order_id}/approve", json={"values": {}}).status_code == 409


def test_approve_refuses_an_empty_mandatory_field_and_an_unknown_code(api: TestClient, services: Services):
    order_id = paste(api)
    services.worker.drain()
    refused = api.post(f"/api/orders/{order_id}/approve",
                       json={"values": {"customer_reference": "", "load_site_code": "NOPE"}})
    assert refused.status_code == 422
    assert {(e["loc"][-1], e["type"]) for e in refused.json()["detail"]} == {
        ("customer_reference", "required_empty"), ("load_site_code", "unknown_code")}
    count = api.post(f"/api/orders/{order_id}/approve", json={"values": {"package_count": 1000}}).json()["detail"]
    assert [(e["type"], e["msg"]) for e in count] == [("out_of_range", "1000 is outside 1 to 999.")]  # the engine's


def test_the_next_request_carries_the_approved_row_and_correction_after_the_cached_prefix(
        api: TestClient, services: Services, fake: FakeClient):
    use(api, "pointer")  # one request per mail, the whole desk as its cached prefix
    order_id = paste(api)
    services.worker.drain()
    api.post(f"/api/orders/{order_id}/approve", json={"values": {"gross_weight_kg": 23500}})
    api.post("/api/mails", files={"file": ("next.eml", eml("Order BF-9001", "Please load at Venlo tomorrow.",
                                                           message_id="<bf-9001@boltfoods.example>"))})
    services.worker.drain()

    first, second = fake.calls
    assert second.cache_key == first.cache_key
    assert text_of(second.messages[1]) == text_of(first.messages[1])
    assert "CD-1001" not in text_of(second.messages[1])
    moving = text_of(second.messages[2])
    assert "CD-1001" in moving and "Operator corrections" in moving and "gross_weight_kg" in moving
    assert "Order BF-9001" in text_of(second.messages[-1])


def test_run_again_sends_the_note_and_the_previous_reading(api: TestClient, services: Services, fake: FakeClient):
    order_id = paste(api)
    services.worker.drain()
    queued = api.post(f"/api/orders/{order_id}/rerun", json={"note": "The weight is 23.5 t."})
    assert queued.json() == {"id": order_id, "status": "queued"}
    services.worker.drain()

    last = text_of(fake.calls[-1].messages[-1])
    assert "Your previous reading" in last and "The weight is 23.5 t." in last
    detail = api.get(f"/api/orders/{order_id}").json()
    assert (detail["status"], detail["rerun_note"]) == ("review", "The weight is 23.5 t.")


def test_run_again_after_a_failed_reading_still_sends_the_note(api: TestClient, services: Services,
                                                              fake: FakeClient):
    fake.error = "HTTP 500: overloaded"
    order_id = paste(api)
    services.worker.drain()
    fake.error = None
    api.post(f"/api/orders/{order_id}/rerun", json={"note": "The weight is 23.5 t."})
    services.worker.drain()

    last = text_of(fake.calls[-1].messages[-1])
    assert "## The operator's note on this mail\nThe weight is 23.5 t." in last and "Your previous reading" not in last
    assert api.get(f"/api/orders/{order_id}").json()["status"] == "review"


def test_a_failed_reading_is_failed_with_a_readable_reason(api: TestClient, services: Services, fake: FakeClient):
    fake.error = "HTTP 401: invalid key"
    order_id = paste(api)
    services.worker.drain()
    detail = api.get(f"/api/orders/{order_id}").json()
    assert (detail["status"], detail["status_reason"]) == ("failed", "SubQ refused the API key.")
    usage = api.get("/api/usage").json()
    assert (usage["calls"], usage["failed_calls"]) == (2, 2)  # keyed_rules: the first reading and the order's


def test_an_empty_answer_is_asked_again_once_and_recorded_as_one_reading(api: TestClient, services: Services,
                                                                       fake: FakeClient):
    use(api, "pointer")  # one reading per mail
    fake.content = json.dumps({"summary": "A newsletter.", "orders": []})
    order_id = paste(api)
    services.worker.drain()
    assert len(fake.calls) == 2
    detail = api.get(f"/api/orders/{order_id}").json()
    assert (detail["status"], detail["status_reason"]) == ("failed", "Savant found no order to book in this mail.")
    assert detail["usage"]["attempts"] == 2 and detail["usage"]["prompt_tokens"] == 122_000
    assert api.get("/api/usage").json()["calls"] == 1


def test_a_mail_is_stored_once(api: TestClient):
    raw = eml()
    first = api.post("/api/mails", files={"file": ("order.eml", raw)}).json()
    again = api.post("/api/mails", files={"file": ("copy.eml", raw)}).json()
    assert again == {**first, "duplicate": True}
    resent = api.post("/api/mails", files={"file": ("resent.eml", eml(subject="Fwd"))}).json()
    assert resent["duplicate"] and resent["order_id"] == first["order_id"]  # same Message-ID


def test_an_attachment_can_be_downloaded_and_the_raw_mail_too(api: TestClient):
    pdf = b"%PDF-1.4 a made-up order"
    created = api.post("/api/mails", files={"file": ("order.eml", eml(attachments=(("TO-1.pdf", "application/pdf", pdf),)))})
    mail_id = created.json()["mail_id"]
    attachment = api.get(f"/api/mails/{mail_id}/attachments/0")
    assert attachment.content == pdf and attachment.headers["content-type"] == "application/pdf"
    assert "inline" in attachment.headers["content-disposition"]
    assert b"Subject: Transport order" in api.get(f"/api/mails/{mail_id}/raw").content
    assert api.get(f"/api/mails/{mail_id}/attachments/5").status_code == 404


def test_crash_recovery_queues_what_was_running(api: TestClient, services: Services):
    order_id = paste(api)
    services.triage.triage(order_id)
    assert services.reader.claim() is not None
    assert services.worker.recover() == 1
    assert api.get(f"/api/orders/{order_id}").json()["status"] == "queued"


def test_health_and_usage(api: TestClient, services: Services):
    health = api.get("/api/health").json()
    assert (health["llm"], health["model"], health["triage"]) == ("live", "fake-savant", True)
    assert health["desk"]["rows"] == 30 and health["desk"]["est_tokens"] > 2000
    blocks = health["desk"]["blocks"]
    assert blocks["history"] > blocks["directories"] > 0 and blocks["fields"] > 0 and blocks["instructions"] > 0
    assert (blocks["recent"], blocks["corrections"]) == (0, 0) and blocks["mail"] > 0
    empty_mail = blocks["mail"]
    order_id = paste(api)
    services.worker.drain()
    api.post(f"/api/orders/{order_id}/approve", json={"values": {"gross_weight_kg": 23500}})
    blocks = api.get("/api/health").json()["desk"]["blocks"]
    assert blocks["recent"] > 0 and blocks["corrections"] > 0 and blocks["mail"] > empty_mail
    assert blocks["focus"] > blocks["recent"]  # the sender's own orders and the best matches, up to 250 rows
    usage = api.get("/api/usage").json()
    assert (usage["calls"], usage["triage_calls"], usage["replayed_calls"]) == (2, 0, 0)  # keyed_rules: two calls
    assert usage["cached_share"] == round(58_000 / 61_000, 4)
    assert api.get("/api/results").json() == {}


def test_health_measures_the_desk_again_only_after_a_change(api: TestClient, services: Services, monkeypatch):
    built: list[int] = []
    real = health_module.build_messages
    monkeypatch.setattr(health_module, "build_messages", lambda *a, **k: built.append(1) or real(*a, **k))
    first = api.get("/api/health").json()["desk"]
    assert api.get("/api/health").json()["desk"] == first and len(built) == 1
    order_id = paste(api)
    services.worker.drain()
    assert api.get("/api/health").json()["desk"]["blocks"]["mail"] > first["blocks"]["mail"] and len(built) == 2
    api.post(f"/api/orders/{order_id}/approve", json={"values": {"gross_weight_kg": 23500}})
    assert api.get("/api/health").json()["desk"]["recent"] == 1 and len(built) == 3


def test_output_preview_renders_for_one_order(api: TestClient, services: Services):
    order_id = paste(api)
    services.worker.drain()
    preview = api.post("/api/outputs/preview", json={"output": "json", "order_id": order_id})
    assert preview.status_code == 200
    assert json.loads(preview.json()["text"])  # the draft renders before approval

    unsaved = {"output": "tms-xml", "order_id": order_id, "template": "<order>{{ order_no }}</order>"}
    assert api.post("/api/outputs/preview", json=unsaved).json()["text"] == f"<order>CD-DRAFT-{order_id}</order>"
    broken = api.post("/api/outputs/preview", json={**unsaved, "template": "<a>\n{% for %}\n"})
    assert broken.status_code == 422
    assert broken.json()["detail"]["line"] == 2 and broken.json()["detail"]["message"]
    assert api.post("/api/outputs/preview", json={**unsaved, "output": "nope"}).status_code == 404


@pytest.mark.parametrize(("error", "reason"), [
    (f"{http_error(401)}: invalid key", "SubQ refused the API key."),
    (f"{KEY_REFUSED}: no", "SubQ refused the API key."),
    (f"{RATE_LIMITED}: busy", "SubQ kept refusing the call as over its limits; run it again later."),
    (f"{TIMED_OUT}: read", "Savant did not answer in time; run it again."),
    (f"{SCHEMA_MISMATCH}: 1 error", "Savant's answer did not fit the order's fields."),
    (NO_ORDER, "Savant found no order to book in this mail."),
    ("something else", "something else"),
])
def test_an_engine_error_reads_as_its_reason(error: str, reason: str):
    assert readable(error) == reason


def test_the_usage_says_how_many_past_orders_the_request_read(api: TestClient, services: Services):
    order_id = paste(api)
    services.worker.drain()
    usage = api.get(f"/api/orders/{order_id}").json()["usage"]
    assert usage["history_rows"] == api.get("/api/health").json()["desk"]["rows"] == 30


def test_usage_without_history_rows_defaults_to_none_read():
    usage = UsageOut(prompt_tokens=1, cached_tokens=0, completion_tokens=1, reasoning_tokens=0, latency_ms=1,
                     latency_s=0.0, cost_usd=0.0, attempts=1, model=None, effort=None, cache_key=None, replayed=False,
                     shared_by=1)
    assert usage.history_rows == 0
