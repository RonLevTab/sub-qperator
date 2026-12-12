"""Run one arm over a split of the benchmark mails. Idempotent: a mail already answered is skipped.

uv run python -m bench.run --arm full --split dev --rep 1
uv run python -m bench.run --arm keyed --split test --rep 1     # needs the mail arm's run first
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from bench.arms import CANDIDATES, Retriever, window
from bench.names import run_id
from bench.truth import load_truth
from contextdesk.desk import load_desk
from contextdesk.engine import call_answered, shape
from contextdesk.engine.client import SubQClient, load_env
from contextdesk.engine.focus import focus_rows, sender
from contextdesk.engine.limits import BudgetExceeded, BudgetGuard, TokenGate, estimate_tokens
from contextdesk.engine.prompt import build_messages, stable_block
from contextdesk.engine.shape import PRICES
from contextdesk.mail import parse_mime
from contextdesk.profile import load_profile
from contextdesk.types import Desk, Mail

ROOT = Path(__file__).resolve().parents[1]
RETRIEVAL_TOKENS = 120_000  # a 128k model's window, less room for the answer
SCOPES = {
    "mail": "no past orders",
    "window60": "only the orders of the last 60 days; older orders exist",
    "window180": "only the orders of the last 180 days; older orders exist",
    "full": "every order the desk keyed",
    "full_dist": "every order the desk keyed",
    "full_focus": "every order the desk keyed",
}
SELECTION = "a selection of the desk's orders chosen for this mail; other orders exist"
ARMS = ("mail", "window60", "window180", "bm25", "keyed", "oracle", "full", "full_dist", "full_focus")
SHARED_PREFIX = {"mail", "window60", "window180", "full", "full_dist", "full_focus"}


def load_mails(data: Path, split: str, limit: int | None, ids: list[str] | None) -> list[tuple[Mail, dict[str, bytes]]]:
    out = []
    for path in sorted((data / "mails" / split).glob("*.eml")):
        if ids and path.stem not in ids:
            continue
        mail, blobs = parse_mime(path.read_bytes(), connector="bench")
        out.append((mail.model_copy(update={"id": path.stem}), blobs))
    return out[:limit] if limit else out


Keys = tuple[str | None, str | None, str | None]


def orders_of(record: dict[str, Any]) -> list[dict[str, Any]]:
    """The orders a stored run record holds, in either record shape."""
    if "reading" in record:
        return record["reading"]["orders"]
    return [record["extraction"]] if record["extraction"].get("values") else []


def keys_from_run(folder: Path, mail_id: str) -> list[Keys]:
    path = folder / f"{mail_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"keyed needs the mail arm's answer: {path}")
    orders = orders_of(json.loads(path.read_text(encoding="utf-8")))
    return [
        (o["values"].get("customer_code"), o["values"].get("load_site_code"), o["values"].get("unload_site_code"))
        for o in orders
    ] or [(None, None, None)]


def keyed_rows(retriever: Retriever, keys: list[Keys], text: str) -> list[dict[str, Any]]:
    """Each order's keyed rows in turn, so every load of a mail gets its share of the window."""
    ranked = [retriever.keyed(*k, text, CANDIDATES) for k in dict.fromkeys(keys)]
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for i in range(max(len(r) for r in ranked)):
        for r in ranked:
            if i < len(r) and (no := str(r[i].get("order_no"))) not in seen:
                seen.add(no)
                rows.append(r[i])
    return rows


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--arm", required=True, choices=ARMS)
    parser.add_argument("--split", default="dev", choices=["dev", "test"])
    parser.add_argument("--format", default="csv", choices=["csv", "jsonl", "grouped"])
    parser.add_argument("--effort", default="low", choices=["low", "high", "max"])
    parser.add_argument("--rep", type=int, default=1)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--ids", nargs="*")
    parser.add_argument("--data", default="data/desk-v1")
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument("--cap", default="15")
    parser.add_argument("--max-tokens", type=int, default=4_700_000, help="input tokens in flight (SubQ allows 5M)")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    load_env(ROOT / ".env")
    free = os.environ.get("SUBQ_FREE", "") == "1"
    data = ROOT / args.data
    profile = load_profile(ROOT / "profiles" / "road-freight.yaml")
    extra = [data / "distractors"] if args.arm == "full_dist" else []
    desk = load_desk(profile, data / "tables", extra=extra)
    end = max((r.get("order_date") or date.min) for r in desk.history)
    mails = load_mails(data, args.split, args.limit, args.ids)
    rid = run_id(args.arm, args.split, args.format, args.effort, args.rep, data.name)
    out = ROOT / "runs" / rid
    out.mkdir(parents=True, exist_ok=True)
    todo = [(m, b) for m, b in mails if not (out / f"{m.id}.json").exists()]
    print(f"{rid}: {len(mails)} mails, {len(todo)} to do, history {len(desk.history)} rows, free={free}", flush=True)

    shared_desk: Desk | None = None
    stable: str | None = None
    if args.arm in SHARED_PREFIX:
        history = {
            "mail": [],
            "window60": window(desk, 60, end),
            "window180": window(desk, 180, end),
            "full": desk.history,
            "full_dist": desk.history,
            "full_focus": desk.history,
        }[args.arm]
        shared_desk = replace(desk, history=history, history_scope=SCOPES[args.arm])
        stable = stable_block(profile, shared_desk, args.format)
        print(
            f"shared prefix: {len(history)} rows, {len(stable):,} chars, ~{estimate_tokens(len(stable)):,} tokens",
            flush=True,
        )
    retriever = Retriever(profile, desk) if args.arm in ("bm25", "keyed", "oracle", "full_focus") else None
    mail_run = ROOT / "runs" / run_id("mail", args.split, args.format, args.effort, args.rep, data.name)

    def desk_for(mail: Mail) -> Desk:
        if args.arm == "full_focus":
            assert shared_desk is not None and retriever is not None
            return replace(
                shared_desk,
                focus=focus_rows(retriever, mail.text(), mail.sender_domain),
                sender=sender(retriever, mail.sender_domain),
            )
        if shared_desk is not None:
            return shared_desk
        assert retriever is not None
        text = mail.text()
        if args.arm == "bm25":
            rows = retriever.bm25(text, mail.sender_domain, CANDIDATES)
        elif args.arm == "keyed":
            rows = keyed_rows(retriever, keys_from_run(mail_run, mail.id), text)
        else:
            truths = load_truth(data / "truth" / args.split / f"{mail.id}.json")
            rows = keyed_rows(retriever, [(t.customer_code, t.lane[0], t.lane[1]) for t in truths], text)
        return fit(rows, mail)

    def fit(rows: list[dict[str, Any]], mail: Mail) -> Desk:
        """Keep the best-ranked rows that fit a 128k model with everything else in the request."""
        n = len(rows)
        while True:
            view = replace(desk, history=rows[:n], history_scope=SELECTION)
            tokens = estimate_tokens(
                sum(build_messages(profile, view, mail, history_format=args.format).block_chars.values())
            )
            if tokens <= RETRIEVAL_TOKENS or n == 0:
                return view
            n = max(0, min(n - 1, int(n * RETRIEVAL_TOKENS / tokens * 0.99)))

    if args.dry_run:
        sample = todo[0][0] if todo else None
        if sample is not None:
            req = build_messages(profile, desk_for(sample), sample, history_format=args.format, stable=stable)
            tokens = estimate_tokens(sum(req.block_chars.values()))
            per_call = (Decimal(tokens) * PRICES["cached"] + Decimal(8000) * PRICES["output"]) / Decimal(1_000_000)
            print(
                f"~{tokens:,} input tokens a mail; {len(todo)} mails; ~${per_call * len(todo):.2f} warm at list price"
            )
        return

    client = SubQClient()
    gate = TokenGate(max_tokens=args.max_tokens, max_requests=args.workers)
    budget = BudgetGuard(ROOT / "runs" / "ledger.jsonl", cap_usd=Decimal(args.cap), free=free)

    def one(mail: Mail, blobs: dict[str, bytes]) -> dict[str, Any]:
        view = desk_for(mail)
        request = build_messages(profile, view, mail, history_format=args.format, blobs=blobs, stable=stable)
        tokens = estimate_tokens(sum(request.block_chars.values()))
        worst = (Decimal(tokens) * PRICES["input"] + Decimal(32000) * PRICES["output"]) / Decimal(1_000_000)
        budget.check(worst)
        gate.acquire(tokens)
        started = time.strftime("%Y-%m-%dT%H:%M:%S")
        try:
            raw = call_answered(profile, request, client, effort=args.effort)
        finally:
            gate.release(tokens)
        reading = shape(profile, view, mail, raw, request, effort=args.effort)
        record = {
            "mail_id": mail.id,
            "run_id": rid,
            "arm": args.arm,
            "split": args.split,
            "format": args.format,
            "effort": args.effort,
            "rep": args.rep,
            "history_rows": len(view.history),
            "est_tokens": tokens,
            "started_at": started,
            "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "reading": reading.model_dump(mode="json"),
        }
        usage = reading.usage.model_dump(mode="json") if reading.usage else {}
        budget.record({"run_id": rid, "mail_id": mail.id, **usage, "error": reading.error})
        if reading.error is None:
            (out / f"{mail.id}.json").write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
        else:
            (out / f"{mail.id}.error.json").write_text(
                json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8"
            )
        return record

    done = 0
    started = time.monotonic()
    if todo and stable is not None:
        first = one(*todo[0])
        done += 1
        _progress(first, done, len(todo), started)
        todo = todo[1:]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(one, m, b) for m, b in todo]
        try:
            for future in as_completed(futures):
                try:
                    record = future.result()
                except BudgetExceeded as exc:
                    print(f"budget: {exc}", flush=True)
                    for f in futures:
                        f.cancel()
                    break
                done += 1
                _progress(record, done, len(todo) + (1 if stable is not None else 0), started)
        except KeyboardInterrupt:
            for f in futures:
                f.cancel()
            sys.exit(1)


def _progress(record: dict[str, Any], done: int, total: int, started: float) -> None:
    body = record.get("reading") or record["extraction"]
    usage = body.get("usage") or {}
    err = body.get("error")
    print(
        f"[{done}/{total}] {record['mail_id']} prompt={usage.get('prompt_tokens')} cached={usage.get('cached_tokens')} "
        f"out={usage.get('completion_tokens')} {usage.get('latency_ms', 0) / 1000:.0f}s "
        f"{'ERROR ' + str(err)[:120] if err else 'ok'} (elapsed {time.monotonic() - started:.0f}s)",
        flush=True,
    )


if __name__ == "__main__":
    main()
