"""The desk's rulebook: its schema, the checks on each rule, the days a rule holds, what it covers, and the
chunked build (parts, then a merge) against a fake client."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import pytest
from _support import raw_answer

from sub_qperator.engine import rulebook
from sub_qperator.engine.client import RawAnswer
from sub_qperator.engine.rulebook import (
    _Rule,
    build_chunked,
    check,
    countries_of,
    covers,
    heading,
    in_force,
    parts,
    schema,
    shape,
    whole_request,
)
from sub_qperator.types import Desk, Flag, Rule

MAILS = [
    {"id": "n1", "date": "2026-10-02T08:00", "from": "Site <a@genk.example>", "subject": "Mega only",
     "text": "From 1 December 2026   mega trailers\nonly at our Genk dock."},
    {"id": "n2", "date": "2026-11-20T10:05", "from": "Ops <ops@desk.example>", "subject": "Invoices",
     "text": "Invoice Acme to ACME02 from 1 December."},
]


@pytest.fixture
def rdesk() -> Desk:
    directories = {
        "customers": [{"code": "ACME01", "name": "Acme Steel", "country": "GB"},
                      {"code": "ACME02", "name": "Acme Group", "country": "GB"},
                      {"code": "BETA02", "name": "Beta Foods", "country": "ES"}],
        "sites": [{"code": "GENK01", "name": "Acme Genk"}, {"code": "MILAN02", "name": "Milan hub"}],
        "offices": [{"code": "GNK", "name": "Genk"}],
        "departments": [{"code": "ROAD", "name": "Road"}],
    }
    return Desk(history=[{"order_no": "O-1", "order_date": date(2026, 11, 2), "customer_code": "ACME01"}],
                directories=directories, mailbox=list(MAILS))


def wire(**kw: Any) -> dict[str, Any]:
    out = {"a_mail": heading(MAILS[0]), "b_quote": "mega trailers only at our Genk dock", "c_field": "equipment_type",
           "d_covers": "sites", "e_codes": ["GENK01"], "f_replaces": "13.6 TAUTLINER", "g_value": "13.6 MEGA",
           "h_starts": "2026-12-01", "i_ends": "", "j_later": "", "k_state": "in_force", "l_note": ""}
    out.update(kw)
    return out


def checked(profile, desk: Desk, **kw: Any) -> Rule:
    return check(profile, desk, _Rule(**wire(**kw)), 1, {heading(m): m for m in desk.mailbox})


def codes(rule: Rule) -> list[str]:
    return [f.code for f in rule.flags]


# --- schema ---------------------------------------------------------------------------------------


def _objects(node: Any) -> list[dict[str, Any]]:
    found = []
    if isinstance(node, dict):
        if node.get("type") == "object":
            found.append(node)
        for v in node.values():
            found += _objects(v)
    elif isinstance(node, list):
        for v in node:
            found += _objects(v)
    return found


def test_schema_is_strict_and_lists_the_profile_fields(profile) -> None:
    s = schema(profile)
    objects = _objects(s)
    assert len(objects) == 2
    for obj in objects:
        assert obj["additionalProperties"] is False
        assert sorted(obj["required"]) == sorted(obj["properties"])
    rule = s["properties"]["rules"]["items"]
    assert list(rule["properties"]) == [f"{c}_{n}" for c, n in zip("abcdefghijkl", [
        "mail", "quote", "field", "covers", "codes", "replaces", "value", "starts", "ends", "later", "state", "note"],
        strict=True)]
    assert rule["properties"]["c_field"]["enum"] == profile.keys
    assert rule["properties"]["k_state"]["enum"] == ["in_force", "postponed", "withdrawn"]


def test_whole_request_holds_the_mailbox_and_history_only_when_asked(profile, rdesk) -> None:
    bare = whole_request(profile, rdesk)
    block = bare.messages[1]["content"]
    assert f"### {heading(MAILS[0])}" in block  # a rule's mail heading is the mailbox's own
    assert "## Directory: sites" in block and "## History" not in block
    assert bare.history_rows == 0 and bare.cache_key.startswith("qrb-")
    full = whole_request(profile, rdesk, history=True)
    assert "## History" in full.messages[1]["content"] and full.history_rows == 1
    assert full.cache_key != bare.cache_key


# --- check ----------------------------------------------------------------------------------------


def test_a_good_rule_has_no_flags_and_gets_its_mail_id(profile, rdesk) -> None:
    rule = checked(profile, rdesk)
    assert rule.flags == [] and rule.verified
    assert rule.mail_id == "n1" and rule.id == "N1"
    assert rule.starts == date(2026, 12, 1) and rule.ends is None
    assert rule.value == "13.6 MEGA" and rule.codes == ["GENK01"]


def test_the_quote_is_found_across_spacing_and_case(profile, rdesk) -> None:
    assert checked(profile, rdesk, b_quote="FROM 1 December 2026 mega trailers only").flags == []


def test_an_unknown_mail(profile, rdesk) -> None:
    rule = checked(profile, rdesk, a_mail="2026-01-01 | From: x | Subject: y", b_quote="words no mail holds")
    assert codes(rule) == ["unknown_mail"] and rule.mail_id == "" and not rule.verified


def test_a_mail_is_found_by_its_words_when_its_heading_is_unknown(profile, rdesk) -> None:
    rule = checked(profile, rdesk, a_mail="the mail of 20 November")
    assert codes(rule) == [] and rule.mail_id == "n1" and rule.verified


def test_a_mail_is_cited_by_its_id(profile, rdesk) -> None:
    rule = checked(profile, rdesk, a_mail="[n1]", b_quote="reworded in English")
    assert rule.mail_id == "n1" and codes(rule) == ["quote_not_found"] and rule.verified  # a reworded quote is a note


@pytest.mark.parametrize("quote", ["mega trailers on every dock", ""])
def test_a_quote_not_in_its_mail(profile, rdesk, quote) -> None:
    assert codes(checked(profile, rdesk, b_quote=quote)) == ["quote_not_found"]


def test_the_quote_is_looked_for_in_its_own_mail_only(profile, rdesk) -> None:
    # the words are in the other mail, not in the one the rule names
    assert codes(checked(profile, rdesk, b_quote="Invoice Acme to ACME02")) == ["quote_not_found"]


def test_no_codes_unless_it_covers_every_order(profile, rdesk) -> None:
    assert codes(checked(profile, rdesk, e_codes=[" "])) == ["no_codes"]
    assert checked(profile, rdesk, d_covers="all", e_codes=[]).flags == []


@pytest.mark.parametrize(("covered", "code", "ok"), [
    ("sites", "GENK01", True), ("sites", "ACME01", False),
    ("customers", "BETA02", True), ("customers", "GENK01", False),
    ("countries", "GB", True), ("countries", "FR", False),
])
def test_codes_are_checked_against_their_directory(profile, rdesk, covered, code, ok) -> None:
    flags = codes(checked(profile, rdesk, d_covers=covered, e_codes=[code]))
    assert flags == ([] if ok else ["unknown_code"])


def test_a_code_field_takes_a_directory_code(profile, rdesk) -> None:
    good = checked(profile, rdesk, c_field="invoice_party_code", f_replaces="", g_value="ACME02")
    assert good.flags == []
    assert codes(checked(profile, rdesk, c_field="invoice_party_code", g_value="Acme Group")) == ["not_allowed"]


def test_an_enum_field_takes_an_allowed_value_and_text_takes_any(profile, rdesk) -> None:
    assert codes(checked(profile, rdesk, g_value="MEGA TRAILER")) == ["not_allowed"]
    assert checked(profile, rdesk, c_field="goods_description", g_value="ANYTHING NEW").flags == []


def test_days_that_are_not_days(profile, rdesk) -> None:
    rule = checked(profile, rdesk, h_starts="next week", i_ends="soon")
    assert codes(rule) == ["bad_format", "bad_format"]
    assert rule.starts is None and rule.ends is None
    assert checked(profile, rdesk, i_ends="2027-01-31").ends == date(2027, 1, 31)


def test_countries_of_reads_the_customer_country(profile, rdesk) -> None:
    assert countries_of(profile, rdesk) == {"ACME01": "GB", "ACME02": "GB", "BETA02": "ES"}


# --- in_force -------------------------------------------------------------------------------------


def rule(rid: str, starts: date | None = date(2026, 12, 1), **kw: Any) -> Rule:
    return Rule(id=rid, field="equipment_type", covers="all", value="13.6 MEGA", starts=starts, **kw)


def test_in_force_keeps_what_a_reading_on_the_day_may_apply() -> None:
    day = date(2026, 12, 10)
    rules = [
        rule("live"),
        rule("later", date(2027, 1, 1)),
        rule("ends_today", ends=day),
        rule("ended", ends=date(2026, 12, 9)),
        rule("postponed", state="postponed"),
        rule("withdrawn", state="withdrawn"),
        rule("unverified", flags=[Flag(code="quote_not_found", message="x")]),
        rule("no_start", None),
    ]
    assert [r.id for r in in_force(rules, day)] == ["live", "later", "ends_today"]


def test_an_info_flag_does_not_unverify() -> None:
    assert in_force([rule("info", flags=[Flag(code="x", message="y", level="info")])], date(2026, 12, 1))


# --- covers ---------------------------------------------------------------------------------------


ORDER = {"customer_code": "ACME01", "load_site_code": "GENK01", "unload_site_code": "MILAN02"}


@pytest.mark.parametrize(("covered", "rule_codes", "expected"), [
    ("all", [], True),
    ("sites", ["GENK01"], True),
    ("sites", ["MILAN02"], True),
    ("sites", ["LYON05"], False),
    ("customers", ["ACME01"], True),
    ("customers", ["BETA02"], False),
    ("countries", ["GB"], True),
    ("countries", ["ES"], False),
])
def test_covers(profile, covered, rule_codes, expected) -> None:
    r = Rule(id="R1", field="office_code", covers=covered, codes=rule_codes, value="GNK")
    assert covers(profile, r, ORDER, {"ACME01": "GB", "BETA02": "ES"}) is expected


# --- parts ----------------------------------------------------------------------------------------


def _mail(i: int, size: int) -> dict[str, Any]:
    return {"id": f"m{i}", "date": f"2026-11-{i + 1:02d}", "from": "a", "subject": "s", "text": "x" * size}


def _printed(m: dict[str, Any]) -> int:
    return len(heading(m)) + len(m["text"]) + 8


def test_parts_are_consecutive_and_fit() -> None:
    mails = [_mail(i, 100) for i in range(7)]
    limit = 3 * _printed(mails[0])
    cut = parts(mails, limit)
    assert [len(p) for p in cut] == [3, 3, 1]
    assert [m for p in cut for m in p] == mails
    assert all(sum(_printed(m) for m in p) <= limit for p in cut)


def test_a_mail_bigger_than_the_limit_stands_alone() -> None:
    mails = [_mail(0, 10), _mail(1, 5000), _mail(2, 10)]
    assert [[m["id"] for m in p] for p in parts(mails, 500)] == [["m0"], ["m1"], ["m2"]]
    assert parts([], 500) == []


# --- shape ----------------------------------------------------------------------------------------


def _book_json(*rules: dict[str, Any]) -> str:
    return json.dumps({"rules": list(rules), "summary": "Two notices."})


def test_shape_checks_every_rule(profile, rdesk) -> None:
    raw = raw_answer(_book_json(wire(), wire(a_mail="nowhere", b_quote="no such words")))
    book = shape(profile, rdesk, raw, whole_request(profile, rdesk), effort="low", method="whole")
    assert book.error is None and book.summary == "Two notices."
    assert [r.id for r in book.rules] == ["N1", "N2"]
    assert book.rules[0].verified and not book.rules[1].verified
    assert book.mails == 2 and book.through is not None and book.through.month == 11


@pytest.mark.parametrize(("raw", "starts"), [
    (raw_answer(None, error="HTTP 500"), "HTTP 500"),
    (raw_answer('{"rules": "none"}'), "answer does not match the schema"),
    (raw_answer(None), "no answer"),
])
def test_shape_errors(profile, rdesk, raw, starts) -> None:
    book = shape(profile, rdesk, raw, whole_request(profile, rdesk), effort="low", method="whole")
    assert book.error is not None and book.error.startswith(starts) and book.rules == []


def test_shape_keeps_at_most_max_rules(profile, rdesk, monkeypatch) -> None:
    monkeypatch.setattr(rulebook, "MAX_RULES", 3)
    raw = raw_answer(_book_json(*[wire()] * 5))
    book = shape(profile, rdesk, raw, whole_request(profile, rdesk), effort="low", method="whole")
    assert len(book.rules) == 3


# --- build_chunked --------------------------------------------------------------------------------


class FakeClient:
    """Answers a part with the rule its mail states and the merge with what it was given."""

    model = "fake"

    def __init__(self, fail_part: int | None = None) -> None:
        self.asked: list[list[dict[str, Any]]] = []
        self.fail_part = fail_part

    def complete(self, messages, *, response_format, effort, max_tokens, cache_key) -> RawAnswer:
        self.asked.append(messages)
        ask = messages[-1]["content"]
        usage = {"prompt_tokens": 100, "cached_tokens": 10, "completion_tokens": 20}
        if ask.startswith("The mailbox above is part"):
            n = int(ask.split("part ")[1].split(" ")[0])
            if n == self.fail_part:
                raise RuntimeError("part failed")
            mail = MAILS[n - 1]
            found = wire(a_mail=heading(mail)) if n == 1 else wire(
                a_mail=heading(mail), b_quote="Invoice Acme to ACME02", c_field="invoice_party_code",
                d_covers="customers", e_codes=["Acme"], f_replaces="", g_value="ACME02")
            return raw_answer(_book_json(found), usage=usage)
        rules = [json.loads(line) for line in ask.split("\n\n", 1)[1].splitlines()]
        for r in rules:
            if r["c_field"] == "invoice_party_code":
                r["e_codes"] = ["ACME01"]
        return raw_answer(_book_json(*rules), usage=usage)


def test_build_chunked_merges_the_parts(profile, rdesk) -> None:
    client = FakeClient()
    narrowed_with: list[Any] = []

    def narrow(found: list[dict[str, Any]]) -> Desk:
        narrowed_with.append(found)
        return Desk(history=[], directories={**rdesk.directories, "sites": [{"code": "GENK01", "name": "Acme Genk"}]})

    book, raws = build_chunked(profile, rdesk, client, chars=_printed(MAILS[0]) + 10, narrow=narrow)
    assert len(client.asked) == 3 and len(raws) == 3
    part1 = client.asked[0][1]["content"]
    assert "Mega only" in part1 and "Invoices" not in part1 and "## Directory" not in part1
    merge = client.asked[2]
    assert '"e_codes": ["Acme"]' in merge[-1]["content"] and '"g_value": "13.6 MEGA"' in merge[-1]["content"]
    assert [r["c_field"] for r in narrowed_with[0]] == ["equipment_type", "invoice_party_code"]
    assert "GENK01" in merge[1]["content"] and "MILAN02" not in merge[1]["content"]  # the narrowed desk
    assert book.method == "chunked" and book.error is None
    assert [r.field for r in book.rules] == ["equipment_type", "invoice_party_code"]
    assert all(r.verified for r in book.rules)
    assert book.calls == 3
    assert book.usage is not None and book.usage.prompt_tokens == 300 and book.usage.completion_tokens == 60
    assert book.usage.attempts == 3


def test_build_chunked_uses_ask_parts(profile, rdesk) -> None:
    client = FakeClient()
    seen: list[int] = []

    def ask_parts(requests):
        seen.append(len(requests))
        return [raw_answer(_book_json(), usage={"prompt_tokens": 5}) for _ in requests]

    book, _ = build_chunked(profile, rdesk, client, chars=_printed(MAILS[0]) + 10, ask_parts=ask_parts)
    assert seen == [2] and len(client.asked) == 1  # only the merge went through the client
    assert book.rules == [] and book.usage is not None and book.usage.prompt_tokens == 110


def test_a_failed_part_is_an_error(profile, rdesk) -> None:
    book, raws = build_chunked(profile, rdesk, FakeClient(fail_part=2), chars=_printed(MAILS[0]) + 10)
    assert raws[1].error is not None
    assert book.error == "1 of 2 parts failed"
    assert [r.field for r in book.rules] == ["equipment_type"]  # the part that answered still counts


def test_an_off_schema_rule_is_marked_not_fatal(profile) -> None:
    bad = _Rule(a_mail="x", b_quote="y", c_field="no_such_field", d_covers="site", e_codes=["A"], f_replaces="",
                g_value="v", h_starts="2026-12-01", i_ends="", j_later="", k_state="maybe", l_note="")
    rule = rulebook.check(profile, Desk(history=[], directories={}), bad, 1, {})
    assert {"unknown_field", "unknown_cover", "unknown_state"} <= {f.code for f in rule.flags}
    assert not rule.verified and rule.covers == "all"


# --- the merge's words ----------------------------------------------------------------------------


def test_the_merge_keeps_mail_and_quote_and_cites_no_bracketed_id() -> None:
    bracket = "the mail is the id in brackets"
    assert bracket not in rulebook.MERGE and "kept as given" in rulebook.MERGE
    assert rulebook.VALUES in rulebook.MERGE
    assert rulebook.FORMS.startswith(rulebook.VALUES) and bracket in rulebook.FORMS
    assert rulebook.WHOLE.endswith(rulebook.FORMS) and rulebook.PART.endswith(rulebook.FORMS)


def test_merge_request_lists_the_candidates_as_json_lines(profile, rdesk) -> None:
    found = [wire(), wire(c_field="invoice_party_code", e_codes=["Acme"], g_value="ACME02")]
    request = rulebook.merge_request(profile, rdesk, found)
    ask = request.messages[-1]["content"]
    assert ask.startswith(rulebook.MERGE.split("{rules}")[0])
    assert ask.split("\n\n")[-1].splitlines() == [json.dumps(r, ensure_ascii=False) for r in found]
    assert "Mega only" not in request.messages[1]["content"]  # the merge is shown no mailbox
    assert "## Directory: sites" in request.messages[1]["content"]
