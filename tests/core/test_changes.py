"""What changed: one request over the whole history, its schema, and the checks on the orders each change cites."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date

import pytest
from _support import history_row, raw_answer

from sub_qperator.engine.changes import (
    SYSTEM,
    _Found,
    build_request,
    change_schema,
    check,
    customer_names,
    find_changes,
    history_block,
    question,
    shape_changes,
)
from sub_qperator.engine.client import RawAnswer
from sub_qperator.engine.schema import documented_subset_problems
from sub_qperator.types import Change, Desk, Profile


class FakeClient:
    """Hands out the given answers in order and keeps each call's response format."""

    def __init__(self, *answers: RawAnswer) -> None:
        self.answers = list(answers)
        self.formats: list[dict] = []

    def complete(self, messages, *, response_format, effort, max_tokens, cache_key) -> RawAnswer:
        self.formats.append(response_format)
        return self.answers.pop(0)


@pytest.fixture
def desk() -> Desk:
    history = [
        history_row("O-1", date(2026, 9, 1), "ACME01", department_code="ROAD", customer_reference="PO-1234"),
        history_row("O-2", date(2026, 10, 1), "ACME01", department_code="BULK", customer_reference="4500-12"),
        history_row("O-3", date(2026, 10, 2), "BETA02", department_code="ROAD"),
    ]
    directories = {
        "customers": [{"code": "ACME01", "name": "Acme Steel"}, {"code": "BETA02", "name": "Beta Foods"}],
        "departments": [{"code": "ROAD", "name": "Road"}, {"code": "BULK", "name": "Bulk"}],
    }
    return Desk(history=history, directories=directories)


def found(**kw) -> _Found:
    base = {"customer_code": "ACME01", "scope": "the customer", "old": "ROAD", "new": "BULK", "since": "2026-10-01",
            "last_old_order": "O-1", "first_new_order": "O-2", "note": ""}
    return _Found(**(base | kw))


def answer(*changes: _Found, summary: str = "Acme moved to Bulk.") -> str:
    return json.dumps({"summary": summary, "changes": [c.model_dump() for c in changes]})


def orders_of(desk: Desk) -> dict[str, dict]:
    return {r["order_no"]: r for r in desk.history}


def codes(change: Change) -> list[str]:
    return [f.code for f in change.flags]


def test_the_request_is_system_history_question_with_no_directory(profile: Profile, desk: Desk):
    request = build_request(profile, desk, "department_code")
    assert [m["role"] for m in request.messages] == ["system", "user", "user"]
    system, block, ask = (m["content"] for m in request.messages)
    assert system == SYSTEM
    assert block == history_block(profile, desk) and "## Fields" in block and "O-2" in block
    assert "## Directory" not in block and "Acme Steel" not in block
    assert ask == question(profile, "department_code") and "department_code" in ask
    assert request.history_rows == 3 and request.cache_key.startswith("cdc-")


def test_the_cache_key_follows_the_history_not_the_question(profile: Profile, desk: Desk):
    key = build_request(profile, desk, "department_code").cache_key
    assert build_request(profile, desk, "goods_description").cache_key == key
    fewer = replace(desk, history=desk.history[:2])
    assert build_request(profile, fewer, "department_code").cache_key != key


def test_the_schema_stays_in_subqs_subset_and_lists_the_customers(profile: Profile, desk: Desk):
    request = build_request(profile, desk, "department_code")
    schema = change_schema(profile, request.codes)
    assert documented_subset_problems(schema) == []
    assert schema["properties"]["changes"]["items"]["properties"]["customer_code"]["enum"] == ["ACME01", "BETA02"]
    assert "enum" not in change_schema(profile, {})["properties"]["changes"]["items"]["properties"]["customer_code"]


def test_customer_names_come_from_the_customer_directory(profile: Profile, desk: Desk):
    assert customer_names(profile, desk) == {"ACME01": "Acme Steel", "BETA02": "Beta Foods"}


def test_an_answer_shapes_into_typed_changes_with_the_name(profile: Profile, desk: Desk):
    request = build_request(profile, desk, "department_code")
    raw = raw_answer(answer(found()), usage={"prompt_tokens": 900, "cached_tokens": 800, "completion_tokens": 40})
    report = shape_changes(profile, desk, "department_code", raw, request, effort="low")
    assert report.error is None and report.field == "department_code" and report.summary == "Acme moved to Bulk."
    [c] = report.changes
    assert (c.customer_code, c.customer_name, c.old, c.new) == ("ACME01", "Acme Steel", "ROAD", "BULK")
    assert c.since == date(2026, 10, 1) and c.flags == []
    assert report.usage is not None and report.usage.prompt_tokens == 900
    assert report.request is not None and report.request.cache_key == request.cache_key


@pytest.mark.parametrize(
    ("kw", "flag"),
    [
        ({"first_new_order": "O-9"}, "unknown_order"),
        ({"first_new_order": "O-3"}, "other_customer"),
        ({"new": "PACKED"}, "orders_disagree"),
        ({"old": "BULK"}, "orders_disagree"),
    ],
)
def test_each_flag_fires_on_its_case(profile: Profile, desk: Desk, kw, flag):
    assert codes(check(profile, "department_code", found(**kw), orders_of(desk))) == [flag]


def test_a_clean_change_carries_no_flag_and_values_compare_loosely(profile: Profile, desk: Desk):
    assert codes(check(profile, "department_code", found(), orders_of(desk))) == []
    assert codes(check(profile, "department_code", found(old=" road ", new="bulk"), orders_of(desk))) == []
    assert codes(check(profile, "department_code", found(last_old_order="", first_new_order=""), orders_of(desk))) == []


def test_a_bad_day_is_no_day_and_flagged(profile: Profile, desk: Desk):
    change = check(profile, "department_code", found(since="1 Oct 2026"), orders_of(desk))
    assert change.since is None and codes(change) == ["bad_format"]
    assert check(profile, "department_code", found(since=""), orders_of(desk)).since is None


def test_a_reference_is_not_compared_by_value(profile: Profile, desk: Desk):
    change = found(old="PO-####", new="####-##")
    assert codes(check(profile, "customer_reference", change, orders_of(desk))) == []
    assert codes(check(profile, "customer_reference", change.model_copy(update={"first_new_order": "O-3"}),
                       orders_of(desk))) == ["other_customer"]


def test_an_unreadable_answer_is_asked_once_more_with_the_usage_added(profile: Profile, desk: Desk):
    cut = replace(raw_answer('{"summary": "x", "chan', usage={"prompt_tokens": 100, "completion_tokens": 5}),
                  finish_reason="length")
    good = raw_answer(answer(found()), usage={"prompt_tokens": 100, "completion_tokens": 7})
    client = FakeClient(cut, good)
    report, raw, _ = find_changes(profile, desk, "department_code", client)
    assert len(client.formats) == 2 and client.formats[0]["json_schema"]["name"] == "changes"
    assert raw.attempts == 2 and raw.usage == {"prompt_tokens": 200, "completion_tokens": 12}
    assert report.error is None and len(report.changes) == 1 and report.usage.prompt_tokens == 200


@pytest.mark.parametrize("content", ["not json", "[1, 2]"])
def test_text_that_is_no_object_is_asked_again(profile: Profile, desk: Desk, content: str):
    client = FakeClient(raw_answer(content), raw_answer(answer(found())))
    report, _, _ = find_changes(profile, desk, "department_code", client)
    assert len(client.formats) == 2 and len(report.changes) == 1


def test_a_readable_answer_or_an_error_is_asked_once(profile: Profile, desk: Desk):
    client = FakeClient(raw_answer(answer()))
    report, _, _ = find_changes(profile, desk, "department_code", client)
    assert len(client.formats) == 1 and report.changes == [] and report.error is None
    client = FakeClient(raw_answer(None, error="HTTP 500"))
    report, _, _ = find_changes(profile, desk, "department_code", client)
    assert len(client.formats) == 1 and report.error == "HTTP 500"


def test_an_answer_outside_the_schema_is_an_error(profile: Profile, desk: Desk):
    client = FakeClient(raw_answer(json.dumps({"summary": "x", "changes": [{"customer_code": "ACME01"}]})))
    report, _, _ = find_changes(profile, desk, "department_code", client)
    assert report.error and report.error.startswith("answer does not match the schema")
    assert report.changes == [] and report.raw is not None
