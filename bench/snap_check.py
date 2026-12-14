"""Snap as a second opinion on Savant's orders: does it disagree where Savant is wrong, and only there?

For each order of a stored run, one Snap Decisions call picks the load site and the unload site from the sites the
customer's past orders used, and the goods name from the customer's own names, with the mail and that customer's
past orders as its state; Savant's own pick is always among the options. No Savant call is made. Over the whole
directory of 1,494 sites Snap's top site had about 9% probability, so the candidates are the customer's.

    uv run python -m bench.snap_check --run v2-full_focus-test-csv-low-r1-p6 --data data/desk-v2
    uv run python -m bench.snap_check --run v2-full_focus-test-csv-low-r1-p6 --data data/desk-v2 --score
"""

from __future__ import annotations

import argparse
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import httpx

from bench.run import ROOT, load_mails
from bench.score import match, orders_of, verdict
from bench.truth import load_truth
from sub_qperator.desk import load_desk
from sub_qperator.engine.client import backoff, load_env, subq_url
from sub_qperator.engine.prompt import render_history
from sub_qperator.profile import load_profile
from sub_qperator.types import Desk, Profile

MODEL = "subq-snap-1.3"
FIELDS = ("load_site_code", "unload_site_code", "goods_description")
MAX_STATE_CHARS = 900_000  # with two site lists, well under Snap's 384k tokens
ATTEMPTS = 6
THRESHOLDS = (0.0, 0.5, 0.8)


def site_options(desk: Desk) -> dict[str, str]:
    return {str(s["code"]): f"{s['name']}, {s['street']}, {s['postcode']} {s['city']}, {s['country']}"
            for s in desk.directories["sites"]}


def customer_rows(profile: Profile, desk: Desk, code: str) -> list[dict[str, Any]]:
    return [r for r in desk.history if str(r.get(profile.history.customer)) == code]


def candidates(rows: list[dict[str, Any]], key: str, picked: Any, sites: dict[str, str]) -> dict[str, str]:
    codes = {str(r.get(key)) for r in rows if r.get(key)} | ({str(picked)} if picked else set())
    return {c: sites[c] for c in sorted(codes) if c in sites}


def questions(i: int, n: int, load: dict[str, str], unload: dict[str, str], goods: list[str]) -> dict[str, Any]:
    which = f"load {i + 1} of the {n} the mail asks for" if n > 1 else "the load the mail asks for"
    out: dict[str, Any] = {}
    if len(load) > 1:
        out["load_site_code"] = {"type": "choice", "criteria": load,
                                 "instructions": f"Where is {which} loaded? The desk's site for the loading place."}
    if len(unload) > 1:
        out["unload_site_code"] = {"type": "choice", "criteria": unload,
                                   "instructions": f"Where is {which} unloaded? The desk's site for the unloading place."}
    if len(goods) > 1:
        out["goods_description"] = {
            "type": "choice", "criteria": {g: None for g in goods},
            "instructions": f"What does the desk call the goods of {which}? The name this customer's past orders on "
                            "the same lane write, the newest name when it changed.",
        }
    return out


def ask(http: httpx.Client, url: str, body: dict[str, Any]) -> dict[str, Any]:
    response = http.post(url, json=body)
    for attempt in range(1, ATTEMPTS):
        if response.status_code != 429 and response.status_code < 500:
            break
        time.sleep(backoff(attempt, rate_limited=response.status_code == 429))
        response = http.post(url, json=body)
    response.raise_for_status()
    return response.json()


def check(run: str, data: Path, workers: int) -> None:
    profile = load_profile(ROOT / "profiles" / "road-freight.yaml")
    desk = load_desk(profile, data / "tables")
    sites = site_options(desk)
    split = "test" if "-test-" in run else "dev"
    mails = {m.id: m for m, _ in load_mails(data, split, None, None)}
    out = ROOT / "runs" / f"snap-check-{run}"
    out.mkdir(parents=True, exist_ok=True)
    http = httpx.Client(timeout=300, headers={"Authorization": f"Bearer {os.environ['SUBQ_API_KEY']}"})
    url = subq_url() + "/systemone"
    todo = []
    for path in sorted((ROOT / "runs" / run).glob("*.json")):
        orders, _, _ = orders_of(json.loads(path.read_text(encoding="utf-8")))
        for i, order in enumerate(orders):
            if not (out / f"{path.stem}-{i}.json").exists():
                todo.append((path.stem, i, len(orders), order["values"]))
    print(f"snap check of {run}: {len(todo)} orders to ask", flush=True)

    def one(task: tuple[str, int, int, dict[str, Any]]) -> str:
        mail_id, i, n, values = task
        customer = str(values.get("customer_code") or "")
        rows = customer_rows(profile, desk, customer)
        goods = sorted({str(r.get("goods_description")) for r in rows if r.get("goods_description")}
                       | ({str(values["goods_description"])} if values.get("goods_description") else set()))
        load = candidates(rows, "load_site_code", values.get("load_site_code"), sites)
        unload = candidates(rows, "unload_site_code", values.get("unload_site_code"), sites)
        state = f"{mails[mail_id].text()}\n\n## This customer's past orders at the desk, newest first\n"
        state += render_history(profile, rows, "csv")[:MAX_STATE_CHARS]
        asked = questions(i, n, load, unload, goods)
        started = time.monotonic()
        answers: dict[str, Any] = {}
        usage: dict[str, Any] = {}
        error = None
        if asked:
            try:
                reply = ask(http, url, {"model": MODEL, "state": state, "questions": asked})
                answers, usage = reply.get("answers", {}), reply.get("usage", {})
            except (httpx.HTTPError, ValueError) as exc:
                error = f"{type(exc).__name__}: {exc}"[:300]
        record = {"mail_id": mail_id, "order": i, "orders": n, "customer": customer,
                  "options": {"load": len(load), "unload": len(unload), "goods": len(goods)},
                  "latency_ms": int((time.monotonic() - started) * 1000), "usage": usage,
                  "savant": {k: values.get(k) for k in FIELDS}, "answers": answers, "error": error}
        if not error:
            (out / f"{mail_id}-{i}.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
        return f"{mail_id}#{i}: {error or 'ok'} ({record['latency_ms'] / 1000:.1f}s)"

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for future in as_completed([pool.submit(one, t) for t in todo]):
            print(future.result(), flush=True)


def report(run: str, data: Path) -> dict[str, Any]:
    profile = load_profile(ROOT / "profiles" / "road-freight.yaml")
    by_key = {f.key: f for f in profile.fields}
    split = "test" if "-test-" in run else "dev"
    out = ROOT / "runs" / f"snap-check-{run}"
    counts = ("orders", "savant_right", "snap_right", "savant_wrong", "snap_fixes", "no_question")
    tally: dict[str, dict[str, Any]] = {k: {**dict.fromkeys(counts, 0), "flags": {
        str(c): {"caught": 0, "false_flags": 0} for c in THRESHOLDS}} for k in FIELDS}
    for path in sorted((ROOT / "runs" / run).glob("*.json")):
        orders, _, _ = orders_of(json.loads(path.read_text(encoding="utf-8")))
        truths = load_truth(data / "truth" / split / path.name)
        for truth, pi in match(profile, truths, [o["values"] for o in orders]):
            if pi is None:
                continue
            rec_path = out / f"{path.stem}-{pi}.json"
            if not rec_path.exists():
                continue
            rec = json.loads(rec_path.read_text(encoding="utf-8"))
            for k in FIELDS:
                want = truth.fields[k].expected.strip() or None
                if want is None:
                    continue
                t = tally[k]
                t["orders"] += 1
                got = orders[pi]["values"].get(k)
                answer = rec["answers"].get(k)
                if answer is None:
                    t["no_question"] += 1
                    snap, confidence = got, 0.0  # one option only: nothing to pick, so it agrees
                else:
                    snap, confidence = answer.get("choice"), float(answer.get("confidence") or 0)
                ok = verdict(by_key[k], got, want) in ("OK", "NEAR")
                snap_ok = verdict(by_key[k], snap, want) in ("OK", "NEAR")
                differs = str(snap or "").strip().upper() != str(got or "").strip().upper()
                t["savant_right"] += ok
                t["snap_right"] += snap_ok
                t["savant_wrong"] += not ok
                t["snap_fixes"] += (not ok) and snap_ok
                for c in THRESHOLDS:
                    if differs and confidence >= c:
                        t["flags"][str(c)]["false_flags" if ok else "caught"] += 1
    result = {"run": run, "model": MODEL, "fields": tally}
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / f"snap-check-{run}.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    for k, t in tally.items():
        flags = "; ".join(f"confidence >= {c}: catches {f['caught']}, flags {f['false_flags']} right ones"
                          for c, f in t["flags"].items())
        print(f"{k}: {t['orders']} orders; Savant right {t['savant_right']}, Snap right {t['snap_right']}; "
              f"Savant wrong {t['savant_wrong']}, Snap has the right one on {t['snap_fixes']}; "
              f"no choice to make {t['no_question']}\n  {flags}")
    return result


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True)
    p.add_argument("--data", default="data/desk-v2")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--score", action="store_true")
    a = p.parse_args(argv)
    load_env(ROOT / ".env")
    if not a.score:
        check(a.run, ROOT / a.data, a.workers)
    report(a.run, ROOT / a.data)


if __name__ == "__main__":
    main()
