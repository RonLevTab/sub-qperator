from __future__ import annotations

import base64
from datetime import UTC, date, datetime

import pytest
from _support import history_row, make_mail

from sub_qperator.engine.prompt import (
    PROMPT_VERSION,
    SYSTEM,
    build_messages,
    part_chars,
    render_history,
    stable_block,
    stable_parts,
)
from sub_qperator.types import Attachment, Correction, Desk


def test_message_order_without_moving_block(profile, desk, mail) -> None:
    req = build_messages(profile, desk, mail)
    roles = [m["role"] for m in req.messages]
    assert roles == ["system", "user", "user"]
    assert req.messages[0]["content"] == SYSTEM
    assert req.messages[1]["content"] == stable_block(profile, desk)
    assert req.messages[-1]["content"].startswith("## The mail\n<<<MAIL\n")
    assert req.history_rows == 3
    assert req.block_chars["moving"] == 0


def test_moving_block_sits_between_stable_and_mail(profile, desk, mail) -> None:
    desk.recent = [history_row("O-200", date(2026, 11, 30), "ACME01", office_code="GNK")]
    desk.corrections = [
        Correction(order_no="O-101", field="office_code", model_value="MIL", human_value="GNK",
                   at=datetime(2026, 11, 10, tzinfo=UTC))
    ]
    req = build_messages(profile, desk, mail)
    assert [m["role"] for m in req.messages] == ["system", "user", "user", "user"]
    moving = req.messages[2]["content"]
    assert "## Orders approved since the history above (1)" in moving and "O-200" in moving
    assert "## Operator corrections" in moving and "MIL" in moving
    assert "<<<MAIL" in req.messages[3]["content"]


def test_stable_block_and_key_equal_for_two_mails(profile, desk) -> None:
    a = build_messages(profile, desk, make_mail(body="first order 08.12.2026"))
    b = build_messages(profile, desk, make_mail(body="another order 09.12.2026", id="m2", subject="Other"))
    assert a.messages[1]["content"].encode() == b.messages[1]["content"].encode()
    assert a.cache_key == b.cache_key
    assert a.cache_key.startswith("cd-")
    assert a.messages[-1] != b.messages[-1]


def test_changing_a_history_row_changes_the_key(profile, desk, mail) -> None:
    before = build_messages(profile, desk, mail).cache_key
    desk.history[0]["gross_weight_kg"] = 23000
    assert build_messages(profile, desk, mail).cache_key != before


def test_corrections_do_not_change_the_key(profile, desk, mail) -> None:
    before = build_messages(profile, desk, mail).cache_key
    desk.recent = [history_row("O-200", date(2026, 11, 30), "ACME01")]
    assert build_messages(profile, desk, mail).cache_key == before


def test_history_by_customer_newest_first(profile, desk) -> None:
    rows = [*desk.history, history_row("O-099", date(2026, 11, 9), "ACME01")]
    text = render_history(profile, rows, "csv")
    lines = text.splitlines()
    assert lines[0].startswith("order_no,order_date,customer_code,")
    # O-101 and O-099 share a day: the higher order key comes first
    assert [line.split(",")[0] for line in lines[1:]] == ["O-101", "O-099", "O-100", "O-050"]
    assert "2026-11-09" in lines[1]


def test_history_heading_says_grouped_newest_first(profile, desk) -> None:
    assert "(3 orders), grouped by customer, newest first\n" in stable_block(profile, desk)


@pytest.mark.parametrize("fmt", ["csv", "jsonl", "grouped"])
def test_every_format_has_every_order(profile, desk, fmt) -> None:
    text = stable_block(profile, desk, fmt)
    for row in desk.history:
        assert row["order_no"] in text
    assert "## History: orders, every order the desk keyed (3 orders)" in text


def test_grouped_format_groups_by_customer(profile, desk) -> None:
    text = render_history(profile, desk.history, "grouped")
    assert "### customer_code ACME01: 2 orders" in text
    assert "### customer_code BETA02: 1 orders" in text


def test_empty_history_says_so(profile, mail) -> None:
    text = stable_block(profile, Desk(history=[], directories={}))
    assert "No past orders are given for this mail." in text


def test_stable_block_lists_fields_and_directories(profile, desk) -> None:
    text = stable_block(profile, desk)
    assert text.startswith("## Fields\n")
    assert "customer_reference | Customer reference (mandatory) |" in text
    assert "| mail only |" in text
    assert "## Directory: customers" in text and "ACME01" in text


def test_attachments_become_file_parts_after_text(profile, desk) -> None:
    pdf, png = b"%PDF-1.4 fake", b"\x89PNG fake"
    atts = [
        Attachment(filename="order.pdf", content_type="application/pdf", size=len(pdf), sha256="p", to_model=True),
        Attachment(filename="shot.png", content_type="image/png", size=len(png), sha256="i", to_model=True),
        Attachment(filename="missing.pdf", content_type="application/pdf", size=1, sha256="gone", to_model=True),
        Attachment(filename="lines.csv", content_type="text/csv", size=3, sha256="c", text="a,b"),
    ]
    req = build_messages(profile, desk, make_mail(attachments=atts), blobs={"p": pdf, "i": png, "c": b"a,b"})
    parts = req.messages[-1]["content"]
    assert [p["type"] for p in parts] == ["text", "file", "image_url"]
    assert parts[1] == {"type": "file", "filename": "order.pdf", "file_data": base64.b64encode(pdf).decode()}
    assert parts[2]["image_url"]["url"] == "data:image/png;base64," + base64.b64encode(png).decode()


def test_note_and_previous_follow_the_mail(profile, desk, mail) -> None:
    previous = [{"customer_reference": "123"}, {"customer_reference": "456"}]
    req = build_messages(profile, desk, mail, note="The PO is wrong", previous=previous)
    tail = req.messages[-1]["content"]
    mail_at = tail.index("MAIL>>>")
    previous_at = tail.index("## Your previous reading of this mail")
    note_at = tail.index("## The operator's note on that reading\nThe PO is wrong")
    assert mail_at < previous_at < note_at
    assert '[{"customer_reference": "123"}, {"customer_reference": "456"}]' in tail
    assert tail.rstrip().endswith("Fill the orders this mail asks for.")


def test_a_note_without_a_previous_reading_is_on_the_mail(profile, desk, mail) -> None:
    tail = build_messages(profile, desk, mail, note="The PO is wrong").messages[-1]["content"]
    assert "## The operator's note on this mail\nThe PO is wrong" in tail and "previous reading" not in tail


def test_sections_add_up_to_their_blocks(profile, desk, mail) -> None:
    parts = stable_parts(profile, desk)
    assert [s for s, _ in parts] == ["fields", *["directories"] * len(profile.directories), "history"]
    sizes = part_chars(parts)
    assert sum(sizes.values()) + 2 * (len(parts) - 1) == len(stable_block(profile, desk))


def test_given_stable_text_is_used(profile, desk, mail) -> None:
    req = build_messages(profile, desk, mail, stable="PRE-BUILT")
    assert req.messages[1]["content"] == "PRE-BUILT"


def test_system_asks_for_several_orders() -> None:
    assert PROMPT_VERSION == "11"
    assert "several orders" in SYSTEM
    assert "answer them in the mail's order" in SYSTEM


def test_request_carries_the_listed_codes(profile, desk, mail) -> None:
    req = build_messages(profile, desk, mail)
    assert req.codes == {
        "customers": ["ACME01", "BETA02"], "sites": ["GENK01", "MILAN02"],
        "offices": ["GNK", "MIL"], "departments": ["BULK", "ROAD"],
    }


def test_history_heading_names_the_scope(profile, desk) -> None:
    desk.history_scope = "this customer's orders"
    assert "## History: orders, this customer's orders (3 orders)" in stable_block(profile, desk)


def test_pointer_after_corrections_before_mail_outside_the_cache(profile, desk, mail) -> None:
    plain = build_messages(profile, desk, mail)
    desk.corrections = [
        Correction(order_no="O-101", field="office_code", model_value="MIL", human_value="GNK",
                   at=datetime(2026, 11, 10, tzinfo=UTC))
    ]
    desk.pointer = [desk.history[1], desk.history[0]]
    req = build_messages(profile, desk, mail)
    moving = req.messages[2]["content"]
    heading = "## Other past orders like this mail (2)"
    assert moving.index("## Operator corrections") < moving.index(heading)
    assert heading not in req.messages[1]["content"]
    assert "<<<MAIL" in req.messages[3]["content"]
    assert req.messages[1]["content"] == plain.messages[1]["content"]
    assert req.cache_key == plain.cache_key


def test_pointer_alone_makes_a_moving_block(profile, desk, mail) -> None:
    desk.pointer = [desk.history[0]]
    req = build_messages(profile, desk, mail)
    assert [m["role"] for m in req.messages] == ["system", "user", "user", "user"]
    assert req.messages[2]["content"].startswith("## Other past orders like this mail (1)")
    assert "O-100" in req.messages[2]["content"]


def test_pointer_lists_a_customers_rows_newest_first(profile, desk, mail) -> None:
    desk.pointer = list(desk.history)
    moving = build_messages(profile, desk, mail).messages[2]["content"]
    assert moving.index("O-101") < moving.index("O-100") < moving.index("O-050")
