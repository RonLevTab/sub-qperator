"""Score runs against the truth, field by field, as typed values.

    uv run python -m bench.score full-dev-csv-low-r1-p1
    uv run python -m bench.score --compare keyed-test-csv-low-r1-p1 full-test-csv-low-r1-p1

Verdicts: OK, NEAR (written differently, no operator would edit it), WRONG, MISS (empty where the
truth has a value), SPURIOUS (filled where the truth is empty), NA (both empty). A decision is right
when OK, NEAR or NA; an edit when WRONG, MISS or SPURIOUS.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz

from bench.stats import bootstrap, mcnemar_exact, wilson
from bench.truth import TruthRecord
from contextdesk.fieldtypes import Unreadable, parse
from contextdesk.profile import load_profile
from contextdesk.types import FieldDef, Profile

ROOT = Path(__file__).resolve().parents[1]
RIGHT = {"OK", "NEAR", "NA"}
EDIT = {"WRONG", "MISS", "SPURIOUS"}
HOURS = {"load_time", "unload_time"}


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^0-9a-z]+", " ", text.casefold()).strip()


def _ref(text: str) -> str:
    return re.sub(r"[\s\-_./]+", "", text).upper().lstrip("0") or text.upper()


def verdict(f: FieldDef, got: Any, want: Any) -> str:
    if want is None:
        return "NA" if got is None else "SPURIOUS"
    if got is None:
        return "MISS"
    if f.type in ("code", "enum"):
        return "OK" if str(got).strip().upper() == str(want).strip().upper() else "WRONG"
    if f.type == "reference":
        if _ref(str(got)) == _ref(str(want)):
            return "OK"
        parts = lambda s: sorted(re.findall(r"[A-Z0-9]+", str(s).upper()))  # noqa: E731
        return "NEAR" if parts(got) == parts(want) else "WRONG"
    if f.type == "decimal":
        return "OK" if abs(Decimal(str(got)) - Decimal(str(want))) <= Decimal("0.05") else "WRONG"
    if f.type == "text":
        if _fold(str(got)) == _fold(str(want)):
            return "OK"
        return "NEAR" if fuzz.token_set_ratio(_fold(str(got)), _fold(str(want))) >= 90 else "WRONG"
    return "OK" if got == want else "WRONG"


@dataclass
class MailScore:
    mail_id: str
    verdicts: dict[str, str]
    basis: dict[str, str]
    challenges: list[str]
    flags: dict[str, list[str]] = field(default_factory=dict)
    sources: dict[str, str] = field(default_factory=dict)
    usage: dict[str, Any] = field(default_factory=dict)
    failed: bool = False

    def edits(self, keys: set[str] | None = None) -> int:
        return sum(1 for k, v in self.verdicts.items() if v in EDIT and (keys is None or k in keys))


def _typed(f: FieldDef, text: str) -> Any:
    try:
        return parse(f, text).value
    except Unreadable:
        return text


def score_mail(profile: Profile, truth: TruthRecord, record: dict[str, Any] | None) -> MailScore:
    order = profile.order_model()
    if record is None or record["extraction"].get("error"):
        values: dict[str, Any] = {}
        failed = True
        evidence: dict[str, Any] = {}
        usage: dict[str, Any] = {}
    else:
        values = order.model_validate(record["extraction"]["values"]).model_dump()
        evidence = record["extraction"].get("evidence", {})
        usage = record["extraction"].get("usage") or {}
        failed = False
    verdicts: dict[str, str] = {}
    basis: dict[str, str] = {}
    for f in profile.fields:
        t = truth.fields[f.key]
        want = _typed(f, t.expected) if t.expected.strip() else None
        verdicts[f.key] = verdict(f, values.get(f.key), want)
        basis[f.key] = t.basis
    return MailScore(
        mail_id=truth.mail_id,
        verdicts=verdicts,
        basis=basis,
        challenges=truth.challenges,
        flags={k: [fl["code"] for fl in v.get("flags", [])] for k, v in evidence.items()},
        sources={k: v.get("source", "") for k, v in evidence.items()},
        usage=usage,
        failed=failed,
    )


def load_run(run: str, data: Path) -> tuple[list[MailScore], dict[str, Any]]:
    folder = ROOT / "runs" / run
    if not folder.exists():
        raise SystemExit(f"no run {run}")
    meta: dict[str, Any] = {}
    records: dict[str, dict[str, Any]] = {}
    for path in folder.glob("*.json"):
        rec = json.loads(path.read_text(encoding="utf-8"))
        records[rec["mail_id"]] = rec if not path.name.endswith(".error.json") else records.get(rec["mail_id"], rec)
        meta = {k: rec[k] for k in ("arm", "split", "format", "effort", "rep")}
    profile = load_profile(ROOT / "profiles" / "road-freight.yaml")
    truths = [
        TruthRecord.model_validate_json(p.read_text(encoding="utf-8"))
        for p in sorted((data / "truth" / meta["split"]).glob("*.json"))
    ]
    scores = [score_mail(profile, t, records.get(t.mail_id)) for t in truths if t.mail_id in records]
    return scores, meta


def summarise(scores: list[MailScore], profile: Profile) -> dict[str, Any]:
    n = len(scores)
    core = {f.key for f in profile.fields} - HOURS
    mandatory = [f.key for f in profile.fields if f.required]
    out: dict[str, Any] = {"mails": n, "failed": sum(s.failed for s in scores)}

    per_field = {}
    for f in profile.fields:
        c = Counter(s.verdicts[f.key] for s in scores)
        filled_truth = c["OK"] + c["NEAR"] + c["WRONG"] + c["MISS"]
        per_field[f.key] = {
            "right": c["OK"] + c["NEAR"],
            "wrong": c["WRONG"],
            "empty": c["MISS"],
            "spurious": c["SPURIOUS"],
            "na": c["NA"],
            "scored": filled_truth,
            "rate": (c["OK"] + c["NEAR"]) / filled_truth if filled_truth else None,
            "mandatory": f.required,
        }
    out["fields"] = per_field

    def cell_rate(sample_scores: list[MailScore], bases: set[str], keys: set[str]) -> float:
        right = total = 0
        for s in sample_scores:
            for k in keys:
                if s.basis[k] in bases:
                    total += 1
                    right += s.verdicts[k] in RIGHT
        return right / total if total else 0.0

    by_id = {s.mail_id: s for s in scores}
    ids = list(by_id)

    def metric(name: str, fn) -> None:
        value = fn(scores)
        lo, hi = bootstrap(ids, lambda sample: fn([by_id[i] for i in sample])) if n > 1 else (value, value)
        out[name] = {"value": value, "lo": lo, "hi": hi}

    metric("habit_accuracy", lambda ss: cell_rate(ss, {"habit", "rule"}, core))
    metric("stated_accuracy", lambda ss: cell_rate(ss, {"mail", "directory"}, core))
    metric("all_core_accuracy", lambda ss: cell_rate(ss, {"mail", "directory", "habit", "rule", "none"}, core))
    metric("hours_accuracy", lambda ss: cell_rate(ss, {"mail", "directory", "habit", "rule", "none"}, HOURS))
    ready = sum(s.edits(core) == 0 for s in scores)
    pushable = sum(s.edits(set(mandatory)) == 0 for s in scores)
    out["ready"] = {"count": ready, "rate": ready / n if n else 0, "wilson": wilson(ready, n)}
    out["one_two_edits"] = sum(1 <= s.edits(core) <= 2 for s in scores)
    out["three_plus_edits"] = sum(s.edits(core) >= 3 for s in scores)
    out["pushable"] = {"count": pushable, "rate": pushable / n if n else 0, "wilson": wilson(pushable, n)}
    wrong_fills = sum(1 for s in scores for k in core if s.verdicts[k] in ("WRONG", "SPURIOUS"))
    out["wrong_fills_per_100"] = 100 * wrong_fills / n if n else 0
    dates = [f.key for f in profile.fields if f.type == "date"]
    out["invented_dates_per_100"] = 100 * sum(s.verdicts[k] == "SPURIOUS" for s in scores for k in dates) / n if n else 0

    tags: dict[str, list[MailScore]] = defaultdict(list)
    for s in scores:
        for t in s.challenges:
            tags[t].append(s)
    out["challenges"] = {
        t: {"n": len(ss), "habit_accuracy": cell_rate(ss, {"habit", "rule"}, core), "ready": sum(x.edits(core) == 0 for x in ss) / len(ss)}
        for t, ss in sorted(tags.items())
    }
    flags = Counter(code for s in scores for codes in s.flags.values() for code in codes)
    out["flags"] = dict(flags.most_common())
    lat = [s.usage.get("latency_ms", 0) / 1000 for s in scores if s.usage]
    if lat:
        out["latency_s"] = {"p50": statistics.median(lat), "p95": sorted(lat)[int(0.95 * (len(lat) - 1))]}
        for key in ("prompt_tokens", "cached_tokens", "completion_tokens", "reasoning_tokens"):
            out[f"mean_{key}"] = statistics.mean(s.usage.get(key, 0) for s in scores if s.usage)
        out["cost_usd_per_order"] = statistics.mean(float(s.usage.get("cost_usd", 0)) for s in scores if s.usage)
    return out


def compare(a: list[MailScore], b: list[MailScore], profile: Profile) -> dict[str, Any]:
    core = {f.key for f in profile.fields} - HOURS
    amap = {s.mail_id: s for s in a}
    bmap = {s.mail_id: s for s in b}
    ids = sorted(set(amap) & set(bmap))

    def habit(sample: list[str], m: dict[str, MailScore]) -> float:
        right = total = 0
        for i in sample:
            s = m[i]
            for k in core:
                if s.basis[k] in ("habit", "rule"):
                    total += 1
                    right += s.verdicts[k] in RIGHT
        return right / total if total else 0.0

    diff = habit(ids, bmap) - habit(ids, amap)
    lo, hi = bootstrap(ids, lambda sample: habit(sample, bmap) - habit(sample, amap))
    ready_a = {i for i in ids if amap[i].edits(core) == 0}
    ready_b = {i for i in ids if bmap[i].edits(core) == 0}
    return {
        "mails": len(ids),
        "habit_accuracy_diff": {"value": diff, "lo": lo, "hi": hi},
        "ready": {"a": len(ready_a), "b": len(ready_b), "only_a": len(ready_a - ready_b), "only_b": len(ready_b - ready_a),
                  "mcnemar_p": mcnemar_exact(len(ready_a - ready_b), len(ready_b - ready_a))},
    }


def print_summary(run: str, s: dict[str, Any]) -> None:
    pct = lambda x: f"{100 * x:.1f}%" if x is not None else "-"  # noqa: E731
    print(f"\n== {run}: {s['mails']} mails ({s['failed']} failed)")
    print(f"orders ready as they are: {s['ready']['count']}/{s['mails']} ({pct(s['ready']['rate'])}); "
          f"mandatory all right: {s['pushable']['count']} ({pct(s['pushable']['rate'])}); "
          f"1-2 edits {s['one_two_edits']}, 3+ edits {s['three_plus_edits']}")
    for name in ("habit_accuracy", "stated_accuracy", "all_core_accuracy", "hours_accuracy"):
        m = s[name]
        print(f"{name}: {pct(m['value'])} [{pct(m['lo'])}, {pct(m['hi'])}]")
    print(f"wrong fills per 100 orders: {s['wrong_fills_per_100']:.1f}; invented dates per 100: {s['invented_dates_per_100']:.1f}")
    print("field                  right  wrong  empty  spurious  rate")
    for key, f in sorted(s["fields"].items(), key=lambda kv: (not kv[1]["mandatory"], kv[0])):
        mark = "*" if f["mandatory"] else " "
        print(f"{mark}{key:<22}{f['right']:>5}  {f['wrong']:>5}  {f['empty']:>5}  {f['spurious']:>8}  {pct(f['rate'])}")
    if s.get("latency_s"):
        print(f"latency p50 {s['latency_s']['p50']:.0f}s p95 {s['latency_s']['p95']:.0f}s; prompt {s['mean_prompt_tokens']:,.0f} "
              f"(cached {s['mean_cached_tokens']:,.0f}), out {s['mean_completion_tokens']:,.0f}; ${s['cost_usd_per_order']:.4f}/order at list price")
    if s["challenges"]:
        print("challenge: n, habit accuracy, ready")
        for t, c in s["challenges"].items():
            print(f"  {t:<22}{c['n']:>4}  {pct(c['habit_accuracy'])}  {pct(c['ready'])}")
    print(f"flags: {s['flags']}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", nargs="*")
    parser.add_argument("--compare", nargs=2, metavar=("A", "B"))
    parser.add_argument("--data", default="data/desk-v1")
    args = parser.parse_args(argv)
    data = ROOT / args.data
    profile = load_profile(ROOT / "profiles" / "road-freight.yaml")
    results = ROOT / "results" / "runs"
    results.mkdir(parents=True, exist_ok=True)
    for run in args.runs:
        scores, meta = load_run(run, data)
        summary = summarise(scores, profile)
        summary["run"] = run
        summary["meta"] = meta
        (results / f"{run}.json").write_text(json.dumps(summary, indent=1, default=str), encoding="utf-8")
        print_summary(run, summary)
    if args.compare:
        a, _ = load_run(args.compare[0], data)
        b, _ = load_run(args.compare[1], data)
        c = compare(a, b, profile)
        d = c["habit_accuracy_diff"]
        print(f"\n{args.compare[1]} minus {args.compare[0]} on {c['mails']} mails: habit accuracy "
              f"{100 * d['value']:+.1f} points [{100 * d['lo']:+.1f}, {100 * d['hi']:+.1f}]; ready {c['ready']}")


if __name__ == "__main__":
    main()
