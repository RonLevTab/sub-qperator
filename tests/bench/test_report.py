from __future__ import annotations

import json
from typing import Any

from bench import report
from bench.names import desk_prefix, run_id
from contextdesk.engine.prompt import PROMPT_VERSION


def scored(habit: float, ready: int, orders: int = 10, challenges: dict[str, float] | None = None, run: str = "r") -> dict[str, Any]:
    """The keys of a bench.score summary that report.summary reads."""
    return {
        "run": run,
        "orders": orders,
        "habit_accuracy": {"value": habit, "lo": habit - 0.1, "hi": habit + 0.05},
        "stated_accuracy": {"value": 0.9, "lo": 0.8, "hi": 0.95},
        "ready": {"count": ready, "rate": ready / orders},
        "pushable": {"count": ready, "rate": ready / orders},
        "wrong_fills_per_100": 3.0,
        "latency_s": {"p50": 41.0},
        "cost_usd_per_order": 0.0123,
        "fields": {
            "office_code": {"right": 9, "wrong": 1, "empty": 0, "spurious": 0, "rate": 0.9, "mandatory": False},
            "customer_code": {"right": 10, "wrong": 0, "empty": 0, "spurious": 0, "rate": 1.0, "mandatory": True},
        },
        "challenges": {t: {"n": 4, "habit_accuracy": v} for t, v in (challenges or {}).items()},
    }


def test_desk_v1_has_no_prefix():
    assert desk_prefix("desk-v1") == ""
    assert desk_prefix("desk-v2") == "v2-"
    assert run_id("full", "test", "csv", "low", 1) == f"full-test-csv-low-r1-p{PROMPT_VERSION}"
    assert run_id("full", "test", "csv", "low", 2, desk="desk-v2") == f"v2-full-test-csv-low-r2-p{PROMPT_VERSION}"


def test_summary_headlines_the_method(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "ROOT", tmp_path)
    runs = {
        "full_focus": scored(0.8, 7, challenges={"new_lane": 0.75, "rare": 0.5}, run="ff"),
        "keyed": scored(0.6, 5, challenges={"new_lane": 0.5}),
        "mail": scored(0.2, 1, challenges={"new_lane": 0.0, "rare": 0.25}),
        "full": scored(0.7, 6),
    }
    out = report.summary(runs, {"full_focus": 2_000_000, "keyed": 100_000, "mail": 5_000, "full": 2_000_000}, "full_focus")
    head = {h["label"]: h for h in out["headline"]}
    assert head["Fields the mail leaves out, filled right (whole desk + pointer)"]["value"] == "80%"
    assert head["Orders ready as they are"]["note"] == "7 of 10"
    assert head["Tokens Savant reads per mail"]["value"] == "2.00M"
    assert head["Best retrieval under 128k (same model)"]["value"] == "60%"
    tables = {t["id"]: t for t in out["tables"]}
    challenges = tables["challenges"]
    assert challenges["columns"] == ["Tag", "Orders", "Whole desk + pointer", "Retrieval (keyed)", "Mail only"]
    assert challenges["rows"] == [["new_lane", 4, "75%", "50%", "0%"], ["rare", 4, "50%", "-", "25%"]]
    assert [r[0] for r in tables["arms"]["rows"]] == ["Mail only", "Retrieval (keyed)", "Whole desk", "Whole desk + pointer"]
    assert tables["fields"]["rows"][0][0] == "* customer_code"
    assert tables["paired"]["rows"] == []


def test_summary_without_the_method_arm_is_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "ROOT", tmp_path)
    out = report.summary({"keyed": scored(0.6, 5)}, {"keyed": 100_000}, "full_focus")
    assert out["headline"] == []
    tables = {t["id"]: t for t in out["tables"]}
    assert tables["challenges"]["columns"] == ["Tag", "Orders"]
    assert tables["challenges"]["rows"] == tables["fields"]["rows"] == tables["paired"]["rows"] == []
    assert len(tables["arms"]["rows"]) == 1


def test_paired_reads_the_compare_files(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "ROOT", tmp_path)
    folder = tmp_path / "results" / "compare"
    folder.mkdir(parents=True)
    compare = {"a": "keyed", "habit_accuracy_diff": {"value": 0.123, "lo": 0.05, "hi": 0.2},
               "ready": {"only_a": 1, "only_b": 6, "mcnemar_p": 0.0625}}
    (folder / "ff-vs-keyed.json").write_text(json.dumps(compare), encoding="utf-8")
    (folder / "other-vs-keyed.json").write_text(json.dumps({**compare, "a": "wrong"}), encoding="utf-8")
    assert report.paired("ff") == [["keyed", "+12.3", "+5.0 to +20.0", "6 / 1", "0.062"]]
    assert report.paired("none") == []
