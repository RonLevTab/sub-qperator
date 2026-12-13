"""Run one arm over a split of the benchmark mails. Idempotent: a mail already answered is skipped.

uv run python -m bench.run --arm full --split dev --rep 1
uv run python -m bench.run --arm keyed --split test --rep 1     # needs the mail arm's run first (so does full_keyed)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from bench.arms import CANDIDATES, keyed, window
from bench.names import run_id
from bench.truth import load_truth
from contextdesk.desk import load_desk
from contextdesk.engine import read
from contextdesk.engine.client import LLMClient, SubQClient, load_env
from contextdesk.engine.limits import BudgetExceeded, BudgetGuard, TokenGate, cost_usd, estimate_tokens
from contextdesk.engine.pointer import POINTER_ROWS, Retriever, with_pointer
from contextdesk.engine.prompt import build_messages, stable_block
from contextdesk.mail import parse_mime
from contextdesk.profile import load_profile
from contextdesk.types import Desk, Mail, Profile

ROOT = Path(__file__).resolve().parents[1]
RETRIEVAL_TOKENS = 120_000  # a 128k model's window, less room for the answer
SCOPES = {
    "mail": "no past orders",
    "window60": "only the orders of the last 60 days; older orders exist",
    "window180": "only the orders of the last 180 days; older orders exist",
    "full": "every order the desk keyed",
    "full_dist": "every order the desk keyed",
    "full_focus": "every order the desk keyed",
    "full_keyed": "every order the desk keyed",
}
SELECTION = "a selection of the desk's orders chosen for this mail; other orders exist"
ARMS = ("mail", "window60", "window180", "bm25", "keyed", "oracle", "full", "full_dist", "full_focus", "full_keyed")
SHARED_PREFIX = {"mail", "window60", "window180", "full", "full_dist", "full_focus", "full_keyed"}
WINDOW_DAYS = {"window60": 60, "window180": 180}
RETRIEVED = {"bm25", "keyed", "oracle", "full_focus", "full_keyed"}

Keys = tuple[str | None, str | None, str | None]
Mails = list[tuple[Mail, dict[str, bytes]]]


def parse_args(argv: list[str] | None) -> argparse.Namespace:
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
    return parser.parse_args(argv)


def load_mails(data: Path, split: str, limit: int | None, ids: list[str] | None) -> Mails:
    out = []
    for path in sorted((data / "mails" / split).glob("*.eml")):
        if ids and path.stem not in ids:
            continue
        mail, blobs = parse_mime(path.read_bytes(), connector="bench")
        out.append((mail.model_copy(update={"id": path.stem}), blobs))
    return out[:limit] if limit else out


def keys_from_run(folder: Path, mail_id: str) -> list[Keys]:
    path = folder / f"{mail_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"keyed needs the mail arm's answer: {path}")
    orders = json.loads(path.read_text(encoding="utf-8"))["reading"]["orders"]
    return [
        (o["values"].get("customer_code"), o["values"].get("load_site_code"), o["values"].get("unload_site_code"))
        for o in orders
    ] or [(None, None, None)]


def keyed_rows(retriever: Retriever, keys: list[Keys], text: str) -> list[dict[str, Any]]:
    """Each order's keyed rows in turn, so every load of a mail gets its share of the window."""
    ranked = [keyed(retriever, *k, text, CANDIDATES) for k in dict.fromkeys(keys)]
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for i in range(max(len(r) for r in ranked)):
        for r in ranked:
            if i < len(r) and (no := str(r[i].get("order_no"))) not in seen:
                seen.add(no)
                rows.append(r[i])
    return rows


@dataclass
class Run:
    """One arm on one split: the desk, and what every mail of the arm shares."""

    args: argparse.Namespace
    rid: str
    data: Path
    profile: Profile
    desk: Desk
    shared: Desk | None
    stable: str | None
    retriever: Retriever | None

    @property
    def out(self) -> Path:
        return ROOT / "runs" / self.rid


def shared_desk(arm: str, desk: Desk) -> Desk | None:
    """The desk every mail of the arm reads in the cached prefix; None when each mail gets its own rows."""
    if arm not in SHARED_PREFIX:
        return None
    history = [] if arm == "mail" else desk.history
    if arm in WINDOW_DAYS:
        end = max((r.get("order_date") or date.min) for r in desk.history)
        history = window(desk, WINDOW_DAYS[arm], end)
    return replace(desk, history=history, history_scope=SCOPES[arm])


def prepare(args: argparse.Namespace) -> Run:
    data = ROOT / args.data
    profile = load_profile(ROOT / "profiles" / "road-freight.yaml")
    extra = [data / "distractors"] if args.arm == "full_dist" else []
    desk = load_desk(profile, data / "tables", extra=extra)
    shared = shared_desk(args.arm, desk)
    return Run(
        args=args,
        rid=run_id(args.arm, args.split, args.format, args.effort, args.rep, data.name),
        data=data,
        profile=profile,
        desk=desk,
        shared=shared,
        stable=stable_block(profile, shared, args.format) if shared is not None else None,
        retriever=Retriever(profile, desk) if args.arm in RETRIEVED else None,
    )


def desk_for(run: Run, mail: Mail) -> Desk:
    """The desk this mail is read against."""
    if run.args.arm == "full_focus":
        assert run.shared is not None and run.retriever is not None
        return with_pointer(run.shared, run.retriever, mail)
    if run.args.arm == "full_keyed":
        assert run.shared is not None and run.retriever is not None
        return replace(run.shared, pointer=keyed_from_mail_run(run, mail)[:POINTER_ROWS],
                       sender_records=run.retriever.sender_records(mail.sender_domain))
    if run.shared is not None:
        return run.shared
    return fit(run, retrieved(run, mail), mail)


def retrieved(run: Run, mail: Mail) -> list[dict[str, Any]]:
    """A retrieval arm's ranked rows for the mail."""
    args, retriever, text = run.args, run.retriever, mail.text()
    assert retriever is not None
    if args.arm == "bm25":
        return retriever.bm25(text, mail.sender_domain, CANDIDATES)
    if args.arm == "keyed":
        return keyed_from_mail_run(run, mail)
    truths = load_truth(run.data / "truth" / args.split / f"{mail.id}.json")
    return keyed_rows(retriever, [(t.customer_code, t.lane[0], t.lane[1]) for t in truths], text)


def keyed_from_mail_run(run: Run, mail: Mail) -> list[dict[str, Any]]:
    """Keyed search's ranked rows, keyed on what the mail arm's reading (same split, effort and version) found."""
    args, retriever = run.args, run.retriever
    assert retriever is not None
    mail_run = ROOT / "runs" / run_id("mail", args.split, args.format, args.effort, args.rep, run.data.name)
    return keyed_rows(retriever, keys_from_run(mail_run, mail.id), mail.text())


def fit(run: Run, rows: list[dict[str, Any]], mail: Mail) -> Desk:
    """Keep the best-ranked rows that fit a 128k model with everything else in the request."""
    n = len(rows)
    while True:
        view = replace(run.desk, history=rows[:n], history_scope=SELECTION)
        tokens = build_messages(run.profile, view, mail, history_format=run.args.format).est_tokens
        if tokens <= RETRIEVAL_TOKENS or n == 0:
            return view
        n = max(0, min(n - 1, int(n * RETRIEVAL_TOKENS / tokens * 0.99)))


def dry_run(run: Run, todo: Mails) -> None:
    if not todo:
        return
    sample = todo[0][0]
    request = build_messages(run.profile, desk_for(run, sample), sample, history_format=run.args.format,
                             stable=run.stable)
    tokens = request.est_tokens
    warm = cost_usd({"prompt_tokens": tokens, "cached_tokens": tokens, "completion_tokens": 8000})
    print(f"~{tokens:,} input tokens a mail; {len(todo)} mails; ~${warm * len(todo):.2f} warm at list price")


def read_one(run: Run, mail: Mail, blobs: dict[str, bytes], client: LLMClient, gate: TokenGate,
             budget: BudgetGuard) -> dict[str, Any]:
    """Read one mail, record its cost in the ledger and store the record: ``<id>.json``, or ``.error.json``."""
    view = desk_for(run, mail)
    started = time.strftime("%Y-%m-%dT%H:%M:%S")
    reading, _, request = read(run.profile, view, mail, client, effort=run.args.effort, blobs=blobs,
                               history_format=run.args.format, stable=run.stable, gate=gate, budget=budget)
    record = {
        "mail_id": mail.id,
        "run_id": run.rid,
        "arm": run.args.arm,
        "split": run.args.split,
        "format": run.args.format,
        "effort": run.args.effort,
        "rep": run.args.rep,
        "history_rows": len(view.history),
        "est_tokens": request.est_tokens,
        "started_at": started,
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "reading": reading.model_dump(mode="json"),
    }
    usage = reading.usage.model_dump(mode="json") if reading.usage else {}
    budget.record({"run_id": run.rid, "mail_id": mail.id, **usage, "error": reading.error})
    name = f"{mail.id}.json" if reading.error is None else f"{mail.id}.error.json"
    (run.out / name).write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    return record


def read_all(run: Run, todo: Mails, client: LLMClient, gate: TokenGate, budget: BudgetGuard) -> None:
    """The first mail alone when the arm shares a prefix, so the rest find it cached; then the rest in parallel."""
    done, total, started = 0, len(todo), time.monotonic()
    if todo and run.stable is not None:
        done += 1
        _progress(read_one(run, *todo[0], client, gate, budget), done, total, started)
        todo = todo[1:]
    with ThreadPoolExecutor(max_workers=run.args.workers) as pool:
        futures = [pool.submit(read_one, run, m, b, client, gate, budget) for m, b in todo]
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
                _progress(record, done, total, started)
        except KeyboardInterrupt:
            for f in futures:
                f.cancel()
            sys.exit(1)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    load_env(ROOT / ".env")
    free = os.environ.get("SUBQ_FREE", "") == "1"
    run = prepare(args)
    mails = load_mails(run.data, args.split, args.limit, args.ids)
    run.out.mkdir(parents=True, exist_ok=True)
    todo = [(m, b) for m, b in mails if not (run.out / f"{m.id}.json").exists()]
    print(f"{run.rid}: {len(mails)} mails, {len(todo)} to do, history {len(run.desk.history)} rows, free={free}",
          flush=True)
    if run.shared is not None and run.stable is not None:
        print(f"shared prefix: {len(run.shared.history)} rows, {len(run.stable):,} chars, "
              f"~{estimate_tokens(len(run.stable)):,} tokens", flush=True)
    if args.dry_run:
        dry_run(run, todo)
        return
    gate = TokenGate(max_tokens=args.max_tokens, max_requests=args.workers)
    budget = BudgetGuard(ROOT / "runs" / "ledger.jsonl", cap_usd=Decimal(args.cap), free=free)
    read_all(run, todo, SubQClient(), gate, budget)


def _progress(record: dict[str, Any], done: int, total: int, started: float) -> None:
    body = record["reading"]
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
