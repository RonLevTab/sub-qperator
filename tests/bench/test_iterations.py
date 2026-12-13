"""The page of every iteration, written from the scored results in results/."""

from __future__ import annotations

import json
from pathlib import Path

from bench import iterations


def write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def test_main_writes_every_section(tmp_path: Path, monkeypatch):
    results = tmp_path / "results"
    write(results / "runs" / "v2-full_focus-test-csv-low-r1-p6.json", {
        "mails": 80, "orders": 152, "habit_accuracy": {"value": 0.896, "lo": 0.797, "hi": 0.959},
        "ready": {"count": 86}, "wrong_fills_per_100": 52.6, "fields": {"goods_description": {"right": 138, "scored": 152}},
        "cost_usd_per_mail": 0.0356, "latency_s": {"p50": 173.2},
    })
    write(results / "runs" / "not-a-run-name.json", {})
    write(results / "changes.json", {"planted": 119, "arms": [{
        "arm": "whole", "requests": 7, "matched": 23, "planted": 119, "precision": 1.0, "new_value_right": 1.0,
        "day_within_14": 0.87, "errors": 0, "cost_usd": 0.6}]})
    write(results / "planted-r.json", {"run": "r", "defects": {
        "a code no directory holds": {"planted": 10, "caught": 9, "expected": ["unknown_code"]},
        "a plausible habit of the same customer": {"planted": 4, "caught": 0, "expected": []}}})
    flags = {"0.0": {"caught": 3, "false_flags": 2}, "0.5": {"caught": 1, "false_flags": 0}}
    write(results / "snap-check-r.json", {"run": "r", "fields": {"load_site_code": {
        "orders": 50, "savant_right": 45, "snap_right": 40, "savant_wrong": 5, "flags": flags}}})
    (tmp_path / "docs").mkdir()
    monkeypatch.setattr(iterations, "ROOT", tmp_path)

    iterations.main()
    page = (tmp_path / "docs" / "iterations.md").read_text(encoding="utf-8")

    assert "## Order entry, desk-v2, test (80 mails)" in page and "## Order entry, desk-v1" not in page
    assert ("| 6 | post-hoc | whole desk + pointer | 80 | 89.6% [79.7%, 95.9%] | 86 of 152 | 52.6 | 138 of 152 | "
            "0.0356 | 173 s |") in page
    assert "| the whole desk, one request per field | 7 | 23 of 119 | 100% | 100% | 87% | 0 | 0.60 |" in page
    assert "## The code checks, tested with planted defects (r)" in page and "Caught: 9 of 10 (90.0%)" in page
    assert "| a plausible habit of the same customer | 4 | 0 | none: the reviewer |" in page
    assert "## Snap as a second opinion on r" in page
    assert "| load_site_code | 50 | 45 | 40 | 5 | 1 / 0 | 3 / 2 |" in page


def test_main_with_no_results_writes_only_the_versions(tmp_path: Path, monkeypatch):
    (tmp_path / "results" / "runs").mkdir(parents=True)
    (tmp_path / "docs").mkdir()
    monkeypatch.setattr(iterations, "ROOT", tmp_path)
    iterations.main()
    page = (tmp_path / "docs" / "iterations.md").read_text(encoding="utf-8")
    assert "## What each version changed" in page and "**desk-v2 version 7** (post-hoc)" in page
    assert "## Order entry" not in page and "## What changed" not in page and "Snap" not in page
