"""What changed, rows mode: one row per customer asked about, its values over time before its changes."""

from __future__ import annotations

import json
from datetime import date

import pytest
from _support import history_row, raw_answer

from sub_qperator.engine.changes import _found_in_rows, build_request, find_changes, question, rows_schema
from sub_qperator.engine.client import RawAnswer
from sub_qperator.types import Desk, Profile


class FakeClient:
    def __init__(self, *answers: RawAnswer) -> None:
        self.answers = list(answers)
        self.formats: list[dict] = []

    def complete(self, messages, *, response_format, effort, max_tokens, cache_key) -> RawAnswer:
        self.formats.append(response_format)
        return self.answers.pop(0)


@pytest.fixture
def desk() -> Desk:
    history = [
        history_row("O-1", date(2026, 9, 1), "ACME01", department_code="ROAD"),
        history_row("O-2", date(2026, 10, 1), "ACME01", department_code="BULK"),
        history_row("O-3", date(2026, 10, 2), "BETA02", department_code="ROAD"),
        history_row("O-4", date(2026, 10, 3), "GAMMA3", department_code="ROAD"),
    ]
    directories = {"customers": [{"code": c, "name": c.title()} for c in ("ACME01", "BETA02", "GAMMA3")],
                   "departments": [{"code": "ROAD", "name": "Road"}, {"code": "BULK", "name": "Bulk"}]}
    return Desk(history=history, directories=directories)


def switch(**kw) -> dict:
    return {"a_scope": "the customer", "b_old": "ROAD", "c_new": "BULK", "d_since": "2026-10-01",
            "e_last_old_order": "O-1", "f_first_new_order": "O-2"} | kw


def rows_answer(*rows: dict, summary: str = "Acme moved to Bulk.") -> str:
    return json.dumps({"customers": list(rows), "summary": summary})


def row(customer: str, *changes: dict, over_time: str = "ROAD Sep, BULK Oct") -> dict:
    return {"a_customer": customer, "b_values_over_time": over_time, "c_changes": list(changes)}


def test_the_question_names_the_customers_in_order_and_asks_one_row_each(profile: Profile):
    text = question(profile, "department_code", ["BETA02", "ACME01"], rows=True)
    assert "BETA02, ACME01" in text and "one row for each" in text
    assert "department_code" in text and "  " not in text
    assert question(profile, "department_code", ["BETA02"]) != question(profile, "department_code", ["BETA02"], rows=True)


def test_rows_without_customers_asks_the_plain_question(profile: Profile):
    assert question(profile, "department_code", None, rows=True) == question(profile, "department_code")


def test_the_request_keeps_its_cache_key_and_lists_only_the_customers_asked(profile: Profile, desk: Desk):
    plain = build_request(profile, desk, "department_code")
    asked = build_request(profile, desk, "department_code", customers=["GAMMA3", "ACME01"], rows=True)
    assert asked.cache_key == plain.cache_key
    assert asked.messages[:2] == plain.messages[:2]
    assert asked.codes[profile.customers.name] == ["ACME01", "GAMMA3"]
    assert set(plain.codes[profile.customers.name]) == {"ACME01", "BETA02", "GAMMA3"}


def test_the_rows_schema_puts_the_evidence_first_by_letter():
    schema = rows_schema(["ACME01", "BETA02"])
    row_schema = schema["properties"]["customers"]["items"]
    switch_schema = row_schema["properties"]["c_changes"]["items"]
    assert sorted(row_schema["properties"]) == ["a_customer", "b_values_over_time", "c_changes"]
    assert sorted(switch_schema["properties"]) == ["a_scope", "b_old", "c_new", "d_since", "e_last_old_order",
                                                   "f_first_new_order"]
    assert row_schema["properties"]["a_customer"]["enum"] == ["ACME01", "BETA02"]
    assert set(schema["required"]) == {"customers", "summary"}


def test_rows_become_one_found_change_per_switch():
    content = rows_answer(row("ACME01", switch(), switch(b_old="BULK", c_new="ROAD")), row("BETA02", over_time="ROAD"))
    summary, found = _found_in_rows(content)
    assert summary == "Acme moved to Bulk."
    assert [(f.customer_code, f.old, f.new) for f in found] == [("ACME01", "ROAD", "BULK"), ("ACME01", "BULK", "ROAD")]
    assert all(f.note == "ROAD Sep, BULK Oct" for f in found)


def test_the_note_is_cut_at_300_characters():
    _, found = _found_in_rows(rows_answer(row("ACME01", switch(), over_time="x" * 500)))
    assert len(found[0].note) == 300


def test_find_changes_in_rows_checks_each_change_like_the_others(profile: Profile, desk: Desk):
    content = rows_answer(row("ACME01", switch()), row("BETA02", switch(e_last_old_order="O-3",
                                                                        f_first_new_order="O-99")))
    client = FakeClient(raw_answer(content))
    report, _, request = find_changes(profile, desk, "department_code", client, customers=["ACME01", "BETA02"],
                                      rows=True)
    assert report.error is None and report.summary == "Acme moved to Bulk."
    assert [c.customer_code for c in report.changes] == ["ACME01", "BETA02"]
    assert report.changes[0].flags == []
    assert [f.code for f in report.changes[1].flags] == ["unknown_order"]
    assert report.changes[0].customer_name == "Acme01"
    schema = client.formats[0]["json_schema"]["schema"]
    assert schema == rows_schema(["ACME01", "BETA02"])
    assert "one row for each" in request.messages[-1]["content"]


def test_find_changes_with_rows_but_no_customers_asks_the_plain_way(profile: Profile, desk: Desk):
    client = FakeClient(raw_answer(json.dumps({"summary": "none", "changes": []})))
    report, _, _ = find_changes(profile, desk, "department_code", client, rows=True)
    assert report.error is None
    assert "changes" in client.formats[0]["json_schema"]["schema"]["properties"]


def test_a_rows_answer_in_the_wrong_shape_is_a_schema_error(profile: Profile, desk: Desk):
    bad = raw_answer(json.dumps({"summary": "x", "changes": []}))
    client = FakeClient(bad, bad)
    report, _, _ = find_changes(profile, desk, "department_code", client, customers=["ACME01"], rows=True)
    assert report.error and report.error.startswith("answer does not match the schema")
