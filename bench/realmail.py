"""Desk v2r: desk v2n with a mailbox that reads like a real one.

In desk v2n the routine mail came from a few templates, so the 14 notices were the only mails with unusual words
and a word search put nearly all of them in every 128k request. Here a model writes the routine mail from the
desk's own orders, each in its sender's language and manner, and a third of it is the kind of news a desk gets all
the time and that changes no order (a new contact, a phone number, holiday hours, a fuel surcharge, a booking
portal, roadworks), much of it from the same sites and customers the notices come from. The 14 notices, the 52
look-alikes, the tables and the truth are desk v2n's, unchanged.

    uv run python -m bench.realmail            # writes the mail (SubQ calls), then builds data/desk-v2r
"""

from __future__ import annotations

import json
import os
import random
import shutil
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from bench.notices import CARRIERS, DISCLAIMERS, END, PEOPLE, START, customer_sender, read_csv, site_sender, slug
from sub_qperator.engine.client import SubQClient, load_env

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "desk-v2n"
DST = ROOT / "data" / "desk-v2r"
CACHE = ROOT / "runs" / "realmail"
SEED = 17
BATCH = 10
BATCHES = 400
LANGUAGES = {"BE": ["Dutch", "French"], "NL": ["Dutch"], "FR": ["French"], "DE": ["German"], "IT": ["Italian"],
             "ES": ["Spanish"], "GB": ["English"], "PL": ["English"], "LU": ["French"]}

ROUTINE = [
    "sends the signed CMR or proof of delivery for an order",
    "reports the truck is late or stuck, with a new arrival time",
    "questions a waiting-time or extra charge on an invoice",
    "asks for a price for a full truck on a lane",
    "confirms a loading or unloading slot",
    "says the goods are ready for loading, with a dock or gate number",
    "thanks the desk after a delivery and mentions the next loads",
    "asks where a truck is",
    "reports a damaged pallet or a short delivery",
    "sends a payment reminder or a remittance advice",
    "replies to an earlier mail of the desk, quoting it",
    "asks to change the time of a pickup that is already booked",
]
NEWS = [
    "introduces a new contact person for transport questions",
    "gives a new phone number or e-mail address for the dispatch team",
    "announces opening hours over the holidays",
    "announces a fuel surcharge or a price change from next month",
    "asks carriers to book slots through a new online portal from a date",
    "warns of roadworks or a closed gate near the site for some weeks",
    "announces a stocktaking day when no trucks are received",
    "shares a new safety rule for drivers on site (vests, shoes, waiting area)",
    "announces a new warehouse management system and asks for patience",
    "sends the customer's ISO or quality certificate update",
]

SYSTEM = """You write realistic business e-mails that a freight forwarder's order desk in Belgium received. Each mail has a given sender, a situation and a language. Write it as that person would: some mails are two lines, some several paragraphs; some are formal, some hurried, with the odd typo; many end with a signature, some with a company footer; some reply to or forward an earlier mail and quote it. Name the companies, places and references given; never invent codes. A mail never changes how orders are booked: no new delivery address, no equipment the site requires, no new invoice address, no product renamed, no change of the desk's team. Answer with the JSON object only."""

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["mails"],
    "properties": {"mails": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["subject", "body"],
        "properties": {"subject": {"type": "string"}, "body": {"type": "string"}}}}},
}


def situations(orders: list[dict[str, str]], sites: dict[str, dict[str, str]], customers: dict[str, dict[str, str]],
               focus: set[str], rng: random.Random) -> list[dict[str, Any]]:
    """One situation a mail: who sends it, about what, in which language, on which day."""
    recent = [o for o in orders if o["order_date"] >= "2026-08-25"]
    near = [o for o in recent if {o["load_site_code"], o["unload_site_code"], o["customer_code"]} & focus]
    out = []
    while len(out) < BATCH * BATCHES:
        o = rng.choice(near if rng.random() < 0.4 else recent)
        c, lo, un = customers.get(o["customer_code"]), sites.get(o["load_site_code"]), sites.get(o["unload_site_code"])
        if not (c and lo and un):
            continue
        news = rng.random() < 0.33
        who = rng.choice(["customer", "load site", "unload site", "carrier"])
        person, carrier = rng.choice(PEOPLE), rng.choice(CARRIERS)
        if who == "customer":
            sender, org, country = customer_sender(c, person), c["name"], c["country"]
        elif who == "carrier":
            sender, org, country = f"{person} <{person.split()[0].lower()}@{slug(carrier)}.example>", carrier, "BE"
        else:
            s = lo if who == "load site" else un
            sender, org, country = site_sender(s, person), f"{s['name']}, {s['street']}, {s['postcode']} {s['city']}", s["country"]
        day = min(END, max(START, date.fromisoformat(o["order_date"]) + timedelta(days=rng.randint(-20, 9))))
        out.append({
            "date": f"{day.isoformat()}T{rng.randint(7, 18):02d}:{rng.randint(0, 59):02d}",
            "from": sender,
            "org": org,
            "language": rng.choice(LANGUAGES.get(country, ["English"])),
            "situation": rng.choice(NEWS if news else ROUTINE),
            "order": f"order {o['order_no']}, reference {o['customer_reference'] or '-'}, {o['goods_description'].lower()}, "
                     f"from {lo['name']} in {lo['city']} to {un['name']} in {un['city']}, {o['equipment_type'].lower()}, "
                     f"loading {o['load_date']}",
        })
    return out


def ask(client: SubQClient, batch: list[dict[str, Any]]) -> list[dict[str, str]]:
    lines = "\n".join(f"{i + 1}. From {s['from']} ({s['org']}), in {s['language']}, sent {s['date'][:10]}: the sender "
                      f"{s['situation']}. Facts you may use: {s['order']}." for i, s in enumerate(batch))
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": f"Write these {len(batch)} mails, one per line, in this order.\n\n{lines}"}]
    fmt = {"type": "json_schema", "json_schema": {"name": "mails", "strict": True, "schema": SCHEMA}}
    raw = client.complete(messages, response_format=fmt, effort="low", max_tokens=24000, cache_key="realmail-1")
    if raw.error:
        raise RuntimeError(raw.error)
    mails = json.loads(raw.content or "{}").get("mails", [])
    return mails[: len(batch)]


def write_mail(workers: int) -> None:
    rng = random.Random(SEED)
    sites = {r["code"]: r for r in read_csv(SRC / "tables" / "sites.csv")}
    customers = {r["code"]: r for r in read_csv(SRC / "tables" / "customers.csv")}
    orders = read_csv(SRC / "tables" / "orders.csv")
    rules = json.loads((SRC / "latent" / "notices.json").read_text(encoding="utf-8"))["rules"]
    focus = {r["site"] for r in rules if r.get("site")} | {c for r in rules for c in r.get("customers", [])}
    todo = situations(orders, sites, customers, focus, rng)
    CACHE.mkdir(parents=True, exist_ok=True)
    client = SubQClient()
    batches = [(i, todo[i * BATCH:(i + 1) * BATCH]) for i in range(BATCHES) if not (CACHE / f"{i:04d}.json").exists()]
    print(f"{len(batches)} batches of {BATCH} mails to write", flush=True)
    started = time.monotonic()

    def one(i: int, batch: list[dict[str, Any]]) -> str:
        for attempt in range(3):
            try:
                mails = ask(client, batch)
                break
            except (RuntimeError, ValueError) as exc:
                err = str(exc)[:120]
        else:
            return f"{i}: failed {err}"
        out = [{"date": s["date"], "from": s["from"], "subject": m["subject"], "text": m["body"]} for s, m in zip(batch, mails, strict=False)]
        (CACHE / f"{i:04d}.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        return f"{i}: {len(out)} mails ({time.monotonic() - started:.0f}s)"

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for future in as_completed([pool.submit(one, i, b) for i, b in batches]):
            print(future.result(), flush=True)


def wrap(m: dict[str, Any], rng: random.Random, quotes: list[dict[str, Any]]) -> None:
    """Often a legal footer, sometimes the mail it answers, quoted below it."""
    text = m["text"]
    if rng.random() < 0.6:
        text += "\n\n" + rng.choice(DISCLAIMERS)
    earlier = [q for q in quotes if q["date"] < m["date"]]
    if earlier and rng.random() < 0.4:
        q = rng.choice(earlier)
        quoted = "\n".join("> " + line for line in q["text"].splitlines())
        text += f"\n\n-----Original Message-----\nFrom: {q['from']}\nSent: {q['date']}\nSubject: {q['subject']}\n\n{quoted}"
    m["text"] = text


def build() -> None:
    if DST.exists():
        shutil.rmtree(DST)
    shutil.copytree(SRC, DST, ignore=shutil.ignore_patterns("mailbox"))
    old = [json.loads(line) for line in (SRC / "mailbox" / "mailbox.jsonl").read_text(encoding="utf-8").splitlines()]
    rules = json.loads((SRC / "latent" / "notices.json").read_text(encoding="utf-8"))["rules"]
    kept_ids = {m for r in rules for m in r["mails"]}
    decoy_words = ("Equipment at our docks", "Closed between Christmas", "Invoicing address")
    kept = [m for m in old if m["id"] in kept_ids or m["subject"].startswith(decoy_words)]
    written = [m for p in sorted(CACHE.glob("*.json")) for m in json.loads(p.read_text(encoding="utf-8"))]
    rng, quotes = random.Random(SEED + 1), [dict(m) for m in written]
    for m in written:  # the model writes the signature; real mail also carries a legal footer and the mail it answers
        wrap(m, rng, quotes)
    box = sorted(kept + written, key=lambda m: m["date"])
    ids = {m["id"]: f"r{i:05d}" for i, m in enumerate(box, 1) if "id" in m}
    for i, m in enumerate(box, 1):
        m["id"] = f"r{i:05d}"
    (DST / "mailbox").mkdir(exist_ok=True)
    with (DST / "mailbox" / "mailbox.jsonl").open("w", encoding="utf-8") as f:
        for m in box:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")
    latent = json.loads((DST / "latent" / "notices.json").read_text(encoding="utf-8"))
    for r in latent["rules"]:
        r["mails"] = [ids[m] for m in r["mails"]]
    (DST / "latent" / "notices.json").write_text(json.dumps(latent, ensure_ascii=False, indent=1), encoding="utf-8")
    chars = sum(len(m["text"]) + len(m["subject"]) + 80 for m in box)
    manifest = json.loads((DST / "manifest.json").read_text(encoding="utf-8"))
    manifest["name"] = "desk-v2r"
    manifest["mailbox"] = {"mails": len(box), "notices": len(kept_ids), "look_alikes": len(kept) - len(kept_ids),
                           "written": len(written), "chars": chars}
    (DST / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{DST.name}: {len(box)} mails ({len(written)} written), {chars:,} characters")


def main() -> None:
    load_env(ROOT / ".env")
    if os.environ.get("REALMAIL_BUILD_ONLY") != "1":
        write_mail(int(os.environ.get("REALMAIL_WORKERS", "8")))
    build()


if __name__ == "__main__":
    main()
