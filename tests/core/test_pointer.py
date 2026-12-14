from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from _support import history_row

from bench.arms import keyed
from sub_qperator.engine.pointer import BM25, Retriever, with_pointer, words
from sub_qperator.engine.prompt import build_messages
from sub_qperator.profile import load_profile
from sub_qperator.types import Desk, Mail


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


def _nos(rows, key: str = "order_no") -> list[str]:
    return [r[key] for r in rows]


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


def test_a_code_matches_by_its_sites_name(profile, wide_desk) -> None:
    assert _nos(Retriever(profile, wide_desk).bm25("the Lyon farm", "", budget=1)) == ["B-2"]


def test_keyed_puts_the_lane_before_other_customer_rows(profile, wide_desk) -> None:
    rows = keyed(Retriever(profile, wide_desk), "ACME01", "GENK01", "MILAN02", "", budget=10)
    assert _nos(rows)[:2] == ["A-2", "A-1"]
    assert _nos(rows)[2:4] == ["A-4", "A-3"]
    assert _nos(rows)[4:] == ["B-1"]  # the sites' rows of another customer, then no word matches


def test_keyed_stops_at_the_budget(profile, wide_desk) -> None:
    rows = keyed(Retriever(profile, wide_desk), "ACME01", "GENK01", "MILAN02", "frozen peas", budget=3)
    assert _nos(rows) == ["A-2", "A-1", "A-4"]


def _mail(sender: str) -> Mail:
    return Mail(id="m", sender=sender, body="frozen peas", received_at=datetime(2026, 12, 1, tzinfo=UTC))


def test_with_pointer_holds_the_senders_records_and_the_bm25_rows(profile, wide_desk) -> None:
    retriever, mail = Retriever(profile, wide_desk), _mail("jan@beta.it")
    pointed = with_pointer(wide_desk, retriever, mail, rows=4)
    assert pointed.pointer == retriever.bm25(mail.text(), "beta.it", 4)
    assert [r["code"] for r in pointed.sender_records] == ["BETA02"]
    assert with_pointer(wide_desk, retriever, _mail("unknown")).sender_records == []


RENAMED = """
name: other-desk
tables:
  - {name: jobs, role: history, file: jobs.csv, key: job_id, customer: client, date: booked_on}
  - {name: clients, role: directory, file: clients.csv, key: client_id, domain: mail_domain}
fields:
  - {key: client, label: Client, type: code, table: clients, role: customer,
     fill: {name: company, city: town, country: land}}
  - {key: goods, label: Goods, type: text}
"""


def test_the_pointer_reads_the_profiles_own_column_names() -> None:
    profile = load_profile(RENAMED)
    desk = Desk(
        history=[{"job_id": f"J-{n}", "booked_on": date(2026, 11, n), "client": c, "goods": g}
                 for n, c, g in ((1, "C1", "peas"), (2, "C2", "peas"), (3, "C1", "steel"))],
        directories={"clients": [{"client_id": "C1", "company": "Acme", "town": "Genk", "land": "BE",
                                  "mail_domain": "acme.be"}]},
    )
    pointed = with_pointer(desk, Retriever(profile, desk), _mail("jan@acme.be"))
    assert _nos(pointed.pointer, "job_id") == ["J-3", "J-1", "J-2"]
    moving = build_messages(profile, pointed, _mail("jan@acme.be")).messages[2]["content"]
    assert "The mail's address is in the directory as: C1, Acme, Genk, BE." in moving
    assert "## The sender's newest orders (2), newest first\njob_id,booked_on,client,goods\nJ-3," in moving
