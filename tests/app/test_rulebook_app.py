"""The desk's rulebook in the app: its tables, the builds kept, when one is due, and the alerts on open orders."""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from appkit import FakeClient, eml, text_of
from fastapi.testclient import TestClient
from test_reading_methods import all_text, paste_and_read, use

from sub_qperator.app.container import Services
from sub_qperator.app.main import create_app
from sub_qperator.app.repositories.db import SCHEMA, SCHEMA_VERSION, Database
from sub_qperator.app.repositories.rules import SqliteRules
from sub_qperator.app.services import rulebook as rulebook_service
from sub_qperator.app.services.rulebook import changes, signature
from sub_qperator.app.shared.errors import Held
from sub_qperator.app.worker import Worker
from sub_qperator.engine.rulebook import heading
from sub_qperator.engine.triage import Triage
from sub_qperator.types import Flag, Mail, Rule, Rulebook, Usage

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
SENDER = "Site <a@genk.example>"
MAIL = f"2026-11-20 | From: {SENDER} | Subject: Mega only"
NOTICE = {"date": "2026-11-20T10:05", "from": SENDER, "subject": "Mega only",
          "text": "From 1 December mega trailers only at the Genk plant."}


def rule(**kw: Any) -> Rule:
    data: dict[str, Any] = {"id": "R1", "field": "equipment_type", "covers": "sites", "codes": ["S001"],
                            "value": "13.6 MEGA", "starts": date(2026, 12, 1), "mail": MAIL,
                            "quote": "mega trailers only"}
    data.update(kw)
    return Rule(**data)


def kept(repo: SqliteRules, *rules: Rule, at: datetime = T0, error: str | None = None) -> int:
    book_id = repo.start("whole", at)
    repo.finish(book_id, Rulebook(rules=list(rules), summary="s", mails=3, error=error), at)
    return book_id


def at(services: Services, moment: datetime) -> None:
    services.rules.clock = lambda: moment


def detail(api: TestClient, order_id: int) -> dict[str, Any]:
    return api.get(f"/api/orders/{order_id}").json()


def wire(**kw: Any) -> dict[str, Any]:
    out = {"a_mail": "", "b_quote": "mega trailers only", "c_field": "equipment_type", "d_covers": "sites",
           "e_codes": ["S001"], "f_replaces": "", "g_value": "13.6 MEGA", "h_starts": "2026-12-01", "i_ends": "",
           "j_later": "", "k_state": "in_force", "l_note": ""}
    out.update(kw)
    return out


def write_mailbox(services: Services, *entries: dict[str, Any]) -> None:
    path: Path = services.reader.setup.mailbox
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")


# --- the schema ---------------------------------------------------------------------------------


def _columns(db: Database, table: str) -> set[str]:
    with db.read() as c:
        return {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}


def _tables(db: Database) -> set[str]:
    with db.read() as c:
        return {r["name"] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def test_a_fresh_database_is_at_version_3_with_the_rulebook(tmp_path: Path) -> None:
    db = Database(tmp_path / "app.db")
    assert SCHEMA_VERSION == 3 and db.schema_version() == 3
    assert {"rulebook_id", "rule_alert"} <= _columns(db, "orders")
    assert {"rulebooks", "rules"} <= _tables(db)


def test_a_version_2_database_is_migrated_to_3(tmp_path: Path) -> None:
    path = tmp_path / "app.db"
    v2 = SCHEMA.replace("    rulebook_id INTEGER,\n    rule_alert TEXT,\n", "")
    v2 = v2[: v2.index("CREATE TABLE IF NOT EXISTS rulebooks")]
    assert "rulebook_id" not in v2
    with sqlite3.connect(path) as conn:
        conn.executescript(v2)
        conn.execute("INSERT INTO meta VALUES ('schema_version', '2')")
        conn.execute("INSERT INTO mails VALUES ('m1', 'paste', NULL, NULL, 'a@b.example', 's', "
                     "'2026-12-07T09:00:00+00:00', 'sha', 'mails/m1/raw.txt', '{}', '2026-12-07T09:00:00+00:00')")
        conn.execute("INSERT INTO orders (mail_id, status, created_at, updated_at) VALUES ('m1', 'review', 'x', 'x')")
    db = Database(path)
    assert db.schema_version() == 3
    assert {"rulebook_id", "rule_alert"} <= _columns(db, "orders")
    assert {"rulebooks", "rules"} <= _tables(db)
    with db.read() as c:
        assert tuple(c.execute("SELECT rulebook_id, rule_alert FROM orders").fetchone()) == (None, None)
    assert Database(path).schema_version() == 3  # opening again migrates nothing


# --- SqliteRules ----------------------------------------------------------------------------------


@pytest.fixture
def repo(tmp_path: Path) -> SqliteRules:
    return SqliteRules(Database(tmp_path / "rules.db"))


def test_a_book_and_its_rules_round_trip(repo: SqliteRules) -> None:
    flagged = rule(id="R2", covers="customers", codes=["ACME01", "BOLT02"], replaces="FTL", value="LTL",
                   field="load_indicator", ends=date(2026, 12, 31), state="postponed", later="moved to January",
                   flags=[Flag(code="quote_not_found", message="The quote is not in that mail.")])
    book = Rulebook(rules=[rule(), flagged], summary="Two notices.", mails=7, through=datetime(2026, 11, 30, tzinfo=UTC),
                    usage=Usage(prompt_tokens=10, completion_tokens=2))
    book_id = repo.start("whole", T0)
    assert repo.get(book_id).status == "building"
    repo.finish(book_id, book, T0 + timedelta(minutes=3))
    stored = repo.get(book_id)
    assert stored.status == "ready" and stored.method == "whole" and stored.mails == 7
    assert stored.summary == "Two notices." and stored.usage.prompt_tokens == 10
    assert stored.started_at == T0 and stored.finished_at == T0 + timedelta(minutes=3)
    assert stored.mails_through == datetime(2026, 11, 30, tzinfo=UTC)
    assert [r.id for r in stored.rules] == ["R1", "R2"]
    first, second = stored.rules
    assert first == rule() and first.verified
    assert second.codes == ["ACME01", "BOLT02"] and second.ends == date(2026, 12, 31)
    assert second.state == "postponed" and second.replaces == "FTL" and second.later == "moved to January"
    assert [f.code for f in second.flags] == ["quote_not_found"] and not second.verified


def test_a_failed_book_keeps_no_rules(repo: SqliteRules) -> None:
    book_id = kept(repo, rule(), error="boom")
    stored = repo.get(book_id)
    assert stored.status == "failed" and stored.error == "boom" and stored.rules == []


def test_fail_marks_the_build_failed_and_cuts_the_error(repo: SqliteRules) -> None:
    book_id = repo.start("whole", T0)
    repo.fail(book_id, "x" * 900, T0)
    stored = repo.get(book_id)
    assert stored.status == "failed" and len(stored.error) == 500 and stored.finished_at == T0


def test_current_is_the_newest_ready_and_newest_is_any(repo: SqliteRules) -> None:
    assert repo.current() is None and repo.newest() is None and repo.get(1) is None
    ready = kept(repo, rule())
    failed = kept(repo, error="boom")
    building = repo.start("whole", T0)
    assert repo.current().id == ready
    assert repo.newest().id == building and building > failed
    assert repo.current().rules == [rule()]


# --- the helpers ------------------------------------------------------------------------------------


def test_signature_ignores_the_id_and_the_mail() -> None:
    assert signature(rule()) == signature(rule(id="R9", mail="other", quote="other words"))
    assert signature(rule()) != signature(rule(value="13.6 REEFER"))
    assert signature(rule()) != signature(rule(starts=date(2026, 12, 2)))


@pytest.mark.parametrize(("kw", "values", "expected"), [
    ({}, {}, True),
    ({"starts": date(2026, 12, 9)}, {}, False),  # starts after the load day
    ({"ends": date(2026, 12, 7)}, {}, False),  # ended before it
    ({}, {"equipment_type": "13.6 mega"}, False),  # already the value, in another case
    ({"replaces": "13.6 TAUTLINER"}, {}, False),  # replaces another value
    ({"replaces": "coil trailer"}, {}, True),  # replaces this one
    ({"codes": ["S002"]}, {}, False),  # another site
    ({}, {"load_date": None}, False),  # no load day
    ({}, {"load_date": "not a day"}, False),
])
def test_changes(profile, kw, values, expected) -> None:
    order = {"customer_code": "ACME01", "load_site_code": "S001", "unload_site_code": "S004",
             "load_date": "2026-12-08", "equipment_type": "COIL TRAILER", **values}
    assert changes(profile, rule(**kw), order, {"ACME01": "BE"}) is expected


# --- DeskRules: when a build is due --------------------------------------------------------------


def test_never_due_without_a_model(services: Services) -> None:
    services.rules.client = None
    services.rules.mark_stale()
    assert not services.rules.due() and not services.rules.tick()


def test_with_no_build_due_when_stale_or_there_is_mail(services: Services) -> None:
    rules = services.rules
    rules.mailbox = lambda now: []
    assert not rules.due()
    rules.mailbox = lambda now: [NOTICE]
    assert rules.due()
    rules.mailbox = lambda now: []
    rules.mark_stale()
    assert rules.stale() and rules.due()


def test_stale_waits_15_minutes_after_the_last_build_and_a_day_always_does(services: Services) -> None:
    rules = services.rules
    kept(rules.rules, rule(), at=T0)
    at(services, T0 + timedelta(minutes=10))
    assert not rules.due()
    rules.mark_stale()
    assert not rules.due()
    at(services, T0 + timedelta(minutes=15))
    assert rules.due()
    rules._stale.clear()
    assert not rules.due()
    at(services, T0 + timedelta(hours=24))
    assert rules.due()


def test_not_due_while_building(services: Services) -> None:
    services.rules.mark_stale()
    services.rules._running.set()
    assert not services.rules.due()


def test_tick_starts_only_when_due(services: Services) -> None:
    started: list[int] = []
    services.rules.start = lambda: started.append(1)  # type: ignore[method-assign]
    services.rules.mailbox = lambda now: []
    assert services.rules.tick() is False and started == []
    services.rules.mark_stale()
    assert services.rules.tick() is True and started == [1]


def test_start_without_a_model_is_held(services: Services) -> None:
    services.rules.client = None
    with pytest.raises(Held):
        services.rules.start()


# --- DeskRules: a build --------------------------------------------------------------------------


def _answer(services: Services, fake: FakeClient, *rules: dict[str, Any]) -> None:
    write_mailbox(services, NOTICE)
    head = heading(services.rules.mailbox(services.rules.clock())[0])
    fake.content = json.dumps({"rules": [wire(a_mail=head, **r) for r in rules] or [wire(a_mail=head)],
                               "summary": "One notice."})


def test_a_build_is_kept_with_its_runs_row_and_alerts_the_open_order(api, services, fake) -> None:
    order_id = paste_and_read(api, services)  # COIL TRAILER at S001, loading 8 December
    at(services, T0)
    _answer(services, fake)
    services.rules.mark_stale()
    stored = services.rules.run()
    assert not services.rules.stale()
    assert stored.status == "ready" and stored.method == "whole" and stored.mails == 1
    assert [r.value for r in stored.rules] == ["13.6 MEGA"] and stored.rules[0].verified
    assert services.rules.current().id == stored.id
    run = next(r for r in services.reader.runs.all() if r.purpose == "rulebook")
    assert run.order_id is None and run.ok and run.model == "fake-savant" and run.prompt_tokens == 61_000
    assert NOTICE["text"] in all_text(fake.calls[-1])
    alert = detail(api, order_id)["rule_alert"]
    assert alert["rulebook_id"] == stored.id and alert["field"] == "equipment_type" and alert["value"] == "13.6 MEGA"
    assert "13.6 MEGA" in alert["message"] and SENDER in alert["message"]
    out = services.rules.out()
    assert out.current.id == stored.id and not out.building and out.last_error is None


def test_a_failed_answer_is_kept_failed_and_the_last_book_stays_in_use(services, fake) -> None:
    at(services, T0)
    _answer(services, fake)
    first = services.rules.run()
    fake.error = "the model is down"
    second = services.rules.run()
    assert second.status == "failed" and second.rules == [] and second.id != first.id
    assert services.rules.current().id == first.id
    assert services.rules.out().last_error == "the model is down"
    runs = [r for r in services.reader.runs.all() if r.purpose == "rulebook"]
    assert [r.ok for r in runs] == [True, False]


def test_a_build_that_raises_is_recorded_failed(services, monkeypatch) -> None:
    def boom(*args, **kw):
        raise RuntimeError("no luck")

    monkeypatch.setattr(rulebook_service, "build", boom)
    with pytest.raises(RuntimeError):
        services.rules.run()
    newest = services.rules.rules.newest()
    assert newest.status == "failed" and newest.error == "RuntimeError: no luck"
    assert services.rules.current() is None


def test_for_mail_gives_the_current_book_and_the_rules_in_force(services) -> None:
    mail = Mail(id="m", sender="a@b.example", subject="s", received_at=T0, body="b")
    assert services.rules.for_mail(mail) == (None, [])
    book_id = kept(services.rules.rules, rule(), rule(id="R2", ends=date(2026, 11, 30)), rule(id="R3", state="withdrawn"),
                   rule(id="R4", flags=[Flag(code="unknown_code", message="x")]), rule(id="R5", starts=date(2027, 1, 1)))
    got_id, got = services.rules.for_mail(mail)
    assert got_id == book_id and [r.id for r in got] == ["R1", "R5"]


# --- DeskRules: alerts ------------------------------------------------------------------------------


@pytest.fixture
def alerting(api, services, profile):
    """An order waiting for review (COIL TRAILER at S001, loading 8 December) and a function that alerts it."""
    order_id = paste_and_read(api, services)
    at(services, T0)
    desk = services.rules.desk.base(profile).desk

    def run(*rules: Rule, previous: tuple[Rule, ...] | None = None) -> dict[str, Any] | None:
        repo = services.rules.rules
        before = repo.get(kept(repo, *previous)) if previous is not None else None
        book = repo.get(kept(repo, *rules))
        services.rules.alert(profile, desk, before, book)
        return detail(api, order_id)["rule_alert"]

    return SimpleNamespace(order_id=order_id, run=run)


def test_a_covered_order_in_the_rules_days_is_marked(alerting) -> None:
    alert = alerting.run(rule())
    assert alert["rule_id"] == "R1" and alert["value"] == "13.6 MEGA"


@pytest.mark.parametrize("kw", [
    {"starts": date(2026, 12, 9)},  # starts after the order's load day
    {"value": "COIL TRAILER"},  # already the value
    {"replaces": "13.6 TAUTLINER"},  # replaces another value
    {"codes": ["S002"]},  # another site
    {"ends": date(2026, 11, 30)},  # ended before today
    {"flags": [Flag(code="quote_not_found", message="x")]},  # unchecked
])
def test_an_order_the_rule_does_not_change_is_not_marked(alerting, kw) -> None:
    assert alerting.run(rule(**kw)) is None


def test_a_rule_the_previous_build_had_is_not_new(alerting) -> None:
    assert alerting.run(rule(id="R7"), previous=(rule(),)) is None


def test_a_customer_or_country_rule_marks_it_too(alerting) -> None:
    assert alerting.run(rule(covers="customers", codes=["ACME01"]))["rule_id"] == "R1"


def test_an_approved_order_is_never_marked(alerting, services) -> None:
    services.reader.orders.set_status(alerting.order_id, "approved")
    assert services.reader.orders.open_readings() == []
    assert alerting.run(rule()) is None


def test_a_new_reading_clears_the_alert_and_set_rule_alert_needs_review(alerting, api, services) -> None:
    assert alerting.run(rule()) is not None
    api.post(f"/api/orders/{alerting.order_id}/rerun", json={"note": "again"})
    services.worker.drain()
    assert detail(api, alerting.order_id)["rule_alert"] is None
    services.reader.orders.set_status(alerting.order_id, "failed", "x")
    alerting.run(rule(id="R9", value="13.6 REEFER"))
    assert detail(api, alerting.order_id)["rule_alert"] is None


def test_out_on_a_fresh_app(services) -> None:
    out = services.rules.out()
    assert out.current is None and not out.building and not out.stale and out.last_error is None


# --- the reader ------------------------------------------------------------------------------------


def test_keyed_rules_reads_the_rules_and_keeps_the_book_on_the_order(api, services, fake) -> None:
    book_id = kept(services.rules.rules, rule(starts=date(2026, 1, 1)))
    use(api, "keyed_rules")
    order_id = paste_and_read(api, services)
    first, second = fake.calls
    assert "## The desk's notices in force" not in all_text(first)
    assert "## The desk's notices in force" in all_text(second) and "13.6 MEGA" in all_text(second)
    assert "## The desk's notices in force" not in text_of(second.messages[1])  # after the cached block
    assert detail(api, order_id)["rulebook_id"] == book_id


def test_keyed_does_not_ask_for_the_rules(api, services, fake) -> None:
    asked: list[str] = []
    services.reader.rules = lambda mail: asked.append(mail.id) or (1, [rule()])
    use(api, "keyed")
    order_id = paste_and_read(api, services)
    assert asked == [] and not any("## The desk's notices in force" in all_text(c) for c in fake.calls)
    assert detail(api, order_id)["rulebook_id"] is None


def test_the_reader_asks_the_wired_rulebook(services) -> None:
    assert services.reader.rules == services.rules.for_mail
    assert services.worker.rules == services.rules.tick


def test_mailbox_before_leaves_out_what_came_at_or_after(services) -> None:
    write_mailbox(services, NOTICE, {**NOTICE, "date": "2026-12-02T08:00", "text": "later"})
    assert [m["text"] for m in services.reader.mailbox_before(T0)] == [NOTICE["text"]]


# --- triage -------------------------------------------------------------------------------------------


def test_a_notice_marks_the_rulebook_stale_and_is_not_an_order(api, services, classifier) -> None:
    notice = Triage(decision="not_order", category="notice", confidence=0.9, order_probability=0.05,
                    reason="Mega trailers from 1 December.", model="fake-snap")
    classifier.classify = lambda mail: notice  # type: ignore[method-assign]
    raw = eml(subject="Mega trailers from 1 December", message_id="<notice@genk.example>")
    order_id = api.post("/api/mails", files={"file": ("mail.eml", raw)}).json()["order_id"]
    services.worker.drain()
    assert detail(api, order_id)["status"] == "not_order" and services.rules.stale()


def test_an_order_does_not_mark_it(api, services, classifier) -> None:
    order_id = api.post("/api/mails", files={"file": ("mail.eml", eml())}).json()["order_id"]
    services.worker.drain()
    assert classifier.seen and detail(api, order_id)["triage"]["category"] == "transport_order"
    assert not services.rules.stale()


# --- the worker ---------------------------------------------------------------------------------------


def test_the_poll_loop_checks_the_rulebook_and_survives_its_errors(services) -> None:
    calls: list[int] = []
    worker: Worker

    def check() -> None:
        calls.append(1)
        if len(calls) == 3:
            worker._stop.set()
        raise RuntimeError("rulebook broke")

    def poll() -> int:
        raise ConnectionError("imap down")

    worker = Worker(triage=services.worker.triage, reader=services.reader, ingest=SimpleNamespace(poll=poll),
                    settings=SimpleNamespace(get=lambda: SimpleNamespace(poll_seconds=0)), nudge=services.worker.nudge,
                    rules=check)
    worker._schedule()
    assert len(calls) == 3


# --- the routes -------------------------------------------------------------------------------------


def test_get_rules_on_a_fresh_app(api) -> None:
    assert api.get("/api/notices").json() == {"current": None, "building": False, "stale": False, "last_error": None}


def test_rebuilding_without_a_model_is_held(data_dir: Path) -> None:
    with TestClient(create_app(data_dir, start_threads=False)) as api:
        assert api.post("/api/notices").status_code == 423
        assert api.get("/api/notices").json()["current"] is None


def test_rebuilding_answers_at_once_and_the_book_follows(api, services, fake) -> None:
    fake.content = json.dumps({"rules": [], "summary": "Nothing changes."})
    assert api.post("/api/notices").status_code == 202
    for _ in range(500):
        body = api.get("/api/notices").json()
        if body["current"] and not body["building"]:
            break
        time.sleep(0.01)
    assert body["current"]["summary"] == "Nothing changes." and body["current"]["rules"] == []



# --- DeskRules: an empty build never replaces notices in use ------------------------------------------

EMPTY = json.dumps({"rules": [], "summary": "Nothing changes."})
ASKED_TWICE = "No notice passed the checks, asked twice; the last build stays in use."


def _answers(services: Services, fake: FakeClient, *answers: str) -> None:
    """The model answers each build request with the next of ``answers`` (the last one repeats)."""
    write_mailbox(services, NOTICE)
    head = heading(services.rules.mailbox(services.rules.clock())[0])
    queue = [a.replace("{head}", head) for a in answers]
    complete = fake.complete

    def next_answer(*args: Any, **kw: Any) -> Any:
        fake.content = queue.pop(0) if len(queue) > 1 else queue[0]
        return complete(*args, **kw)

    fake.complete = next_answer  # type: ignore[method-assign]


def _verified() -> str:
    return json.dumps({"rules": [wire(a_mail="{head}", g_value="13.6 REEFER")], "summary": "One notice."})


def _rulebook_runs(services: Services) -> list[Any]:
    return [r for r in services.reader.runs.all() if r.purpose == "rulebook"]


def test_an_empty_answer_over_notices_in_use_is_asked_again_and_the_second_lands(services, fake) -> None:
    at(services, T0)
    previous = kept(services.rules.rules, rule())
    _answers(services, fake, EMPTY, _verified())
    stored = services.rules.run()
    assert len(fake.calls) == 2
    assert stored.status == "ready" and stored.id != previous
    assert [r.value for r in stored.rules] == ["13.6 REEFER"] and stored.rules[0].verified
    assert services.rules.current().id == stored.id
    assert len(_rulebook_runs(services)) == 2


def test_two_empty_answers_fail_the_build_and_the_last_book_stays_in_use(api, services, fake) -> None:
    order_id = paste_and_read(api, services)  # COIL TRAILER at S001, loading 8 December
    at(services, T0)
    previous = kept(services.rules.rules, rule(value="COIL TRAILER"))  # verified, changes no open order
    _answers(services, fake, EMPTY)
    before = len(fake.calls)
    stored = services.rules.run()
    assert len(fake.calls) - before == 2
    assert stored.status == "failed" and stored.error == ASKED_TWICE and stored.rules == []
    assert services.rules.current().id == previous
    assert services.rules.out().last_error == ASKED_TWICE
    assert [r.ok for r in _rulebook_runs(services)] == [True, False]
    assert detail(api, order_id)["rule_alert"] is None


def test_an_empty_answer_with_no_notices_in_use_lands_at_once(services, fake) -> None:
    at(services, T0)
    _answers(services, fake, EMPTY)
    stored = services.rules.run()
    assert len(fake.calls) == 1
    assert stored.status == "ready" and stored.rules == [] and services.rules.current().id == stored.id
    assert len(_rulebook_runs(services)) == 1


def test_an_empty_answer_over_a_book_with_only_unchecked_rules_lands_at_once(services, fake) -> None:
    at(services, T0)
    kept(services.rules.rules, rule(flags=[Flag(code="quote_not_found", message="x")]))
    _answers(services, fake, EMPTY)
    stored = services.rules.run()
    assert len(fake.calls) == 1 and stored.status == "ready"


def test_a_first_answer_with_notices_is_not_asked_again(services, fake) -> None:
    at(services, T0)
    kept(services.rules.rules, rule())
    _answers(services, fake, _verified(), EMPTY)
    stored = services.rules.run()
    assert len(fake.calls) == 1
    assert stored.status == "ready" and [r.value for r in stored.rules] == ["13.6 REEFER"]
    assert len(_rulebook_runs(services)) == 1


def test_a_build_error_is_not_asked_again(services, fake) -> None:
    at(services, T0)
    previous = kept(services.rules.rules, rule())
    _answers(services, fake, EMPTY)
    fake.error = "the model is down"
    stored = services.rules.run()
    assert len(fake.calls) == 1
    assert stored.status == "failed" and stored.error == "the model is down"
    assert services.rules.current().id == previous
    assert [r.ok for r in _rulebook_runs(services)] == [False]
