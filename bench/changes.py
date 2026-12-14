"""What changed: the whole desk against search and chunks, scored on the habit changes the generator planted.

    uv run python -m bench.changes --arm whole     # one request per field over the whole history
    uv run python -m bench.changes --arm chunks    # the same question over 128k pieces, customers kept whole
    uv run python -m bench.changes --arm bm25      # the rows that best match the question, filled to 128k
    uv run python -m bench.changes --arm rows      # the whole history each time; every 4th customer, one row each
    uv run python -m bench.changes --arm check     # the chunks arm's finds, checked by the whole history per field
    uv run python -m bench.changes --score
"""

from __future__ import annotations

import argparse
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from bench.arms import CANDIDATES
from bench.run import RETRIEVAL_TOKENS, ROOT
from sub_qperator.desk import load_desk
from sub_qperator.engine.changes import VERSION, build_request, find_changes, question
from sub_qperator.engine.client import SubQClient, load_env
from sub_qperator.engine.limits import CHARS_PER_TOKEN, BudgetGuard, TokenGate
from sub_qperator.engine.pointer import Retriever, words
from sub_qperator.engine.prompt import sorted_history
from sub_qperator.profile import load_profile
from sub_qperator.types import Change, ChangeReport, Desk, Profile

KINDS = {"goods_rename": {"goods_description"}, "equipment_switch": {"equipment_type"},
         "weight_change": {"gross_weight_kg"}, "site_migration": {"load_site_code", "unload_site_code"},
         "reference_format": {"customer_reference"}, "department_change": {"department_code"}}
ARMS = ("whole", "chunks", "bm25", "rows", "check")
NEAR_DAYS = 14
GROUPS = 4

Task = tuple[str, str, Desk, list[str] | None]  # record name, field, the history it is asked over, the customers asked about


def folder(arm: str) -> Path:
    return ROOT / "runs" / f"changes-{arm}-v{VERSION}"


def fit(profile: Profile, desk: Desk, rows: list[dict[str, Any]], key: str) -> Desk:
    """The best-ranked rows that fit a 128k model with the question."""
    n = len(rows)
    while True:
        view = replace(desk, history=rows[:n])
        tokens = build_request(profile, view, key).est_tokens
        if tokens <= RETRIEVAL_TOKENS or n == 0:
            return view
        n = max(0, min(n - 1, int(n * RETRIEVAL_TOKENS / tokens * 0.99)))


def chunks(profile: Profile, desk: Desk) -> list[list[dict[str, Any]]]:
    """The history in pieces a 128k model holds, each customer in one piece unless it alone is bigger."""
    customer = profile.history.customer if profile.history else None
    room = int((RETRIEVAL_TOKENS - 4000) * CHARS_PER_TOKEN)  # the instructions, fields and question take the rest
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in sorted_history(profile, desk.history):
        groups.setdefault(str(row.get(customer)), []).append(row)
    pieces: list[list[dict[str, Any]]] = [[]]
    used = 0
    for rows in groups.values():
        size = sum(len(",".join(str(v) for v in r.values())) + 1 for r in rows)
        if used and used + size > room:
            pieces.append([])
            used = 0
        for row in rows:
            line = len(",".join(str(v) for v in row.values())) + 1
            if used + line > room:
                pieces.append([])
                used = 0
            pieces[-1].append(row)
            used += line
    longest = max(profile.watch or profile.keys, key=lambda k: len(question(profile, k)))
    return [q for p in pieces if p for q in _fitting(profile, desk, p, longest, customer)]


def _fitting(profile: Profile, desk: Desk, rows: list[dict[str, Any]], key: str,
             customer: str | None) -> list[list[dict[str, Any]]]:
    """The piece when its request fits; else split at the customer boundary nearest its middle, a customer's own
    rows only when it alone is too big."""
    if len(rows) < 2 or build_request(profile, replace(desk, history=rows), key).est_tokens <= RETRIEVAL_TOKENS:
        return [rows]
    bounds = [i for i in range(1, len(rows)) if rows[i].get(customer) != rows[i - 1].get(customer)]
    cut = min(bounds, key=lambda i: abs(i - len(rows) // 2)) if bounds else len(rows) // 2
    return _fitting(profile, desk, rows[:cut], key, customer) + _fitting(profile, desk, rows[cut:], key, customer)


def groups(profile: Profile, desk: Desk, n: int = GROUPS) -> list[list[str]]:
    """Every n-th customer in the history's order, so each question's customers are spread over the whole history."""
    customer = profile.history.customer if profile.history else None
    codes = list(dict.fromkeys(str(row.get(customer)) for row in sorted_history(profile, desk.history)))
    return [codes[i::n] for i in range(n)]


def candidates(source: str = "chunks") -> dict[str, list[dict[str, Any]]]:
    """Each field's changes another arm found, as the check arm hands them to the whole history."""
    by_field: dict[str, list[dict[str, Any]]] = {}
    for field, change in findings(source)[0]:
        by_field.setdefault(field, []).append(change.model_dump(mode="json"))
    return by_field


def tasks(arm: str, profile: Profile, desk: Desk) -> list[Task]:
    if arm == "check":
        found = candidates()
        return [(key, key, desk, None) for key in profile.watch if found.get(key)]
    if arm == "whole":
        return [(key, key, desk, None) for key in profile.watch]
    if arm == "rows":
        return [(f"{key}-r{i}", key, desk, g) for key in profile.watch for i, g in enumerate(groups(profile, desk))]
    if arm == "chunks":
        pieces = chunks(profile, desk)
        return [(f"{key}-{i:02d}", key, replace(desk, history=piece), None)
                for key in profile.watch for i, piece in enumerate(pieces)]
    retriever = Retriever(profile, desk)
    return [(key, key, fit(profile, desk, [retriever.rows[i] for i in retriever.index.top(words(question(profile, key)), CANDIDATES)], key), None)
            for key in profile.watch]


def run(arm: str, data: Path, workers: int, max_tokens: int, cap: str) -> None:
    profile = load_profile(ROOT / "profiles" / "road-freight.yaml")
    desk = load_desk(profile, data / "tables")
    out = folder(arm)
    out.mkdir(parents=True, exist_ok=True)
    todo = [t for t in tasks(arm, profile, desk) if not (out / f"{t[0]}.json").exists()]
    print(f"changes-{arm}: {len(todo)} requests to make", flush=True)
    gate = TokenGate(max_tokens=max_tokens, max_requests=workers)
    budget = BudgetGuard(ROOT / "runs" / "ledger.jsonl", cap_usd=Decimal(cap), free=os.environ.get("SUBQ_FREE") == "1")
    client, started = SubQClient(), time.monotonic()
    proposed = candidates() if arm == "check" else {}

    def one(task: Task) -> str:
        name, key, view, customers = task
        report, _, _ = find_changes(profile, view, key, client, gate=gate, budget=budget, customers=customers,
                                    rows=arm == "rows", candidates=proposed.get(key) if arm == "check" else None)
        record = {"arm": arm, "field": key, "name": name, "rows": len(view.history), "customers": customers,
                  "candidates": len(proposed.get(key, [])), "report": report.model_dump(mode="json")}
        (out / f"{name}.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
        u = report.usage
        return (f"{name}: {len(report.changes)} changes, prompt={u.prompt_tokens if u else 0} "
                f"{(u.latency_ms if u else 0) / 1000:.0f}s {report.error or 'ok'} (elapsed {time.monotonic() - started:.0f}s)")

    first, rest = (todo[:1], todo[1:]) if arm in ("whole", "rows", "check") else ([], todo)  # the first whole read warms the cache
    for task in first:
        print(one(task), flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for future in as_completed([pool.submit(one, t) for t in rest]):
            print(future.result(), flush=True)


def findings(arm: str) -> tuple[list[tuple[str, Change]], list[ChangeReport]]:
    """Every change an arm reported, once per field group, customer and new value."""
    reports = [ChangeReport.model_validate(json.loads(p.read_text(encoding="utf-8"))["report"])
               for p in sorted(folder(arm).glob("*.json"))]
    seen: set[tuple[str, str, str]] = set()
    out = []
    for report in reports:
        for c in report.changes:
            key = (group_of(report.field), c.customer_code, c.new.strip().casefold())
            if key not in seen:
                seen.add(key)
                out.append((report.field, c))
    return out, reports


def group_of(field: str) -> str:
    """A site that moves shows as a load or an unload site: one group, so one move counts once."""
    return next((kind for kind, fields in KINDS.items() if field in fields and len(fields) > 1), field)


def _same(a: str, b: str) -> bool:
    return a.strip().casefold() == b.strip().casefold()


def score(arm: str, planted: list[dict[str, Any]]) -> dict[str, Any]:
    found, reports = findings(arm)
    used: set[int] = set()
    per_kind: dict[str, dict[str, int]] = {k: {"planted": 0, "found": 0} for k in KINDS}
    values = days = 0
    for event in planted:
        kind = per_kind[event["kind"]]
        kind["planted"] += 1
        day = date.fromisoformat(event["day"])
        options = [(i, c) for i, (f, c) in enumerate(found)
                   if i not in used and f in KINDS[event["kind"]] and c.customer_code == event["customer"]]
        if not options:
            continue
        i, c = min(options, key=lambda o: (not _same(o[1].new, str(event["new"])), abs(((o[1].since or date.min) - day).days)))
        used.add(i)
        kind["found"] += 1
        values += event["kind"] == "reference_format" or _same(c.new, str(event["new"]))
        days += c.since is not None and abs((c.since - day).days) <= NEAR_DAYS
    n_found, n_planted = len(used), len(planted)
    usages = [r.usage for r in reports if r.usage]
    return {
        "arm": arm, "requests": len(reports), "planted": n_planted, "reported": len(found), "matched": n_found,
        "recall": n_found / n_planted if n_planted else 0, "precision": n_found / len(found) if found else 0,
        "new_value_right": values / n_found if n_found else 0, "day_within_14": days / n_found if n_found else 0,
        "per_kind": per_kind, "errors": sum(1 for r in reports if r.error),
        "prompt_tokens": sum(u.prompt_tokens for u in usages), "cached_tokens": sum(u.cached_tokens for u in usages),
        "output_tokens": sum(u.completion_tokens for u in usages), "cost_usd": float(sum(u.cost_usd for u in usages)),
        "latency_s": sum(u.latency_ms for u in usages) / 1000,
    }


def report_all(data: Path) -> None:
    planted = json.loads((data / "latent" / "habits.json").read_text(encoding="utf-8"))["drift"]
    results = [score(arm, planted) for arm in ARMS if folder(arm).exists()]
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "changes.json").write_text(json.dumps({"planted": len(planted), "arms": results}, indent=1), encoding="utf-8")
    for r in results:
        kinds = ", ".join(f"{k} {v['found']}/{v['planted']}" for k, v in r["per_kind"].items())
        print(f"{r['arm']}: found {r['matched']} of {r['planted']} planted ({r['recall']:.0%}), precision {r['precision']:.0%} "
              f"of {r['reported']} reported; new value right {r['new_value_right']:.0%}, day within {NEAR_DAYS} {r['day_within_14']:.0%}; "
              f"{r['requests']} requests, {r['prompt_tokens']:,} prompt tokens, ${r['cost_usd']:.2f} at list price, "
              f"{r['errors']} errors\n  {kinds}")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--arm", choices=ARMS)
    p.add_argument("--score", action="store_true")
    p.add_argument("--data", default="data/desk-v2")
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--max-tokens", type=int, default=4_650_000)
    p.add_argument("--cap", default="15")
    a = p.parse_args(argv)
    load_env(ROOT / ".env")
    if a.arm:
        run(a.arm, ROOT / a.data, a.workers, a.max_tokens, a.cap)
    if a.score:
        report_all(ROOT / a.data)


if __name__ == "__main__":
    main()
