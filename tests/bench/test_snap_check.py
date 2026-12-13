"""Snap as a second opinion: the customer's candidates, the questions asked, and the tally of what it caught."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from bench import snap_check
from bench.snap_check import candidates, questions, report

REPO = Path(__file__).resolve().parents[2]
SITES = {"S1": "Site one", "S2": "Site two", "S3": "Site three"}
RUN = "v2-full_focus-test-csv-low-r1-p6"


def test_candidates_are_the_customers_sites_and_the_pick_when_the_directory_holds_them():
    rows = [{"load_site_code": "S2"}, {"load_site_code": "S1"}, {"load_site_code": "GONE"}, {"load_site_code": None}]
    assert candidates(rows, "load_site_code", "S3", SITES) == {"S1": "Site one", "S2": "Site two", "S3": "Site three"}
    assert candidates(rows, "load_site_code", "NOPE", SITES) == {"S1": "Site one", "S2": "Site two"}
    assert candidates([], "load_site_code", None, SITES) == {}


def test_a_question_with_one_option_is_not_asked():
    assert questions(0, 1, {"S1": "a"}, {"S2": "b"}, ["STEEL"]) == {}
    asked = questions(0, 1, {"S1": "a", "S2": "b"}, {"S3": "c"}, ["STEEL", "COILS"])
    assert set(asked) == {"load_site_code", "goods_description"}
    assert asked["goods_description"]["criteria"] == {"STEEL": None, "COILS": None}
    assert "the load the mail asks for" in asked["load_site_code"]["instructions"]


def test_a_mail_of_several_loads_names_which_one():
    asked = questions(1, 3, {"S1": "a", "S2": "b"}, {"S1": "a", "S3": "c"}, [])
    assert "load 2 of the 3 the mail asks for" in asked["unload_site_code"]["instructions"]
    assert asked["unload_site_code"]["criteria"] == {"S1": "a", "S3": "c"}


@pytest.fixture
def root(tmp_path: Path, monkeypatch) -> Path:
    (tmp_path / "profiles").mkdir()
    shutil.copy(REPO / "profiles" / "road-freight.yaml", tmp_path / "profiles")
    (tmp_path / "runs" / RUN).mkdir(parents=True)
    (tmp_path / "runs" / f"snap-check-{RUN}").mkdir()
    monkeypatch.setattr(snap_check, "ROOT", tmp_path)
    return tmp_path


def stored(root: Path, savant: dict, answers: dict, truth: dict, monkeypatch) -> dict:
    (root / "runs" / RUN / "m1.json").write_text(json.dumps({"reading": {"orders": [{"values": savant}]}}),
                                                 encoding="utf-8")
    (root / "runs" / f"snap-check-{RUN}" / "m1-0.json").write_text(json.dumps({"answers": answers}), encoding="utf-8")
    fields = {k: SimpleNamespace(expected=v) for k, v in truth.items()}
    monkeypatch.setattr(snap_check, "load_truth", lambda path: [SimpleNamespace(fields=fields)])
    monkeypatch.setattr(snap_check, "match", lambda profile, truths, predicted: [(truths[0], 0)])
    return report(RUN, root / "data")["fields"]


def test_report_counts_catches_and_false_flags_per_confidence(root: Path, monkeypatch):
    tally = stored(
        root,
        savant={"load_site_code": "S1", "unload_site_code": "S3", "goods_description": "STEEL"},
        answers={"load_site_code": {"choice": "S2", "confidence": 0.9},
                 "unload_site_code": {"choice": "S4", "confidence": 0.6}},
        truth={"load_site_code": "S1", "unload_site_code": "S4", "goods_description": "STEEL"},
        monkeypatch=monkeypatch,
    )
    load, unload, goods = tally["load_site_code"], tally["unload_site_code"], tally["goods_description"]
    assert (load["savant_right"], load["snap_right"], load["savant_wrong"]) == (1, 0, 0)
    assert {c: f["false_flags"] for c, f in load["flags"].items()} == {"0.0": 1, "0.5": 1, "0.8": 1}
    assert (unload["savant_wrong"], unload["snap_fixes"]) == (1, 1)
    assert {c: f["caught"] for c, f in unload["flags"].items()} == {"0.0": 1, "0.5": 1, "0.8": 0}
    assert goods["no_question"] == 1 and goods["savant_right"] == 1
    assert all(f == {"caught": 0, "false_flags": 0} for f in goods["flags"].values())
    saved = json.loads((root / "results" / f"snap-check-{RUN}.json").read_text(encoding="utf-8"))
    assert saved["fields"]["unload_site_code"] == unload


def test_a_field_with_no_true_value_is_not_counted(root: Path, monkeypatch):
    tally = stored(root, savant={"load_site_code": "S1"}, answers={},
                   truth={"load_site_code": " ", "unload_site_code": "", "goods_description": ""},
                   monkeypatch=monkeypatch)
    assert all(t["orders"] == 0 for t in tally.values())
