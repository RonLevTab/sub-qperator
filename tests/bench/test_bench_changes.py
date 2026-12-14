"""What changed in the bench: the history cut into pieces a 128k model holds, and the planted changes scored."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from bench import changes
from bench.changes import chunks, findings, group_of, score
from bench.run import RETRIEVAL_TOKENS
from sub_qperator.engine.changes import build_request
from sub_qperator.profile import load_profile
from sub_qperator.types import Change, ChangeReport, Desk, Profile

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def profile() -> Profile:
    return load_profile(ROOT / "profiles" / "road-freight.yaml")


def row(profile: Profile, i: int, customer: str, filled: bool = True) -> dict[str, Any]:
    out: dict[str, Any] = {"order_no": f"ON-{i:06d}", "order_date": date(2025, 1, 1) + timedelta(days=i % 600),
                           "customer_code": customer}
    for key in profile.keys:
        out.setdefault(key, f"{key[:6].upper()}-{i % 97}" if filled else None)
    return out


def desk_of(profile: Profile, sizes: dict[str, int], filled: bool = True) -> Desk:
    rows, n = [], 0
    for customer, size in sizes.items():
        for _ in range(size):
            rows.append(row(profile, n, customer, filled))
            n += 1
    return Desk(history=rows, directories={})


def customers_in(piece: list[dict[str, Any]]) -> set[str]:
    return {r["customer_code"] for r in piece}


@pytest.mark.parametrize("filled", [True, False])
def test_every_row_once_and_every_piece_fits(profile: Profile, filled: bool):
    desk = desk_of(profile, {f"C{c:03d}": 150 for c in range(40)} | {"ZBIG": 3000}, filled)
    pieces = chunks(profile, desk)
    assert len(pieces) > 1
    assert sorted(r["order_no"] for p in pieces for r in p) == sorted(r["order_no"] for r in desk.history)
    for piece in pieces:
        for key in profile.watch:
            assert build_request(profile, replace(desk, history=piece), key).est_tokens <= RETRIEVAL_TOKENS


def test_a_small_customer_stays_in_one_piece_and_only_a_big_one_is_split(profile: Profile):
    desk = desk_of(profile, {f"C{c:03d}": 150 for c in range(40)} | {"ZBIG": 9000}, filled=False)
    pieces = chunks(profile, desk)
    holding = {c: sum(c in customers_in(p) for p in pieces) for c in {r["customer_code"] for r in desk.history}}
    assert holding.pop("ZBIG") > 1
    assert set(holding.values()) == {1}


def test_a_desk_that_fits_is_one_piece(profile: Profile):
    desk = desk_of(profile, {"A": 5, "B": 5})
    assert [len(p) for p in chunks(profile, desk)] == [10]


def change(customer: str, new: str, since: date | None, old: str = "x") -> dict[str, Any]:
    return Change(customer_code=customer, old=old, new=new, since=since).model_dump(mode="json")


def write(folder: Path, name: str, field: str, *found: dict[str, Any], error: str | None = None) -> None:
    report = ChangeReport(field=field, changes=found, error=error).model_dump(mode="json")
    (folder / f"{name}.json").write_text(json.dumps({"field": field, "report": report}), encoding="utf-8")


@pytest.fixture
def arm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "changes-chunks"
    folder.mkdir()
    monkeypatch.setattr(changes, "folder", lambda arm: folder)
    return folder


def event(kind: str, customer: str, new: str, day: str) -> dict[str, Any]:
    return {"kind": kind, "customer": customer, "new": new, "day": day}


def test_a_site_move_is_one_group_whichever_leg_reports_it():
    assert group_of("load_site_code") == group_of("unload_site_code") == "site_migration"
    assert group_of("department_code") == "department_code"


def test_findings_count_a_change_reported_in_two_pieces_once(arm: Path):
    write(arm, "department_code-00", "department_code", change("C1", "BULK", date(2026, 10, 15)))
    write(arm, "department_code-01", "department_code", change("C1", " bulk", date(2026, 10, 16)))
    write(arm, "load_site_code-00", "load_site_code", change("C5", "S9", None))
    write(arm, "unload_site_code-00", "unload_site_code", change("C5", "S9", None))
    found, reports = findings("chunks")
    assert len(reports) == 4
    assert [(f, c.customer_code) for f, c in found] == [("department_code", "C1"), ("load_site_code", "C5")]


def test_score_on_a_hand_made_set(arm: Path):
    write(arm, "department_code-00", "department_code", change("C1", "BULK", date(2026, 10, 15)))
    write(arm, "department_code-01", "department_code", change("C1", "BULK", date(2026, 10, 15)))
    write(arm, "equipment_type-00", "equipment_type", change("C3", "REEFER", date(2026, 5, 1)))
    write(arm, "gross_weight_kg-00", "gross_weight_kg", change("C4", "20000", date(2026, 6, 1)),
          change("C4", "24000", date(2026, 3, 2)))
    write(arm, "unload_site_code-00", "unload_site_code", change("C5", "S9", None))
    write(arm, "customer_reference-00", "customer_reference", change("C6", "PO-####", date(2026, 6, 1)))
    write(arm, "goods_description-00", "goods_description", error="HTTP 500")
    planted = [
        event("department_change", "C1", "BULK", "2026-10-01"),  # a hit, 14 days off
        event("goods_rename", "C2", "PAPER", "2026-04-01"),  # a miss
        event("weight_change", "C4", "20000", "2026-03-01"),  # two of one customer and kind:
        event("weight_change", "C4", "24000", "2026-09-01"),  # each takes the finding with its value
        event("site_migration", "C5", "S9", "2026-07-01"),  # reported on the unload leg
        event("reference_format", "C6", "####-##", "2026-06-01"),  # a reference's new value is not compared
    ]
    out = score("chunks", planted)
    assert (out["planted"], out["reported"], out["matched"], out["requests"], out["errors"]) == (6, 6, 5, 7, 1)
    assert out["recall"] == pytest.approx(5 / 6) and out["precision"] == pytest.approx(5 / 6)
    assert out["new_value_right"] == 1.0
    assert out["day_within_14"] == pytest.approx(2 / 5)  # C1 at 14 days and C6; the weights and the dayless site not
    assert out["per_kind"]["goods_rename"] == {"planted": 1, "found": 0}
    assert out["per_kind"]["weight_change"] == {"planted": 2, "found": 2}
    assert out["per_kind"]["site_migration"] == {"planted": 1, "found": 1}


@pytest.mark.parametrize(("days", "near"), [(14, 1.0), (15, 0.0), (-14, 1.0), (-15, 0.0)])
def test_the_day_counts_within_fourteen_days(arm: Path, days: int, near: float):
    write(arm, "department_code", "department_code", change("C1", "BULK", date(2026, 10, 1) + timedelta(days=days)))
    assert score("chunks", [event("department_change", "C1", "BULK", "2026-10-01")])["day_within_14"] == near


def test_a_wrong_new_value_is_found_but_not_right(arm: Path):
    write(arm, "department_code", "department_code", change("C1", "PACKED", date(2026, 10, 1)))
    out = score("chunks", [event("department_change", "C1", "BULK", "2026-10-01")])
    assert out["matched"] == 1 and out["new_value_right"] == 0.0
