"""Setup: the profile, the tables, the connectors, the outputs and templates, checked before they are saved."""

from __future__ import annotations

from fastapi.testclient import TestClient

from sub_qperator.app.container import Services


def test_an_invalid_profile_is_refused_with_the_paths_of_its_errors(api: TestClient):
    profile = api.get("/api/profile").json()["profile"]
    profile["fields"][0]["key"] = "Not A Key"
    refused = api.put("/api/profile", json=profile)
    assert refused.status_code == 422
    assert refused.json()["detail"][0]["loc"][:4] == ["body", "fields", 0, "key"]


def test_a_table_file_outside_the_tables_folder_is_refused(api: TestClient):
    profile = api.get("/api/profile").json()["profile"]
    kept = profile["tables"][1]["file"]
    profile["tables"][1]["file"] = "../escape.csv"
    refused = api.put("/api/profile", json=profile)
    assert refused.status_code == 422
    assert refused.json()["detail"][0]["loc"][:4] == ["body", "tables", 1, "file"]
    assert api.get("/api/profile").json()["profile"]["tables"][1]["file"] == kept


def test_changing_the_fields_warns_that_the_cached_prefix_changes(api: TestClient):
    current = api.get("/api/profile").json()
    profile = current["profile"]
    profile["fields"][-1]["hint"] = "How many metres of the trailer the load takes."
    saved = api.put("/api/profile", json=profile).json()
    assert saved["hash"] != current["hash"]
    assert any("cached prefix" in w for w in saved["warnings"])
    assert "How many metres" in api.get("/api/profile.yaml").text


def test_an_uploaded_table_is_listed_with_its_rows_and_tokens(api: TestClient):
    csv = "code,name,email_domain\nACME01,Acme Steel NV,acme.example\nDUNE04,Dune Paper SA,dune.example\n"
    uploaded = api.post("/api/tables", data={"name": "customers"}, files={"file": ("customers.csv", csv.encode())})
    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["table"]["rows"] == 2
    listed = {t["name"]: t for t in api.get("/api/tables").json()}
    assert listed["customers"]["rows"] == 2 and listed["customers"]["est_tokens"] > 0
    assert listed["orders"]["rows"] == 30
    assert api.get("/api/tables/customers/rows", params={"q": "dune"}).json()["rows"] == [
        {"code": "DUNE04", "name": "Dune Paper SA", "email_domain": "dune.example"}]


def test_a_history_without_its_date_column_is_refused(api: TestClient):
    csv = "order_no,customer_code\nON-1,ACME01\n"
    refused = api.post("/api/tables", data={"name": "orders"}, files={"file": ("orders.csv", csv.encode())})
    assert refused.status_code == 422
    assert ["body", "file", "order_date"] in [e["loc"] for e in refused.json()["detail"]]
    assert {t["name"]: t for t in api.get("/api/tables").json()}["orders"]["rows"] == 30


def test_a_history_upload_reports_unreadable_cells_and_a_jsonl_upload_is_converted(api: TestClient):
    line = '{"order_no": "ON-9", "order_date": "2026-11-30", "customer_code": "ACME01", "gross_weight_kg": "heavy"}\n'
    uploaded = api.post("/api/tables", data={"name": "orders"}, files={"file": ("orders.jsonl", line.encode())})
    assert uploaded.status_code == 200, uploaded.text
    assert any("gross_weight_kg 'heavy'" in p for p in uploaded.json()["problems"])
    rows = api.get("/api/tables/orders/rows").json()
    assert rows["total"] == 1 and rows["rows"][0]["order_no"] == "ON-9"


def test_connectors_keep_secrets_out_of_sight(api: TestClient, services: Services):
    imap = {"kind": "imap", "name": "mailbox", "settings": {"host": "imap.example", "password": "oops"},
            "secret_env": {"password": "CD_TEST_IMAP_PASSWORD"}}
    shown = api.put("/api/connectors", json=[imap]).json()[0]
    assert shown["settings"]["password"] == "********" and shown["secrets_set"] == {"password": False}
    again = api.put("/api/connectors", json=[{**imap, "settings": shown["settings"]}])
    assert again.status_code == 200
    assert services.setup.files.connectors()[0].settings["password"] == "oops"
    duplicate = api.put("/api/connectors", json=[imap, imap])
    assert duplicate.status_code == 422 and duplicate.json()["detail"][0]["loc"] == ["body", 1, "name"]


def test_a_connector_test_reports_without_taking_anything(api: TestClient, data_dir):
    tested = api.post("/api/connectors/outbox/test").json()
    assert tested["ok"] and "nothing was delivered" in tested["detail"]
    inbox = data_dir / "inbox"
    inbox.mkdir(exist_ok=True)
    (inbox / "waiting.eml").write_bytes(b"From: a@b.example\nSubject: x\n\nhello")
    polled = api.post("/api/connectors/inbox/test").json()
    assert polled["ok"] and polled["messages"] == 1
    assert (inbox / "waiting.eml").exists()
    assert api.post("/api/connectors/nobody/test").status_code == 404


def test_templates_are_found_by_file_name_the_shipped_ones_too(api: TestClient, data_dir):
    assert not any((data_dir / "templates").iterdir())
    assert "tms-order.xml.j2" in api.get("/api/templates").json()
    shipped = api.get("/api/templates/tms-order.xml.j2").json()["text"]
    assert shipped.lstrip().startswith("<")
    api.put("/api/templates/tms-order.xml.j2", json={"text": "<mine/>"})
    assert api.get("/api/templates/tms-order.xml.j2").json()["text"] == "<mine/>"
    assert api.get("/api/templates/nothing.j2").status_code == 404


def test_templates_are_checked_and_outputs_saved(api: TestClient):
    broken = api.put("/api/templates/mine.txt.j2", json={"text": "line one\n{% if %}\n"})
    assert broken.status_code == 422 and broken.json()["detail"]["line"] == 2
    assert api.put("/api/templates/mine.txt.j2", json={"text": "Order {{ order_no }}"}).status_code == 200
    assert api.put("/api/templates/..%2Fevil", json={"text": "x"}).status_code in (404, 422)

    outputs = api.get("/api/outputs").json()
    custom = {"name": "mine", "kind": "jinja", "template": "mine.txt.j2", "filename": "{order_no}.txt"}
    saved = api.put("/api/outputs", json=[*outputs, custom])
    assert saved.status_code == 200 and saved.json()[-1]["name"] == "mine"
    duplicate = api.put("/api/outputs", json=[custom, custom])
    assert duplicate.status_code == 422 and duplicate.json()["detail"][0]["loc"] == ["body", 1, "name"]


def test_settings_round_trip(api: TestClient):
    settings = api.get("/api/settings").json()
    assert settings == {"effort": "low", "history_format": "csv", "budget_cap_usd": 5.0, "reply_on_approve": False,
                        "poll_seconds": 30, "triage_enabled": True, "focus_rows": 250, "method": "keyed_rules"}
    changed = {**settings, "effort": "high", "history_format": "grouped"}
    assert api.put("/api/settings", json=changed).json() == changed
    assert api.get("/api/settings").json() == changed
