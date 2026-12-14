"""Cells a notice decides: their own accuracy, counted in all_core, compared between runs, printed only when there."""

from __future__ import annotations

from pathlib import Path

import pytest

from bench.score import MailScore, RunScores, compare, print_summary, summarise
from bench.truth import FieldTruth
from sub_qperator.profile import load_profile
from sub_qperator.types import Profile

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def profile() -> Profile:
    return load_profile(ROOT / "profiles" / "road-freight.yaml")


def score(profile: Profile, mail_id: str, notice: dict[str, str] | None = None, wrong: set[str] = frozenset()) -> MailScore:
    """An order whose every field is a right habit cell, but the notice cells given and the wrong ones."""
    keys = [f.key for f in profile.fields]
    basis = {k: "habit" for k in keys} | {k: "notice" for k in (notice or {})}
    verdicts = {k: "OK" for k in keys} | {k: "WRONG" for k in wrong} | dict(notice or {})
    return MailScore(mail_id=mail_id, verdicts=verdicts, basis=basis, challenges=["notice"] if notice else [])


def run(*scores: MailScore) -> RunScores:
    return RunScores(orders=list(scores), extra_orders={}, meta={})


def test_notice_basis_is_valid_truth() -> None:
    cell = FieldTruth.model_validate({"expected": "GNT", "basis": "notice", "stated": False})
    assert cell.basis == "notice"


def test_notice_accuracy_only_when_a_run_has_notice_cells(profile) -> None:
    plain = summarise(run(score(profile, "a"), score(profile, "b")), profile)
    assert "notice_accuracy" not in plain
    s = summarise(run(score(profile, "a", {"office_code": "OK"}), score(profile, "b", {"equipment_type": "WRONG"})), profile)
    assert s["notice_accuracy"]["value"] == pytest.approx(0.5)
    assert s["notice_accuracy"]["lo"] <= 0.5 <= s["notice_accuracy"]["hi"]


def test_notice_cells_are_not_habit_cells_but_count_in_all_core(profile) -> None:
    s = summarise(run(score(profile, "a", {"office_code": "WRONG"}), score(profile, "b")), profile)
    assert s["habit_accuracy"]["value"] == 1.0  # the wrong cell is a notice cell, not a habit one
    assert s["all_core_accuracy"]["value"] < 1.0
    core = len([f for f in profile.fields if f.key not in ("load_time", "unload_time")])
    assert s["all_core_accuracy"]["value"] == pytest.approx((2 * core - 1) / (2 * core))


def test_compare_adds_the_notice_diff_only_with_notice_cells(profile) -> None:
    a = run(score(profile, "a", {"office_code": "WRONG"}), score(profile, "b", {"equipment_type": "WRONG"}))
    b = run(score(profile, "a", {"office_code": "OK"}), score(profile, "b", {"equipment_type": "WRONG"}))
    c = compare(a, b, profile)
    assert c["notice_accuracy_diff"]["value"] == pytest.approx(0.5)
    assert c["habit_accuracy_diff"]["value"] == 0
    plain = compare(run(score(profile, "a")), run(score(profile, "a", wrong={"office_code"})), profile)
    assert "notice_accuracy_diff" not in plain


def test_print_summary_skips_a_missing_metric(profile, capsys) -> None:
    print_summary("plain", summarise(run(score(profile, "a"), score(profile, "b")), profile))
    out = capsys.readouterr().out
    assert "notice_accuracy" not in out and "habit_accuracy: 100.0%" in out
    print_summary("n", summarise(run(score(profile, "a", {"office_code": "OK"}), score(profile, "b")), profile))
    assert "notice_accuracy: 100.0%" in capsys.readouterr().out
