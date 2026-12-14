"""What changed, the rows arm: every 4th customer in each question, the whole history each time."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest

from bench.changes import GROUPS, groups, tasks
from sub_qperator.profile import load_profile
from sub_qperator.types import Desk, Profile

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def profile() -> Profile:
    return load_profile(ROOT / "profiles" / "road-freight.yaml")


@pytest.fixture
def desk() -> Desk:
    codes = ["C09", "C03", "C07", "C01", "C05", "C02", "C08", "C04", "C06", "C00"]
    rows = [{"order_no": f"ON-{i:04d}", "order_date": date(2026, 1, 1) + timedelta(days=i), "customer_code": c}
            for i, c in enumerate(codes * 2)]
    return Desk(history=rows, directories={})


def test_groups_interleave_every_4th_customer_in_the_history_order(profile: Profile, desk: Desk):
    out = groups(profile, desk)
    assert len(out) == GROUPS == 4
    assert out == [["C00", "C04", "C08"], ["C01", "C05", "C09"], ["C02", "C06"], ["C03", "C07"]]
    assert sorted(c for g in out for c in g) == sorted({r["customer_code"] for r in desk.history})


def test_the_rows_arm_asks_each_watched_field_four_times_over_the_whole_desk(profile: Profile, desk: Desk):
    out = tasks("rows", profile, desk)
    assert len(out) == len(profile.watch) * 4
    first = profile.watch[0]
    assert [t[0] for t in out[:4]] == [f"{first}-r{i}" for i in range(4)]
    assert all(view is desk and customers for _, _, view, customers in out)
    assert [t[3] for t in out[:4]] == groups(profile, desk)


@pytest.mark.parametrize("arm", ["whole", "chunks", "bm25"])
def test_other_arms_ask_about_every_customer(profile: Profile, desk: Desk, arm: str):
    assert all(customers is None for *_, customers in tasks(arm, profile, desk))
