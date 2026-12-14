"""The desk's mailbox: read from JSONL, placed in the stable block, and the "notice" source."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date

from _support import field_answer, raw_json

from sub_qperator.desk import load_mailbox
from sub_qperator.engine.checks import quote
from sub_qperator.engine.prompt import SYSTEM, build_messages, mailbox_block, stable_block, stable_parts
from sub_qperator.engine.schema import order_schema
from sub_qperator.engine.shape import shape
from sub_qperator.types import SOURCES, Desk, FieldAnswer

BOX = [
    {"date": "2026-11-20T10:05", "from": "Ops <ops@desk.example>", "subject": "Key accounts", "text": "ACME01 is KA1 from 1 December."},
    {"date": "2026-10-02T08:00", "from": "Site <a@genk.example>", "subject": "Mega only", "text": "Mega trailers only from 1 December."},
]


def test_load_mailbox_sorts_by_date_and_skips_blank_lines(tmp_path) -> None:
    path = tmp_path / "mailbox.jsonl"
    path.write_text(json.dumps(BOX[0]) + "\n\n" + json.dumps(BOX[1]) + "\n", encoding="utf-8")
    assert [m["subject"] for m in load_mailbox(path)] == ["Mega only", "Key accounts"]


def test_load_mailbox_missing_file_is_empty(tmp_path) -> None:
    assert load_mailbox(tmp_path / "nope.jsonl") == []


def test_mailbox_block_lists_every_mail() -> None:
    block = mailbox_block(BOX)
    assert block.startswith("## The desk's mailbox: what it was sent besides orders (2 mails, oldest first)")
    assert "### 2026-11-20T10:05 | From: Ops <ops@desk.example> | Subject: Key accounts\nACME01 is KA1 from 1 December." in block
    assert "### 2026-10-02T08:00 | From: Site <a@genk.example> | Subject: Mega only\nMega trailers only" in block


def test_mailbox_sits_after_the_fields_before_the_directories(profile, desk) -> None:
    with_box = replace(desk, mailbox=BOX)
    parts = stable_parts(profile, with_box)
    sections = [s for s, _ in parts]
    assert sections[:3] == ["fields", "mailbox", "directories"]
    assert sections.count("mailbox") == 1
    assert parts[1][1] == mailbox_block(BOX)
    # the rest of the block is what it was without the mailbox
    assert [p for p in parts if p[0] != "mailbox"] == stable_parts(profile, desk)


def test_no_mailbox_keeps_the_old_layout(profile, desk, mail) -> None:
    bare = Desk(history=desk.history, directories=desk.directories)
    assert stable_block(profile, replace(desk, mailbox=[])) == stable_block(profile, bare)
    assert "mailbox" not in [s for s, _ in stable_parts(profile, bare)]
    assert build_messages(profile, bare, mail).cache_key == build_messages(profile, replace(bare, mailbox=[]), mail).cache_key


def test_mailbox_changes_the_cache_key_and_lands_in_the_stable_message(profile, desk, mail) -> None:
    req = build_messages(profile, replace(desk, mailbox=BOX), mail)
    assert "Mega trailers only from 1 December." in req.messages[1]["content"]
    assert "Mega trailers" not in req.messages[-1]["content"]
    assert req.cache_key != build_messages(profile, desk, mail).cache_key


def test_system_explains_notices() -> None:
    assert "mailbox" in SYSTEM and 'source "notice"' in SYSTEM


def test_notice_is_an_answer_source(profile) -> None:
    assert "notice" in SOURCES
    enum = order_schema(profile)["properties"]["office_code"]["properties"]["source"]["enum"]
    assert "notice" in enum


def test_notice_quote_outside_the_mail_is_no_flag(profile) -> None:
    office = profile.field("office_code")
    answer = FieldAnswer.model_validate(field_answer("GNT", "notice", "Gent handles all their orders"))
    assert quote(office, answer, "GNT", None, date(2026, 12, 1)) is None


def test_a_notice_value_survives_shaping_without_a_quote_flag(profile, desk, mail) -> None:
    quoted = "Gent handles all their orders from 1 December 2026"
    raw = raw_json(profile, office_code=field_answer("MIL", "notice", quoted, note="Operations, 2026-11-17"))
    reading = shape(profile, desk, mail, raw, build_messages(profile, desk, mail), effort="low")
    assert reading.error is None
    ex = reading.orders[0]
    assert ex.values["office_code"] == "MIL"
    codes = [f.code for f in ex.evidence["office_code"].flags]
    assert not {"quote_not_found", "quote_missing", "quote_disagrees", "no_source", "no_evidence"} & set(codes)
