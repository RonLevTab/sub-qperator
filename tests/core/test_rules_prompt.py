"""Prompt v10: the desk's notices sit in the moving part, after the cached block, so the cache does not move with them."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from sub_qperator.engine.prompt import PROMPT_VERSION, SYSTEM, build_messages, moving_parts, rules_block, stable_block
from sub_qperator.types import Rule

RULES = [
    Rule(id="R2", field="invoice_party_code", covers="customers", codes=["ACME01"], value="ACME02",
         starts=date(2026, 12, 15), mail="2026-11-20 | From: ops | Subject: Invoices", quote="Invoice Acme\n  to ACME02"),
    Rule(id="R1", field="equipment_type", covers="sites", codes=["GENK01", "MILAN02"], replaces="13.6 TAUTLINER",
         value="13.6 MEGA", starts=date(2026, 12, 1), ends=date(2027, 1, 31), quote="mega trailers only"),
]


def test_version_and_system_name_the_rules() -> None:
    assert PROMPT_VERSION == "11"
    assert "the desk's notices" in SYSTEM and "give its id in the note" in SYSTEM


def test_rules_block_is_a_table_sorted_by_start() -> None:
    block = rules_block(RULES, date(2026, 12, 1))
    assert block.startswith("## The desk's notices in force on 2026-12-01 or later (2)")
    lines = block.splitlines()
    head = lines.index("id,covers,codes,field,replaces,new value,from,until,mail,its words")
    assert lines[head + 1].startswith("R1,sites,GENK01 MILAN02,equipment_type,13.6 TAUTLINER,13.6 MEGA,2026-12-01,2027-01-31")
    assert lines[head + 2].startswith("R2,customers,ACME01,invoice_party_code,,ACME02,2026-12-15,,")
    assert lines[head + 2].endswith("Invoice Acme to ACME02")  # the quote on one line


def test_moving_parts_hold_the_rules_only_with_a_day(profile, desk) -> None:
    ruled = replace(desk, rules=RULES)
    assert [s for s, _ in moving_parts(profile, ruled, date(2026, 12, 1))] == ["rules"]
    assert moving_parts(profile, ruled) == []
    assert moving_parts(profile, desk, date(2026, 12, 1)) == []


def test_the_rules_are_in_the_moving_message_not_the_stable_one(profile, desk, mail) -> None:
    plain = build_messages(profile, desk, mail)
    ruled = build_messages(profile, replace(desk, rules=RULES), mail)
    assert ruled.cache_key == plain.cache_key
    assert ruled.messages[1] == plain.messages[1]
    assert stable_block(profile, replace(desk, rules=RULES)) == stable_block(profile, desk)
    assert "The desk's notices in force" not in ruled.messages[1]["content"]
    assert len(ruled.messages) == len(plain.messages) + 1
    moving = ruled.messages[2]["content"]
    assert moving == rules_block(RULES, mail.received_at.date())
    assert "notices in force on 2026-12-01" in moving  # the mail's own day
    assert "The desk's notices in force" not in ruled.messages[-1]["content"]
    assert ruled.moving_chars == {"rules": len(moving)}
    assert ruled.block_chars["moving"] == len(moving) and plain.block_chars["moving"] == 0


def test_rules_follow_the_other_moving_parts(profile, desk, mail) -> None:
    recent = [{"order_no": "O-200", "order_date": date(2026, 11, 30), "customer_code": "ACME01"}]
    req = build_messages(profile, replace(desk, rules=RULES, recent=recent), mail)
    moving = req.messages[2]["content"]
    assert moving.index("## Orders approved since") < moving.index("## The desk's notices in force")
