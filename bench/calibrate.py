"""The generated desk against its targets: uv run python -m bench.calibrate data/desk-v1 (or data/desk-v2)."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict, deque
from datetime import date
from pathlib import Path
from typing import Any

from bench.desk.config import LAST_SIX_MONTHS
from bench.desk.entities import SHAPE_FIELDS
from bench.gen.setups import HARD
from bench.gen.tables import BIG_TOKENS
from bench.truth import TruthRecord, load_truths
from sub_qperator.engine.limits import CHARS_PER_TOKEN

NEWEST = 20
MIN_PRIOR = 10


def read_orders(folder: Path) -> list[dict[str, str]]:
    with (folder / "tables" / "orders.csv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def history_stats(orders: list[dict[str, str]]) -> dict[str, Any]:
    """Over the last six months: FTL share, known routes, idle routes, times, and how far the newest 20 agree."""
    since = LAST_SIX_MONTHS.isoformat()
    seen: dict[tuple[str, str, str], str] = {}
    prior: dict[tuple[str, str, str], deque] = defaultdict(lambda: deque(maxlen=NEWEST))
    n = ftl = known = idle = load_time = unload_time = 0
    buckets: dict[str, dict[str, Counter]] = {f: defaultdict(Counter) for f in SHAPE_FIELDS}
    for row in orders:
        lane = (row["customer_code"], row["load_site_code"], row["unload_site_code"])
        if row["order_date"] >= since:
            n += 1
            ftl += row["load_indicator"] == "FTL"
            load_time += bool(row["load_time"])
            unload_time += bool(row["unload_time"])
            if lane in seen:
                known += 1
                idle += _days(seen[lane], row["order_date"]) > 60
            rows = prior[lane]
            if len(rows) >= MIN_PRIOR:
                for f in SHAPE_FIELDS:
                    value, count = Counter(r[f] for r in rows).most_common(1)[0]
                    share = count / len(rows)
                    bucket = "stable" if share >= 0.9 else "middle" if share >= 0.6 else "mixed"
                    buckets[f][bucket]["orders"] += 1
                    buckets[f][bucket]["right"] += row[f] == value
        seen[lane] = row["order_date"]
        prior[lane].append(row)
    return {"orders": n, "ftl": ftl / n, "known_route": known / n, "idle_route": idle / n,
            "load_time": load_time / n, "unload_time": unload_time / n, "buckets": buckets}


def customer_sizes(folder: Path, orders: list[dict[str, str]]) -> list[tuple[str, int, int]]:
    """Each customer's orders and history tokens (its rows of orders.csv), biggest first."""
    lines = (folder / "tables" / "orders.csv").read_text(encoding="utf-8").splitlines(keepends=True)[1:]
    chars: Counter = Counter()
    count: Counter = Counter()
    for line, row in zip(lines, orders, strict=True):
        chars[row["customer_code"]] += len(line)
        count[row["customer_code"]] += 1
    return sorted(((c, count[c], round(n / CHARS_PER_TOKEN)) for c, n in chars.items()), key=lambda x: (-x[2], x[0]))


def fields_of(modes: dict[str, Any], t: TruthRecord) -> dict[str, Any]:
    entry = modes[t.mail_id]
    return entry["fields"] if "fields" in entry else entry["orders"][t.order_index]["fields"]


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def lane_baseline(truths: list[Any], orders: list[dict[str, str]]) -> dict[str, list[bool]]:
    """Each unstated history field as the mode of the lane's newest 20 orders (the customer's on a new lane)."""
    by_lane: dict[tuple[str, str, str], list[dict[str, str]]] = defaultdict(list)
    by_customer: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in orders:
        by_lane[(row["customer_code"], row["load_site_code"], row["unload_site_code"])].append(row)
        by_customer[row["customer_code"]].append(row)
    out: dict[str, list[bool]] = defaultdict(list)
    for t in truths:
        rows = by_lane.get((t.customer_code, *t.lane)) or by_customer[t.customer_code]
        newest = rows[-NEWEST:]
        for f in SHAPE_FIELDS:
            ft = t.fields[f]
            if not ft.stated and ft.basis == "habit":
                out[f].append(Counter(r[f] for r in newest).most_common(1)[0][0] == ft.expected)
    return out


def mail_stats(folder: Path, split: str, modes: dict[str, Any], orders: list[dict[str, str]],
               big: set[str]) -> dict[str, Any]:
    truths = load_truths(folder / "truth" / split)
    mails: dict[str, list[TruthRecord]] = defaultdict(list)
    for t in truths:
        mails[t.mail_id].append(t)
    natural = [ts for ts in mails.values() if not ts[0].booster]
    basis = Counter(f.basis for t in truths for f in t.fields.values() if not f.stated)
    ceiling = [m for t in truths for m in fields_of(modes, t).values() if not m["stated"] and m["basis"] == "habit"]
    whole = [sum(1 for m in fields_of(modes, t).values() if m["hit"]) / len(t.fields) for t in truths]

    def tags(group: list[list[TruthRecord]]) -> Counter:
        return Counter(c for ts in group for c in {c for t in ts for c in t.challenges})

    return {
        "mails": len(mails), "orders": len(truths), "boosters": len(mails) - len(natural),
        "tags": tags(list(mails.values())), "natural_tags": tags(natural),
        "order_tags": Counter(c for t in truths for c in t.challenges),
        "loads": Counter(len(ts) for ts in mails.values()), "big_orders": sum(t.customer_code in big for t in truths),
        "layouts": Counter(ts[0].style.rsplit(":", 1)[-1] for ts in mails.values() if len(ts) > 1),
        "unstated": sum(basis.values()) / len(truths),
        "unstated_by_basis": {k: v / len(truths) for k, v in sorted(basis.items())},
        "languages": Counter(ts[0].language for ts in mails.values()),
        "styles": Counter(ts[0].style.split(":")[0] for ts in mails.values()),
        "ceiling_p": sum(m["p"] for m in ceiling) / len(ceiling), "ceiling_hit": sum(m["hit"] for m in ceiling)
        / len(ceiling), "ceiling_order": sum(whole) / len(whole), "ceiling_fields": len(ceiling),
        "baseline": lane_baseline(truths, orders),
    }


def pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def history_lines(h: dict[str, Any]) -> list[str]:
    lines = [f"History, last six months ({h['orders']} orders)", "",
             f"{'measure':44} {'realised':>9}  target",
             f"{'FTL share':44} {pct(h['ftl']):>9}  ~99%",
             f"{'route the customer used before':44} {pct(h['known_route']):>9}  ~86%",
             f"{'known route idle more than 60 days':44} {pct(h['idle_route']):>9}  (old_lane)",
             f"{'load time keyed':44} {pct(h['load_time']):>9}  ~70%",
             f"{'unload time keyed':44} {pct(h['unload_time']):>9}  ~70%", "",
             (f"Newest {NEWEST} orders on the lane (at least {MIN_PRIOR}): share of orders by how far they agree, "
              "and how often the order is the mode"), "",
             f"{'field':18} {'stable >=18/20':>22} {'middle 12-17':>22} {'mixed <12':>22}"]
    for f, b in h["buckets"].items():
        total = sum(c["orders"] for c in b.values())
        cells = []
        for name in ("stable", "middle", "mixed"):
            c = b.get(name, Counter())
            cells.append(f"{pct(c['orders'] / total) if total else '-':>7} right {pct(c['right'] / c['orders']) if c['orders'] else '-':>6}")
        lines.append(f"{f:18} " + " ".join(f"{x:>22}" for x in cells))
    lines.append(f"{'target':18} {'stable right ~97%':>22} {'':>22} {'mixed right 20-60%':>22}")
    return lines


def customer_lines(sizes: list[tuple[str, int, int]], big: set[str]) -> list[str]:
    total = sum(n for _, n, _ in sizes)
    top10, top40 = (sum(n for _, n, _ in sizes[:k]) / total for k in (10, 40))
    lines = ["", (f"Customers: {len(sizes)} ordering; the top 10 send {pct(top10)} of the orders, the top 40 "
                  f"{pct(top40)}; {len(big)} have more than {BIG_TOKENS // 1000}k tokens of history"), "",
             f"  {'rank':>4} {'customer':15} {'orders':>7} {'tokens':>8}"]
    return lines + [f"  {i:>4} {c:15} {n:>7} {tokens:>8}" for i, (c, n, tokens) in enumerate(sizes[:20], 1)]


def mail_lines(split: str, m: dict[str, Any]) -> list[str]:
    lines = ["", f"Mails, {split}: {m['mails']} ({m['boosters']} boosters), {m['orders']} orders",
             "  mails per number of loads " + ", ".join(f"{k}: {v}" for k, v in sorted(m["loads"].items()))
             + (" (lists as " + ", ".join(f"{k} {v}" for k, v in m["layouts"].most_common()) + ")"
                if m["layouts"] else ""),
             (f"  orders whose customer has more than {BIG_TOKENS // 1000}k tokens of history: {m['big_orders']} "
              f"of {m['orders']} ({pct(m['big_orders'] / m['orders'])})"),
             f"  unstated fields per order {m['unstated']:.1f} of 21 ("
             + ", ".join(f"{k} {v:.1f}" for k, v in m["unstated_by_basis"].items()) + "; target ~9 from history)",
             (f"  Bayes ceiling on history-filled fields: mean p {pct(m['ceiling_p'])}, mode right "
              f"{pct(m['ceiling_hit'])} of {m['ceiling_fields']}; whole order {pct(m['ceiling_order'])} of fields"),
             "  newest-20 lane mode on unstated fields: " + ", ".join(
                 f"{f} {pct(sum(v) / len(v))} of {len(v)}" for f, v in m["baseline"].items()),
             "  languages " + ", ".join(f"{k} {v}" for k, v in m["languages"].most_common()),
             "  styles " + ", ".join(f"{k} {v}" for k, v in m["styles"].most_common()),
             f"  {'tag (mails)':22} {'all':>5} {'natural':>8} {'orders':>7}"]
    for tag in sorted(m["tags"], key=lambda t: (t not in HARD, t)):
        mark = " (hard)" if tag in HARD else ""
        lines.append(f"  {tag:22} {m['tags'][tag]:>5} {m['natural_tags'][tag]:>8} {m['order_tags'][tag]:>7}{mark}")
    return lines


def report(folder: Path) -> str:
    orders = read_orders(folder)
    modes = json.loads((folder / "latent" / "test_modes.json").read_text(encoding="utf-8"))
    sizes = customer_sizes(folder, orders)
    big = {c for c, _, tokens in sizes if tokens > BIG_TOKENS}
    lines = history_lines(history_stats(orders)) + customer_lines(sizes, big)
    for split in ("dev", "test"):
        if (folder / "truth" / split).exists():
            lines += mail_lines(split, mail_stats(folder, split, modes, orders, big))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args(argv)
    print(report(args.folder))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
