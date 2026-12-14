"""Every iteration of the method, measured: writes docs/iterations.md from the scored results in results/.

    uv run python -m bench.iterations
"""

from __future__ import annotations

import json
import re
from typing import Any

from bench.run import ROOT

ARMS = {
    "mail": "the mail alone",
    "bm25": "keyword search, 128k",
    "keyed": "keyed search, 128k",
    "full": "whole desk",
    "full_focus": "whole desk + pointer",
    "full_keyed": "whole desk + keyed pointer",
    "keyed_search": "keyed search + mail search (128k)",
    "keyed_mailbox": "keyed search + whole mailbox",
    "keyed_nomail": "keyed search, no mail (128k)",
    "keyed_rules_chunked": "keyed search + notices from 128k parts",
    "keyed_rules_whole": "keyed search + notices from the whole mailbox",
}
VERSIONS = {
    ("desk-v1", "1"): ("pilot", "Desk v1 (small customers, one order a mail): the first prompt."),
    ("desk-v2", "2"): ("development", "Desk v2: a year of a real-sized, lopsided desk with multi-load mails."),
    ("desk-v2", "4"): ("development", ("The prompt holds principles; each field's form and meaning say what it holds; "
                                      "the whole desk gets a pointer to its 250 most similar orders.")),
    ("desk-v2", "5"): ("pre-registered", ("The history lists each customer's newest orders first. Frozen for the "
                                         "test at tag v2-test-freeze.")),
    ("desk-v2", "6"): ("post-hoc", ("Customer codes listed in the answer schema; the load count stated before the "
                                   "orders, a mismatch read again; the goods name is the desk's own.")),
    ("desk-v2", "7"): ("post-hoc", "The goods name follows the customer's own lane, the newest name when it changed."),
}
RUN = re.compile(r"^(?:(v2)-)?(\w+?)-(dev|test)-csv-low-r1-p(\d+)$")


def pct(x: dict[str, float] | float | None) -> str:
    if x is None:
        return ""
    if isinstance(x, dict):
        return f"{x['value']:.1%} [{x['lo']:.1%}, {x['hi']:.1%}]"
    return f"{x:.1%}"


def runs() -> list[dict[str, Any]]:
    out = []
    for path in sorted((ROOT / "results" / "runs").glob("*.json")):
        m = RUN.match(path.stem)
        if not m:
            continue
        d = json.loads(path.read_text(encoding="utf-8"))
        desk = "desk-v2" if m.group(1) else "desk-v1"
        out.append({"desk": desk, "arm": m.group(2), "split": m.group(3), "version": m.group(4), **d})
    return sorted(out, key=lambda r: (r["desk"], r["split"], int(r["version"]), list(ARMS).index(r["arm"])))


def order_table(rows: list[dict[str, Any]]) -> list[str]:
    lines = [("| Version | Status | Savant reads | Mails | Fields the mail leaves out | Orders ready | Wrong fills / 100 orders | "
             "Goods names right | $ a mail | Median read |"),
             "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        status = VERSIONS.get((r["desk"], r["version"]), ("", ""))[0]
        goods = r["fields"].get("goods_description", {})
        lines.append(
            f"| {r['version']} | {status} | {ARMS.get(r['arm'], r['arm'])} | {r['mails']} | {pct(r['habit_accuracy'])} | "
            f"{r['ready']['count']} of {r['orders']} | {r['wrong_fills_per_100']:.1f} | "
            f"{goods.get('right', '')} of {goods.get('scored', '')} | {r['cost_usd_per_mail']:.4f} | "
            f"{r['latency_s']['p50']:.0f} s |")
    return lines


def changes_section() -> list[str]:
    path = ROOT / "results" / "changes.json"
    if not path.exists():
        return []
    d = json.loads(path.read_text(encoding="utf-8"))
    lines = ["## What changed: the desk's habit changes", "",
             f"Scored against the {d['planted']} habit changes the generator planted in desk v2.", "",
             "| Savant reads | Requests | Found | Precision | New value right | Day within 14 days | Errors | $ at list price |",
             "|---|---|---|---|---|---|---|---|"]
    names = {"whole": "the whole desk, one request per field", "chunks": "128k pieces, customers kept whole",
             "bm25": "keyword search, filled to 128k",
             "rows": "the whole desk, every 4th customer per request, one row each"}
    for a in d["arms"]:
        lines.append(f"| {names.get(a['arm'], a['arm'])} | {a['requests']} | {a['matched']} of {a['planted']} | "
                     f"{a['precision']:.0%} | {a['new_value_right']:.0%} | {a['day_within_14']:.0%} | {a['errors']} | "
                     f"{a['cost_usd']:.2f} |")
    return [*lines, ""]


def snap_section() -> list[str]:
    lines: list[str] = []
    for path in sorted((ROOT / "results").glob("snap-check-*.json")):
        d = json.loads(path.read_text(encoding="utf-8"))
        lines += [f"## Snap as a second opinion on {d['run']}", "",
                  ("SubQ Snap picks each order's load site, unload site and goods name from the customer's own "
                  "candidates, with the mail and that customer's past orders as its state. A flag is a pick that "
                  "differs from Savant's at the confidence shown."), "",
                  ("| Field | Orders | Savant right | Snap right | Savant wrong | Flagged at 0.5: wrong / right | "
                  "Flagged at any: wrong / right |"), "|---|---|---|---|---|---|---|"]
        for k, t in d["fields"].items():
            f5, f0 = t["flags"]["0.5"], t["flags"]["0.0"]
            lines.append(f"| {k} | {t['orders']} | {t['savant_right']} | {t['snap_right']} | {t['savant_wrong']} | "
                         f"{f5['caught']} / {f5['false_flags']} | {f0['caught']} / {f0['false_flags']} |")
        lines.append("")
    return lines


def planted_section() -> list[str]:
    lines: list[str] = []
    for path in sorted((ROOT / "results").glob("planted-*.json")):
        d = json.loads(path.read_text(encoding="utf-8"))
        catchable = [t for t in d["defects"].values() if t["expected"]]
        caught, planted = sum(t["caught"] for t in catchable), sum(t["planted"] for t in catchable)
        lines += [f"## The code checks, tested with planted defects ({d['run']})", "",
                  (f"One defect at a time in a real answer, then the app's own checks again; no model call. Caught: "
                  f"{caught} of {planted} ({caught / planted:.1%}). A plausible habit of the same customer is a wrong "
                  "value no code can tell from the right one: the person at review catches it."), "",
                  "| Defect | Planted | Caught | Check |", "|---|---|---|---|"]
        lines += [f"| {name} | {t['planted']} | {t['caught']} | {', '.join(t['expected']) or 'none: the reviewer'} |"
                  for name, t in d["defects"].items()]
        lines.append("")
    return lines


def main() -> None:
    rows = runs()
    out = ["# Every iteration, measured", "",
           ("Generated by `bench/iterations.py` from the scored runs in `results/`. Pre-registered: the frozen test "
           "the hypotheses were judged on. Post-hoc: made after reading the test, reported beside it, never in its "
           "place. A missed order counts every one of its fields as empty."), "",
           ("This page is order entry without notices (desks v1 and v2). The notices tests, on desks v2r and v2x, are "
            "in [report.md](report.md) and [results/notices.json](../results/notices.json)."), "",
           "## What each version changed", ""]
    out += [f"- **{desk} version {v}** ({status}): {text}" for (desk, v), (status, text) in VERSIONS.items()]
    for desk, split in (("desk-v2", "test"), ("desk-v2", "dev"), ("desk-v1", "dev")):
        part = [r for r in rows if r["desk"] == desk and r["split"] == split]
        if part:
            out += ["", f"## Order entry, {desk}, {split} ({part[0]['mails']} mails)", "", *order_table(part)]
    out += ["", *changes_section(), *planted_section(), *snap_section()]
    (ROOT / "docs" / "iterations.md").write_text("\n".join(out).rstrip() + "\n", encoding="utf-8")
    print(f"docs/iterations.md: {len(rows)} runs")


if __name__ == "__main__":
    main()
