"""Build the desk's rulebook on a benchmark desk, and score it against the notices the desk was really sent.

    uv run python -m bench.rulebook --data data/desk-v2r --method whole --effort low       # one request
    uv run python -m bench.rulebook --data data/desk-v2r --method whole --history          # with every past order
    uv run python -m bench.rulebook --data data/desk-v2r --method chunked --workers 8      # 128k parts, then a merge
    uv run python -m bench.rulebook --score runs/rulebook-v2r-whole-low --data data/desk-v2r

A rule is found when its field, one of its codes and its new value are the notice's; right when it also starts on
the notice's day in the notice's state. A notice that was postponed is right when no rule in force stands for it.
A rule in force that matches no notice is a false rule: it would change orders no notice changed.
"""

from __future__ import annotations

import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
from typing import Any

from sub_qperator.desk import load_desk, load_mailbox
from sub_qperator.engine.client import RawAnswer, SubQClient, load_env
from sub_qperator.engine.limits import BudgetGuard, TokenGate
from sub_qperator.engine.pointer import BM25, words
from sub_qperator.engine.rulebook import _ask, build, build_chunked
from sub_qperator.fieldtypes import canonical
from sub_qperator.profile import load_profile
from sub_qperator.types import Desk, Rule, Rulebook

ROOT = Path(__file__).resolve().parents[1]
PART_CHARS = 330_000  # about 92k tokens of mail (3.6 characters a token), so a part and its answer fit 128k
MERGE_SITES = 300  # the sites a 128k merge lists beside the customers and the parts' rules
KIND_FIELD = {"dock": "equipment_type", "office": "office_code", "invoice": "invoice_party_code",
              "goods": "goods_description", "key_account": "department_code"}


def folder(data: Path, method: str, effort: str, history: bool) -> Path:
    name = data.name.replace("desk-", "")
    return ROOT / "runs" / f"rulebook-{name}-{method}{'-history' if history else ''}-{effort}"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="data/desk-v2r")
    parser.add_argument("--method", choices=["whole", "chunked"], default="whole")
    parser.add_argument("--effort", choices=["low", "high"], default="low")
    parser.add_argument("--history", action="store_true", help="every past order in the request too")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--cap", default="15")
    parser.add_argument("--score", help="score the rulebook in this folder instead of building one")
    args = parser.parse_args(argv)
    data = ROOT / args.data
    if args.score:
        print(json.dumps(score(load(ROOT / args.score), data), ensure_ascii=False, indent=1))
        return
    load_env(ROOT / ".env")
    profile = load_profile(ROOT / "profiles" / "road-freight.yaml")
    desk = load_desk(profile, data / "tables")
    desk.mailbox = load_mailbox(data / "mailbox" / "mailbox.jsonl")
    if not args.history:
        desk.history = []
    out = folder(data, args.method, args.effort, args.history)
    out.mkdir(parents=True, exist_ok=True)
    client = SubQClient()
    gate = TokenGate(max_tokens=4_900_000, max_requests=max(args.workers, 1))
    budget = BudgetGuard(ROOT / "runs" / "ledger.jsonl", cap_usd=Decimal(args.cap), free=os.environ.get("SUBQ_FREE") == "1")
    print(f"{out.name}: {len(desk.mailbox)} mails, history {len(desk.history)} rows", flush=True)
    if args.method == "whole":
        # with every past order the estimate passes the gate's 4.9M though SubQ counts about 3.8M: it goes alone
        book, raw, request = build(profile, desk, client, effort=args.effort, history=args.history,
                                   gate=None if args.history else gate, budget=budget)
        raws = [raw]
        print(f"~{request.est_tokens:,} tokens estimated", flush=True)
    else:
        def ask_parts(requests: list[Any]) -> list[RawAnswer]:
            print(f"{len(requests)} parts", flush=True)
            with ThreadPoolExecutor(max_workers=args.workers) as pool:
                return list(pool.map(lambda r: _ask(profile, r, client, args.effort, gate, budget), requests))
        book, raws = build_chunked(profile, desk, client, chars=PART_CHARS, effort=args.effort, gate=gate,
                                   budget=budget, ask_parts=ask_parts, narrow=lambda found: narrowed(desk, found))
    for i, raw in enumerate(raws):
        budget.record({"run_id": out.name, "call": i, **raw.usage, "error": raw.error})
    (out / "rulebook.json").write_text(book.model_dump_json(indent=1), encoding="utf-8")
    (out / "raw.json").write_text(json.dumps([r.__dict__ for r in raws], ensure_ascii=False, default=str), encoding="utf-8")
    usage = book.usage
    print(f"{len(book.rules)} rules, {sum(r.verified for r in book.rules)} verified, error={book.error}; "
          f"prompt={usage.prompt_tokens if usage else 0} cached={usage.cached_tokens if usage else 0} "
          f"out={usage.completion_tokens if usage else 0} {(usage.latency_ms if usage else 0) / 1000:.0f}s", flush=True)
    print(json.dumps(score(book, data), ensure_ascii=False, indent=1))


def narrowed(desk: Desk, found: list[dict[str, Any]], rows: int = MERGE_SITES) -> Desk:
    """The directories with only the sites the parts' rules name best (by their codes, quotes and places), as a
    short-context merge would look them up; customers and the other directories whole."""
    sites = desk.directories.get("sites", [])
    index = BM25([words(" ".join(str(v) for v in r.values())) for r in sites])
    query = words(" ".join(f"{' '.join(r['e_codes'])} {r['b_quote']} {r['a_mail']}" for r in found))
    named = {c for r in found for c in r["e_codes"]}
    keep = [s for s in sites if s.get("code") in named]
    for i in index.top(query, rows):
        if len(keep) >= rows:
            break
        if sites[i] not in keep:
            keep.append(sites[i])
    return Desk(history=[], directories={**desk.directories, "sites": keep})


def load(path: Path) -> Rulebook:
    return Rulebook.model_validate_json((path / "rulebook.json" if path.is_dir() else path).read_text(encoding="utf-8"))


def _same(a: Any, b: Any) -> bool:
    return str(canonical(a) or "").strip().casefold() == str(canonical(b) or "").strip().casefold()


def matches(rule: Rule, notice: dict[str, Any]) -> bool:
    codes = [notice["site"]] if notice.get("site") else [*notice.get("customers", []), *notice.get("countries", [])]
    return (rule.field == KIND_FIELD[notice["kind"]] and bool(set(rule.codes) & set(codes))
            and _same(rule.value, notice["new"]))


def score(book: Rulebook, data: Path) -> dict[str, Any]:
    notices = json.loads((data / "latent" / "notices.json").read_text(encoding="utf-8"))["rules"]
    shown = [r for r in book.rules if r.verified and r.state == "in_force"]  # what a reading after the last mail sees
    rows, right = [], 0
    for n in notices:
        hits = [r for r in book.rules if matches(r, n)]
        live = [r for r in hits if r in shown]
        if n["in_force"]:
            ok = any(r.starts is not None and r.starts.isoformat() == n["since"] for r in live)
        else:
            ok = not live
        right += ok
        rows.append({"notice": n["name"], "group": n.get("group", "single"), "in_force": n["in_force"], "since": n["since"], "found": bool(hits),
                     "right": ok, "rules": [f"{r.id} {r.state} {r.starts} {'verified' if r.verified else 'unverified'}" for r in hits]})
    false = [r for r in shown if not any(matches(r, n) for n in notices)]
    return {
        "method": book.method,
        "rules": len(book.rules),
        "verified": sum(r.verified for r in book.rules),
        "notices_right": f"{right} of {len(notices)}",
        "by_group": {g: f"{sum(r['right'] for r in rows if r['group'] == g)} of {sum(r['group'] == g for r in rows)}"
                     for g in sorted({r["group"] for r in rows})},
        "notices_found": f"{sum(r['found'] for r in rows)} of {len(notices)}",
        "false_rules": len(false),
        "false": [f"{r.id} {r.field} {r.covers} {' '.join(r.codes)} -> {r.value} from {r.starts} ({r.mail[:60]})" for r in false],
        "unverified": [f"{r.id} {[f.code for f in r.flags]}" for r in book.rules if not r.verified],
        "by_notice": rows,
        "calls": book.calls,
        "usage": book.usage.model_dump(mode="json") if book.usage else None,
        "error": book.error,
    }


if __name__ == "__main__":
    main()
