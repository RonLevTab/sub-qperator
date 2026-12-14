"""Score runs against the truth, order by order and field by field, as typed values.

    uv run python -m bench.score full-dev-csv-low-r1-p2
    uv run python -m bench.score --compare keyed-test-csv-low-r1-p2 full-test-csv-low-r1-p2

Verdicts: OK, NEAR (written differently, no operator would edit it), WRONG, MISS (empty where the
truth has a value), SPURIOUS (filled where the truth is empty), NA (both empty). A decision is right
when OK, NEAR or NA; an edit when WRONG, MISS or SPURIOUS. A mail's predicted orders are paired with
its true orders by the values that tell loads apart; a true order with no partner is missed (every
field scored empty), a predicted order with no partner is an extra order. Intervals resample mails.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz

from bench.stats import bootstrap, mcnemar_exact, wilson
from bench.truth import TruthRecord, load_truth
from sub_qperator.fieldtypes import Unreadable, parse
from sub_qperator.profile import load_profile
from sub_qperator.types import FieldDef, Profile

ROOT = Path(__file__).resolve().parents[1]
RIGHT = {"OK", "NEAR", "NA"}
EDIT = {"WRONG", "MISS", "SPURIOUS"}
HOURS = {"load_time", "unload_time"}
IDENTITY = ("customer_reference", "load_date", "load_site_code", "unload_site_code", "load_reference",
            "gross_weight_kg", "goods_description", "unload_date")


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^0-9a-z]+", " ", text.casefold()).strip()


def _ref(text: str) -> str:
    return re.sub(r"[\s\-_./]+", "", text).upper().lstrip("0") or text.upper()


def _parts(text: str) -> list[str]:
    return sorted(re.findall(r"[A-Z0-9]+", text.upper()))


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
        return "NEAR" if _parts(str(got)) == _parts(str(want)) else "WRONG"
    if f.type == "decimal":
        return "OK" if abs(Decimal(str(got)) - Decimal(str(want))) <= Decimal("0.05") else "WRONG"
    if f.type == "text":
        if _fold(str(got)) == _fold(str(want)):
            return "OK"
        return "NEAR" if fuzz.token_set_ratio(_fold(str(got)), _fold(str(want))) >= 90 else "WRONG"
    return "OK" if got == want else "WRONG"


@dataclass
class MailScore:
    """One true order of one mail, scored."""

    mail_id: str
    verdicts: dict[str, str]
    basis: dict[str, str]
    challenges: list[str]
    order_index: int = 0
    flags: dict[str, list[str]] = field(default_factory=dict)
    sources: dict[str, str] = field(default_factory=dict)
    usage: dict[str, Any] = field(default_factory=dict)
    failed: bool = False
    missed: bool = False

    def edits(self, keys: set[str] | None = None) -> int:
        return sum(1 for k, v in self.verdicts.items() if v in EDIT and (keys is None or k in keys))


@dataclass
class RunScores:
    orders: list[MailScore]
    extra_orders: dict[str, int]
    meta: dict[str, Any]


def _typed(f: FieldDef, text: str) -> Any:
    try:
        return parse(f, text).value
    except Unreadable:
        return text


def _want(profile: Profile, truth: TruthRecord) -> dict[str, Any]:
    out = {}
    for f in profile.fields:
        expected = truth.fields[f.key].expected
        out[f.key] = _typed(f, expected) if expected.strip() else None
    return out


def match(profile: Profile, truths: list[TruthRecord], predicted: list[dict[str, Any]]) -> list[tuple[TruthRecord, int | None]]:
    """Pair true and predicted orders greedily by how many identity values agree; position breaks ties."""
    by_key = {f.key: f for f in profile.fields}
    keys = [k for k in IDENTITY if k in by_key]
    wants = [_want(profile, t) for t in truths]
    pairs = []
    for ti, want in enumerate(wants):
        for pi, got in enumerate(predicted):
            agree = sum(verdict(by_key[k], got.get(k), want[k]) in ("OK", "NEAR") for k in keys if want[k] is not None)
            pairs.append((-agree, abs(ti - pi), ti, pi))
    pairs.sort()
    taken_t: dict[int, int] = {}
    taken_p: set[int] = set()
    for neg, _, ti, pi in pairs:
        if ti not in taken_t and pi not in taken_p and neg < 0:
            taken_t[ti] = pi
            taken_p.add(pi)
    return [(t, taken_t.get(i)) for i, t in enumerate(truths)]


def score_order(profile: Profile, truth: TruthRecord, order: dict[str, Any] | None, usage: dict[str, Any], failed: bool) -> MailScore:
    values = profile.order_model().model_validate(order["values"]).model_dump() if order else {}
    evidence = order.get("evidence", {}) if order else {}
    want = _want(profile, truth)
    return MailScore(
        mail_id=truth.mail_id,
        verdicts={f.key: verdict(f, values.get(f.key), want[f.key]) for f in profile.fields},
        basis={f.key: truth.fields[f.key].basis for f in profile.fields},
        challenges=truth.challenges,
        order_index=truth.order_index,
        flags={k: [fl["code"] for fl in v.get("flags", [])] for k, v in evidence.items()},
        sources={k: v.get("source", "") for k, v in evidence.items()},
        usage=usage,
        failed=failed,
        missed=not failed and order is None,
    )


def orders_of(record: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any], bool]:
    """A stored record's predicted orders, the call's usage, and whether the call failed (both record shapes)."""
    body = record.get("reading") or record["extraction"]
    failed = bool(body.get("error"))
    if "reading" in record:
        orders = [] if failed else body["orders"]
    else:
        orders = [] if failed else [body]
    return orders, body.get("usage") or {}, failed


def load_run(run: str, data: Path) -> RunScores:
    folder = ROOT / "runs" / run
    if not folder.exists():
        raise SystemExit(f"no run {run}")
    meta: dict[str, Any] = {}
    records: dict[str, dict[str, Any]] = {}
    for path in sorted(folder.glob("*.json"), key=lambda p: p.name.endswith(".error.json")):
        rec = json.loads(path.read_text(encoding="utf-8"))
        records.setdefault(rec["mail_id"], rec)
        meta = {k: rec[k] for k in ("arm", "split", "format", "effort", "rep")}
    profile = load_profile(ROOT / "profiles" / "road-freight.yaml")
    scores: list[MailScore] = []
    extra: dict[str, int] = {}
    for path in sorted((data / "truth" / meta["split"]).glob("*.json")):
        mail_id = path.stem
        if mail_id not in records:
            continue
        truths = load_truth(path)
        predicted, usage, failed = orders_of(records[mail_id])
        pairs = match(profile, truths, [o["values"] for o in predicted])
        scores += [score_order(profile, t, predicted[pi] if pi is not None else None, usage, failed) for t, pi in pairs]
        extra[mail_id] = max(0, len(predicted) - sum(pi is not None for _, pi in pairs))
    return RunScores(scores, extra, meta)


def _by_mail(scores: list[MailScore]) -> dict[str, list[MailScore]]:
    grouped: dict[str, list[MailScore]] = defaultdict(list)
    for s in scores:
        grouped[s.mail_id].append(s)
    return grouped


def cell_rate(scores: list[MailScore], bases: set[str], keys: set[str]) -> float:
    right = total = 0
    for s in scores:
        for k in keys:
            if s.basis[k] in bases:
                total += 1
                right += s.verdicts[k] in RIGHT
    return right / total if total else 0.0


def summarise(run: RunScores, profile: Profile) -> dict[str, Any]:
    scores = run.orders
    n = len(scores)
    mails = _by_mail(scores)
    core = {f.key for f in profile.fields} - HOURS
    mandatory = {f.key for f in profile.fields if f.required}
    out: dict[str, Any] = {
        "mails": len(mails),
        "orders": n,
        "failed": sum(s.failed for s in scores),
        "missed_orders": sum(s.missed for s in scores),
        "extra_orders": sum(run.extra_orders.values()),
        "order_count_right": sum(1 for m, ss in mails.items() if not any(x.missed for x in ss) and run.extra_orders.get(m, 0) == 0),
    }
    per_field = {}
    for f in profile.fields:
        c = Counter(s.verdicts[f.key] for s in scores)
        filled_truth = c["OK"] + c["NEAR"] + c["WRONG"] + c["MISS"]
        per_field[f.key] = {
            "right": c["OK"] + c["NEAR"], "wrong": c["WRONG"], "empty": c["MISS"], "spurious": c["SPURIOUS"], "na": c["NA"],
            "scored": filled_truth, "rate": (c["OK"] + c["NEAR"]) / filled_truth if filled_truth else None, "mandatory": f.required,
        }
    out["fields"] = per_field
    ids = list(mails)

    def metric(name: str, fn: Callable[[list[MailScore]], float]) -> None:
        value = fn(scores)
        lo, hi = bootstrap(ids, lambda sample: fn([s for i in sample for s in mails[i]])) if len(ids) > 1 else (value, value)
        out[name] = {"value": value, "lo": lo, "hi": hi}

    metric("habit_accuracy", lambda ss: cell_rate(ss, {"habit", "rule"}, core))
    metric("stated_accuracy", lambda ss: cell_rate(ss, {"mail", "directory"}, core))
    metric("all_core_accuracy", lambda ss: cell_rate(ss, {"mail", "directory", "habit", "rule", "notice", "none"}, core))
    if any(b == "notice" for sc in scores for b in sc.basis.values()):
        metric("notice_accuracy", lambda ss: cell_rate(ss, {"notice"}, core))
    metric("hours_accuracy", lambda ss: cell_rate(ss, {"mail", "directory", "habit", "rule", "none"}, HOURS))
    ready = sum(s.edits(core) == 0 for s in scores)
    pushable = sum(s.edits(mandatory) == 0 for s in scores)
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
    out["flags"] = dict(Counter(code for s in scores for codes in s.flags.values() for code in codes).most_common())
    usages = [ss[0].usage for ss in mails.values() if ss[0].usage]
    if usages:
        lat = sorted(u.get("latency_ms", 0) / 1000 for u in usages)
        out["latency_s"] = {"p50": statistics.median(lat), "p95": lat[int(0.95 * (len(lat) - 1))], "max": lat[-1]}
        # a cold call read most of its prompt uncached; a retried one includes the attempts before it
        cold = [u for u in usages if (u.get("cached_tokens") or 0) < (u.get("prompt_tokens") or 0) / 2]
        warm = [u for u in usages if u not in cold and (u.get("attempts") or 1) == 1]
        for name, group in (("cold", cold), ("warm_first_try", warm)):
            if group:
                out[f"latency_{name}_s"] = {"n": len(group), "p50": statistics.median(u.get("latency_ms", 0) / 1000 for u in group)}
        out["retried_calls"] = sum((u.get("attempts") or 1) > 1 for u in usages)
        for key in ("prompt_tokens", "cached_tokens", "completion_tokens", "reasoning_tokens"):
            out[f"mean_{key}"] = statistics.mean(u.get(key) or 0 for u in usages)
        out["cost_usd_per_mail"] = statistics.mean(float(u.get("cost_usd") or 0) for u in usages)
        out["cost_usd_per_order"] = out["cost_usd_per_mail"] * len(usages) / max(1, sum(len(mails[m]) for m in mails if mails[m][0].usage))
    return out


def compare(a: RunScores, b: RunScores, profile: Profile) -> dict[str, Any]:
    core = {f.key for f in profile.fields} - HOURS
    amap, bmap = _by_mail(a.orders), _by_mail(b.orders)
    ids = sorted(set(amap) & set(bmap))

    def habit(sample: list[str], m: dict[str, list[MailScore]], bases: frozenset[str] = frozenset({"habit", "rule"})) -> float:
        return cell_rate([s for i in sample for s in m[i]], set(bases), core)

    diff = habit(ids, bmap) - habit(ids, amap)
    lo, hi = bootstrap(ids, lambda sample: habit(sample, bmap) - habit(sample, amap))
    ready_a = {(s.mail_id, s.order_index) for i in ids for s in amap[i] if s.edits(core) == 0}
    ready_b = {(s.mail_id, s.order_index) for i in ids for s in bmap[i] if s.edits(core) == 0}
    notice = frozenset({"notice"})
    extra: dict[str, Any] = {}
    if any(b == "notice" for i in ids for sc in amap[i] for b in sc.basis.values()):
        nlo, nhi = bootstrap(ids, lambda sample: habit(sample, bmap, notice) - habit(sample, amap, notice))
        extra["notice_accuracy_diff"] = {"value": habit(ids, bmap, notice) - habit(ids, amap, notice), "lo": nlo, "hi": nhi}
    return {
        **extra,
        "mails": len(ids),
        "habit_accuracy_diff": {"value": diff, "lo": lo, "hi": hi},
        "ready": {"a": len(ready_a), "b": len(ready_b), "only_a": len(ready_a - ready_b), "only_b": len(ready_b - ready_a),
                  "mcnemar_p": mcnemar_exact(len(ready_a - ready_b), len(ready_b - ready_a))},
    }


def print_summary(run: str, s: dict[str, Any]) -> None:
    def pct(x: float | None) -> str:
        return f"{100 * x:.1f}%" if x is not None else "-"

    print(f"\n== {run}: {s['mails']} mails, {s['orders']} orders ({s['failed']} failed, {s['missed_orders']} missed, "
          f"{s['extra_orders']} extra; order count right on {s['order_count_right']} mails)")
    print(f"orders ready as they are: {s['ready']['count']}/{s['orders']} ({pct(s['ready']['rate'])}); "
          f"mandatory all right: {s['pushable']['count']} ({pct(s['pushable']['rate'])}); "
          f"1-2 edits {s['one_two_edits']}, 3+ edits {s['three_plus_edits']}")
    for name in ("habit_accuracy", "notice_accuracy", "stated_accuracy", "all_core_accuracy", "hours_accuracy"):
        if name not in s:
            continue
        m = s[name]
        print(f"{name}: {pct(m['value'])} [{pct(m['lo'])}, {pct(m['hi'])}]")
    print(f"wrong fills per 100 orders: {s['wrong_fills_per_100']:.1f}; invented dates per 100: {s['invented_dates_per_100']:.1f}")
    print("field                  right  wrong  empty  spurious  rate")
    for key, f in sorted(s["fields"].items(), key=lambda kv: (not kv[1]["mandatory"], kv[0])):
        mark = "*" if f["mandatory"] else " "
        print(f"{mark}{key:<22}{f['right']:>5}  {f['wrong']:>5}  {f['empty']:>5}  {f['spurious']:>8}  {pct(f['rate'])}")
    if s.get("latency_s"):
        print(f"latency p50 {s['latency_s']['p50']:.0f}s p95 {s['latency_s']['p95']:.0f}s; prompt {s['mean_prompt_tokens']:,.0f} "
              f"(cached {s['mean_cached_tokens']:,.0f}), out {s['mean_completion_tokens']:,.0f}; "
              f"${s['cost_usd_per_mail']:.4f}/mail, ${s['cost_usd_per_order']:.4f}/order at list price")
        parts = [f"{k[8:-2]} p50 {s[k]['p50']:.0f}s on {s[k]['n']}" for k in ("latency_cold_s", "latency_warm_first_try_s") if k in s]
        print(f"max {s['latency_s']['max']:.0f}s; {'; '.join(parts)}; {s['retried_calls']} calls needed another attempt")
    if s["challenges"]:
        print("challenge: n orders, habit accuracy, ready")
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
        scored = load_run(run, data)
        summary = summarise(scored, profile)
        summary["run"] = run
        summary["meta"] = scored.meta
        summary["data"] = args.data
        (results / f"{run}.json").write_text(json.dumps(summary, indent=1, default=str), encoding="utf-8")
        print_summary(run, summary)
    if args.compare:
        c = compare(load_run(args.compare[0], data), load_run(args.compare[1], data), profile)
        c.update(a=args.compare[0], b=args.compare[1])
        (ROOT / "results" / "compare").mkdir(parents=True, exist_ok=True)
        (ROOT / "results" / "compare" / f"{args.compare[1]}-vs-{args.compare[0]}.json").write_text(json.dumps(c, indent=1), encoding="utf-8")
        d = c["habit_accuracy_diff"]
        print(f"\n{args.compare[1]} minus {args.compare[0]} on {c['mails']} mails: habit accuracy "
              f"{100 * d['value']:+.1f} points [{100 * d['lo']:+.1f}, {100 * d['hi']:+.1f}]; ready {c['ready']}")
        if "notice_accuracy_diff" in c:
            n = c["notice_accuracy_diff"]
            print(f"notice fields {100 * n['value']:+.1f} points [{100 * n['lo']:+.1f}, {100 * n['hi']:+.1f}]")


if __name__ == "__main__":
    main()
