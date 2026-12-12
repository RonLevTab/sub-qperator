"""Probe Savant before the benchmark spends tokens: latency, characters per token, the strict schema,
the cache, parallel calls. Uses a throwaway filler desk (random rows), never the benchmark's desk.

    uv run python scripts/probe.py --rows 14000 --effort low --mails 2
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from contextdesk.engine.client import SubQClient, load_env  # noqa: E402
from contextdesk.engine.prompt import build_messages, stable_block  # noqa: E402
from contextdesk.engine.schema import answer_model, response_format  # noqa: E402
from contextdesk.profile import load_profile  # noqa: E402
from contextdesk.types import Desk, Mail  # noqa: E402

CITIES = [("BE", "Antwerpen", "2030"), ("BE", "Genk", "3600"), ("NL", "Venlo", "5928"), ("DE", "Duisburg", "47059"),
          ("DE", "Koeln", "50829"), ("FR", "Lyon", "69007"), ("IT", "Novara", "28100"), ("IT", "Verona", "37139"),
          ("PL", "Poznan", "61-001"), ("ES", "Zaragoza", "50197"), ("NL", "Tilburg", "5047"), ("FR", "Lille", "59000")]


def filler_desk(profile, rows: int, seed: int = 7) -> Desk:
    rng = random.Random(seed)
    customers = []
    for i in range(40):
        country, city, pc = rng.choice(CITIES)
        customers.append({"code": f"PRB{i:03d}", "name": f"Probe Customer {i} BV", "email_domain": f"probe{i}.example",
                          "street": f"Industrieweg {rng.randint(1, 200)}", "postcode": pc, "city": city, "country": country})
    sites = []
    for i in range(300):
        country, city, pc = rng.choice(CITIES)
        sites.append({"code": f"S{i:04d}", "name": f"Site {i} {city}", "street": f"Havenstraat {rng.randint(1, 99)}",
                      "postcode": pc, "city": city, "country": country, "active": "Y"})
    offices = [{"code": "ANR", "name": "Antwerp", "description": "Main office"}]
    departments = [{"code": d, "name": d, "description": d} for d in ("EXP", "IMP", "DOM", "XTR")]
    fields = {f.key: f for f in profile.fields}
    history = []
    start = date(2025, 6, 1)
    for n in range(rows):
        cust = rng.choice(customers)
        day = start + timedelta(days=rng.randint(0, 540))
        row = {"order_no": f"ON-{100000 + n}", "order_date": day, "customer_code": cust["code"],
               "invoice_party_code": cust["code"], "customer_reference": f"45{rng.randint(10**7, 10**8 - 1)}",
               "office_code": "ANR", "department_code": rng.choice(["EXP", "IMP", "DOM", "XTR"]),
               "load_indicator": "FTL", "equipment_type": rng.choice(fields["equipment_type"].values),
               "load_site_code": rng.choice(sites)["code"], "load_date": day + timedelta(days=1),
               "load_time": None, "load_reference": "", "unload_site_code": rng.choice(sites)["code"],
               "unload_date": day + timedelta(days=2), "unload_time": None, "unload_reference": "",
               "goods_description": rng.choice(["PVC GRANULES", "PASTA", "PAPER REELS", "STEEL COILS", "TILES"]),
               "product_group": rng.choice(fields["product_group"].values),
               "package_type": rng.choice(fields["package_type"].values), "package_count": rng.randint(1, 33),
               "gross_weight_kg": rng.choice([24000, 22000, 18500, 25000]), "loading_meters": 13.6}
        history.append(row)
    return Desk(history=history, directories={"customers": customers, "sites": sites, "offices": offices,
                                              "departments": departments})


def probe_mail(i: int) -> Mail:
    return Mail(
        id=f"probe-{i}",
        sender=f"Jan Peeters <j.peeters@probe{3 + i}.example>",
        to=["orders@desk.example"],
        subject=f"Transport order 4500{1234 + i}",
        received_at=datetime(2026, 12, 7, 9, 14, tzinfo=timezone.utc),
        body=(f"Hello,\n\nplease book one truck, loading Tuesday 08.12.2026 from 08:30 at Site 12, "
              f"unloading the next day. Our PO 4500{1234 + i}. 24.000 kg, 33 pallets.\n\nKind regards,\nJan"),
    )


def one_call(client, profile, desk, mail, effort, stable, history_format):
    request = build_messages(profile, desk, mail, history_format=history_format, stable=stable)
    raw = client.complete(request.messages, response_format=response_format(profile), effort=effort,
                          max_tokens=32000, cache_key=request.cache_key)
    valid, error, sample = False, raw.error, {}
    if raw.content:
        try:
            answer = answer_model(profile).model_validate_json(raw.content)
            valid = True
            sample = {k: getattr(answer, k).value for k in ("customer_code", "load_date", "gross_weight_kg", "equipment_type")}
        except Exception as exc:  # noqa: BLE001
            error = f"parse: {str(exc)[:300]}"
    chars = sum(request.block_chars.values())
    usage = raw.usage
    return {
        "mail": mail.id, "effort": effort, "history_rows": request.history_rows, "chars": chars,
        "prompt_tokens": usage.get("prompt_tokens"), "cached_tokens": usage.get("cached_tokens"),
        "completion_tokens": usage.get("completion_tokens"), "reasoning_tokens": usage.get("reasoning_tokens"),
        "chars_per_token": round(chars / usage["prompt_tokens"], 2) if usage.get("prompt_tokens") else None,
        "latency_s": round(raw.latency_ms / 1000, 1), "attempts": raw.attempts, "finish": raw.finish_reason,
        "valid": valid, "error": error, "sample": sample, "cache_key": request.cache_key,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=14000)
    parser.add_argument("--effort", default="low")
    parser.add_argument("--mails", type=int, default=1, help="sequential mails on the same prefix (cache test)")
    parser.add_argument("--parallel", type=int, default=1, help="mails sent at once on the same prefix")
    parser.add_argument("--format", default="csv", choices=["csv", "jsonl", "grouped"])
    parser.add_argument("--tag", default="probe")
    args = parser.parse_args()

    load_env(ROOT / ".env")
    profile = load_profile(ROOT / "profiles" / "road-freight.yaml")
    desk = filler_desk(profile, args.rows)
    stable = stable_block(profile, desk, args.format)
    print(f"stable block: {len(stable):,} chars, {args.rows} rows", flush=True)
    client = SubQClient()
    results = []
    for i in range(args.mails):
        results.append(one_call(client, profile, desk, probe_mail(i), args.effort, stable, args.format))
        print(json.dumps(results[-1]), flush=True)
    if args.parallel > 1:
        with ThreadPoolExecutor(max_workers=args.parallel) as pool:
            futures = [pool.submit(one_call, client, profile, desk, probe_mail(100 + i), args.effort, stable, args.format)
                       for i in range(args.parallel)]
            for f in futures:
                results.append(f.result())
                print(json.dumps(results[-1]), flush=True)
    out = ROOT / "runs" / "probes"
    out.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (out / f"{stamp}-{args.tag}.json").write_text(json.dumps({"args": vars(args), "results": results}, indent=1))


if __name__ == "__main__":
    main()
