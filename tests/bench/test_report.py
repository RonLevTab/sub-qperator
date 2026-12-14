from __future__ import annotations

import json
from typing import Any

from bench import report
from bench.names import desk_prefix, run_id
from sub_qperator.engine.prompt import PROMPT_VERSION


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


# --- the notices arms ---------------------------------------------------------------------------

NOTICE_ARMS = ("keyed_nomail", "keyed_search", "keyed_rules_chunked", "keyed_rules_whole")


def mailed(habit: float, ready: int, mails: int = 30, orders: int = 40) -> dict[str, Any]:
    return {**scored(habit, ready, orders=orders), "mails": mails}


def write_run(root, name: str, data: dict[str, Any], desk: str = "desk-v2r") -> None:
    folder = root / "results" / "runs"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{desk_prefix(desk)}{name}-test-csv-low-r1-p5.json").write_text(json.dumps(data), encoding="utf-8")


def test_notice_charts_show_the_arms_in_their_fixed_order():
    runs = {"keyed_rules_whole": mailed(0.9, 30), "keyed_nomail": mailed(0.5, 10), "keyed_rules_chunked": mailed(0.8, 20),
            "keyed_search": mailed(0.6, 16)}
    ready, habit = report.notice_charts(runs)
    assert [ready["id"], habit["id"]] == ["ready", "habit_accuracy"]
    assert ready["categories"] == habit["categories"] == list(report.SHORT.values())
    assert ready["series"][0]["values"] == [0.25, 0.4, 0.5, 0.75]
    assert habit["series"][0]["values"] == [0.5, 0.6, 0.8, 0.9]
    assert "30 notice mails (40 orders)" in ready["title"]


def test_notice_charts_leave_out_an_arm_with_no_run():
    ready, _ = report.notice_charts({"keyed_rules_whole": mailed(0.9, 30), "keyed_nomail": mailed(0.5, 10)})
    assert ready["categories"] == ["No mail", "Notices, whole mailbox"]


def test_notice_mails_prefer_the_copy_on_the_30_notice_mails(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "ROOT", tmp_path)
    write_run(tmp_path, "keyed_nomail", mailed(0.4, 1, mails=80))
    write_run(tmp_path, "keyed_nomail-n30", mailed(0.5, 2))
    write_run(tmp_path, "keyed_rules_whole", mailed(0.9, 3))
    found = report.notice_mails("desk-v2r", "test", 1, "csv", "low", "5")
    assert set(found) == {"keyed_nomail", "keyed_rules_whole"}
    assert found["keyed_nomail"]["ready"]["count"] == 2


def test_notice_mails_are_empty_when_the_arms_read_different_mails(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "ROOT", tmp_path)
    write_run(tmp_path, "keyed_nomail", mailed(0.4, 1, mails=80))
    write_run(tmp_path, "keyed_rules_whole", mailed(0.9, 3, mails=30))
    assert report.notice_mails("desk-v2r", "test", 1, "csv", "low", "5") == {}


def test_summary_draws_the_notice_charts_when_given_the_notice_mails(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "ROOT", tmp_path)
    runs = {"keyed_rules_whole": mailed(0.9, 30), "keyed": scored(0.6, 5)}
    focus = {"keyed_nomail": mailed(0.5, 10), "keyed_rules_whole": mailed(0.9, 30)}
    assert [c["id"] for c in report.summary(runs, {}, "keyed_rules_whole", focus=focus)["charts"]] == ["ready", "habit_accuracy"]
    assert [c["id"] for c in report.summary(runs, {}, "keyed_rules_whole")["charts"]] == ["depth", "ready"]
    assert [c["id"] for c in report.summary(runs, {}, "keyed_rules_whole", focus={})["charts"]] == ["depth", "ready"]


def test_the_arms_table_counts_each_arms_mails(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "ROOT", tmp_path)
    arms = {t["id"]: t for t in report.summary({"keyed_rules_whole": mailed(0.9, 30, mails=80)}, {}, "x")["tables"]}["arms"]
    assert arms["columns"][1] == "Mails" and arms["rows"][0][1] == 80


def test_the_tokens_tile_names_the_one_read_of_the_mailbox_for_the_notices_method(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "ROOT", tmp_path)
    runs = {"keyed_rules_whole": mailed(0.9, 30), "full": scored(0.7, 6)}
    tokens = {"keyed_rules_whole": 33_000, "full": 2_000_000}
    head = {h["label"]: h for h in report.summary(runs, tokens, "keyed_rules_whole")["headline"]}
    assert head["Tokens Savant reads per mail"] == {"label": "Tokens Savant reads per mail", "value": "33k",
                                                     "note": "plus one read of the whole mailbox for the notices"}
    head = {h["label"]: h for h in report.summary(runs, tokens, "full")["headline"]}
    assert head["Tokens Savant reads per mail"]["note"] == "the whole desk, one request"


def test_the_notices_tile_leads_the_headline_when_the_builds_are_written(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "ROOT", tmp_path)
    runs = {"keyed_rules_whole": mailed(0.9, 30)}
    assert report.summary(runs, {}, "keyed_rules_whole")["headline"][0]["label"].startswith("Fields the mail leaves out")
    builds = [
        {"build": "v2x whole low, run 1", "by_group": {"linked": "10 of 13", "single": "8 of 14"}, "notices": 32,
         "extra": 0, "calls": 1, "seconds": 200},
        {"build": "v2x whole low, run 2 (collapsed)", "by_group": {"linked": "1 of 13"}, "notices": 1,
         "extra": 0, "calls": 1, "seconds": 200},
        {"build": "v2x chunked, run 1", "by_group": {"linked": "2 of 13"}, "notices": 19, "extra": 3, "calls": 9,
         "seconds": 900},
        {"build": "v2r whole low", "by_group": {"single": "12 of 14"}, "notices": 27, "extra": 14, "calls": 1,
         "seconds": 256},
    ]
    (tmp_path / "results").mkdir()
    (tmp_path / "results" / "notices.json").write_text(json.dumps(builds), encoding="utf-8")
    out = report.summary(runs, {}, "keyed_rules_whole")
    assert out["headline"][0]["value"] == "10 of 13" and out["headline"][0]["note"] == "read in 128k parts: 2"
    table = out["tables"][0]
    assert table["id"] == "notices" and len(table["rows"]) == 4
    assert table["rows"][3] == ["v2r whole low", "12 of 14", "-", 27, 14, 1, 256]
