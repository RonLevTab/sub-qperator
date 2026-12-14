from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from _support import history_row

from sub_qperator.engine.pointer import SELECTION, Retriever, fit_history, lane_fields, order_keys
from sub_qperator.engine.prompt import build_messages
from sub_qperator.types import Desk, Mail, Profile


@pytest.fixture
def lane_desk() -> Desk:
    history = [
        history_row("L-1", date(2026, 9, 1), "ACME01", load_site_code="GENK01", unload_site_code="MILAN02"),
        history_row("L-2", date(2026, 11, 1), "ACME01", load_site_code="GENK01", unload_site_code="MILAN02"),
        history_row("C-1", date(2026, 11, 20), "ACME01", load_site_code="ANTW09", unload_site_code="ROME03"),
        history_row("S-1", date(2026, 10, 5), "BETA02", load_site_code="GENK01", unload_site_code="PARIS04"),
        history_row("S-2", date(2026, 11, 5), "GAMMA3", load_site_code="LYON05", unload_site_code="MILAN02"),
        history_row("W-1", date(2026, 8, 1), "DELTA4", load_site_code="OSLO06", unload_site_code="BERN07",
                    goods_description="frozen peas"),
        history_row("Z-1", date(2026, 8, 2), "DELTA4", load_site_code="OSLO06", unload_site_code="BERN07",
                    goods_description="sand"),
    ]
    directories = {"customers": [{"code": c, "name": c} for c in ("ACME01", "BETA02", "GAMMA3", "DELTA4")]}
    return Desk(history=history, directories=directories)


def _nos(rows) -> list[str]:
    return [r["order_no"] for r in rows]


def _mail(body: str = "frozen peas") -> Mail:
    return Mail(id="m", sender="jan@acme.be", body=body, received_at=datetime(2026, 12, 1, tzinfo=UTC))


def test_lane_fields_follow_the_roles(profile: Profile) -> None:
    assert lane_fields(profile) == ("customer_code", "load_site_code", "unload_site_code")
    swapped = profile.model_dump()
    for f in swapped["fields"]:
        if f["key"] == "load_site_code":
            f["role"] = "delivery.site"
        elif f["key"] == "unload_site_code":
            f["role"] = "pickup.site"
    assert lane_fields(Profile.model_validate(swapped)) == ("customer_code", "unload_site_code", "load_site_code")


def test_order_keys_reads_text_and_empty_values(profile: Profile) -> None:
    orders = [{"customer_code": "ACME01", "load_site_code": "GENK01", "unload_site_code": 7},
              {"customer_code": "", "load_site_code": None}]
    assert order_keys(profile, orders) == [("ACME01", "GENK01", "7"), (None, None, None)]
    assert order_keys(profile, []) == [(None, None, None)]


def test_keyed_ranks_lane_customer_sites_then_words(profile: Profile, lane_desk: Desk) -> None:
    rows = Retriever(profile, lane_desk).keyed("ACME01", "GENK01", "MILAN02", "frozen peas", budget=20)
    assert _nos(rows) == ["L-2", "L-1", "C-1", "S-2", "S-1", "W-1"]


def test_keyed_stops_at_the_budget(profile: Profile, lane_desk: Desk) -> None:
    assert _nos(Retriever(profile, lane_desk).keyed("ACME01", "GENK01", "MILAN02", "frozen peas", budget=3)) == [
        "L-2", "L-1", "C-1"]


def test_keyed_with_no_customer_and_no_sites_is_word_matches(profile: Profile, lane_desk: Desk) -> None:
    assert _nos(Retriever(profile, lane_desk).keyed(None, None, None, "frozen peas", budget=20)) == ["W-1"]


def test_keyed_rows_interleaves_two_lanes_without_duplicates(profile: Profile, lane_desk: Desk) -> None:
    retriever = Retriever(profile, lane_desk)
    keys = [("ACME01", "GENK01", "MILAN02"), ("DELTA4", "OSLO06", "BERN07"), ("ACME01", "GENK01", "MILAN02")]
    rows = retriever.keyed_rows(keys, "nothing matches")
    assert _nos(rows)[:4] == ["L-2", "Z-1", "L-1", "W-1"]
    assert len(rows) == len(set(_nos(rows)))
    assert set(_nos(rows)) == {"L-2", "L-1", "C-1", "S-2", "S-1", "W-1", "Z-1"}
    assert len(retriever.keyed_rows(keys, "", budget=1)) == 2


def _tokens(profile: Profile, desk: Desk, rows, mail: Mail) -> int:
    view = Desk(history=rows, directories=desk.directories, history_scope=SELECTION)
    return build_messages(profile, view, mail).est_tokens


def test_fit_history_keeps_the_most_rows_that_fit(profile: Profile, lane_desk: Desk) -> None:
    mail, rows = _mail(), lane_desk.history
    limit = _tokens(profile, lane_desk, rows[:3], mail)
    fitted = fit_history(profile, lane_desk, rows, mail, limit=limit)
    assert fitted.history == rows[:3] and fitted.history_scope == SELECTION
    assert fit_history(profile, lane_desk, rows, mail, limit=10**6).history == rows


def test_fit_history_gives_no_rows_when_one_does_not_fit(profile: Profile, lane_desk: Desk) -> None:
    mail = _mail()
    limit = _tokens(profile, lane_desk, lane_desk.history[:1], mail) - 1
    assert fit_history(profile, lane_desk, lane_desk.history, mail, limit=limit).history == []
