from __future__ import annotations

from datetime import date

import pytest
from _support import history_row

from contextdesk.engine.focus import BM25, Retriever, focus_rows, words
from contextdesk.types import Desk


@pytest.fixture
def wide_desk() -> Desk:
    history = [
        history_row("A-1", date(2026, 9, 1), "ACME01", load_site_code="GENK01", unload_site_code="MILAN02"),
        history_row("A-2", date(2026, 11, 1), "ACME01", load_site_code="GENK01", unload_site_code="MILAN02"),
        history_row("A-3", date(2026, 10, 1), "ACME01", load_site_code="GENK01", unload_site_code="ROME03"),
        history_row("A-4", date(2026, 11, 20), "ACME01", load_site_code="GENK01", unload_site_code="ROME03"),
        history_row("B-1", date(2026, 11, 25), "BETA02", load_site_code="GENK01", unload_site_code="PARIS04",
                    goods_description="frozen peas"),
        history_row("B-2", date(2026, 11, 26), "BETA02", load_site_code="LYON05", unload_site_code="PARIS04",
                    goods_description="frozen peas"),
    ]
    directories = {
        "customers": [
            {"code": "ACME01", "name": "Acme Steel", "email_domain": "acme.be"},
            {"code": "BETA02", "name": "Beta Foods", "email_domain": "beta.it"},
        ],
        "sites": [
            {"code": "GENK01", "name": "Acme Genk"}, {"code": "MILAN02", "name": "Milan hub"},
            {"code": "ROME03", "name": "Rome depot"}, {"code": "PARIS04", "name": "Paris cold store"},
            {"code": "LYON05", "name": "Lyon farm"},
        ],
    }
    return Desk(history=history, directories=directories)


def _nos(rows) -> list[str]:
    return [r["order_no"] for r in rows]


def test_words_lowercases_and_drops_single_characters() -> None:
    assert words("Frozen PEAS, 2 x 24t to Paris") == ["frozen", "peas", "24t", "to", "paris"]


def test_bm25_ranks_the_matching_doc_first() -> None:
    index = BM25([["steel", "coils"], ["frozen", "peas"], ["steel", "peas"]])
    assert index.top(["frozen", "peas"], 2) == [1, 2]
    assert index.top(["unknown"], 3) == []


def test_bm25_retrieval_puts_the_senders_newest_orders_first(profile, wide_desk) -> None:
    rows = Retriever(profile, wide_desk).bm25("frozen peas to Paris", "acme.be", budget=6)
    assert _nos(rows)[:3] == ["A-4", "A-2", "A-3"]
    assert set(_nos(rows)[3:5]) == {"B-1", "B-2"}
    assert len(rows) == len(set(_nos(rows)))


def test_bm25_retrieval_without_known_sender_is_word_matches(profile, wide_desk) -> None:
    rows = Retriever(profile, wide_desk).bm25("frozen peas", "unknown.example", budget=6)
    assert set(_nos(rows)) == {"B-1", "B-2"}


def test_keyed_puts_the_lane_before_other_customer_rows(profile, wide_desk) -> None:
    rows = Retriever(profile, wide_desk).keyed("ACME01", "GENK01", "MILAN02", "", budget=10)
    assert _nos(rows)[:2] == ["A-2", "A-1"]
    assert _nos(rows)[2:4] == ["A-4", "A-3"]
    assert _nos(rows)[4:] == ["B-1"]  # the sites' rows of another customer, then no word matches


def test_keyed_stops_at_the_budget(profile, wide_desk) -> None:
    rows = Retriever(profile, wide_desk).keyed("ACME01", "GENK01", "MILAN02", "frozen peas", budget=3)
    assert _nos(rows) == ["A-2", "A-1", "A-4"]


def test_focus_rows_is_the_bm25_retrieval(profile, wide_desk) -> None:
    retriever = Retriever(profile, wide_desk)
    assert focus_rows(retriever, "frozen peas", "beta.it", rows=4) == retriever.bm25("frozen peas", "beta.it", 4)
