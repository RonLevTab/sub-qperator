"""Turn scored runs into the evidence: ``results/summary.json`` for the app and SVG charts for the README.

    uv run python -m bench.report --desk desk-v2 --split test --method full_focus
"""

from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path
from typing import Any

from bench.names import desk_prefix

ROOT = Path(__file__).resolve().parents[1]
ARMS = [
    ("mail", "Mail only"),
    ("bm25", "Retrieval (BM25)"),
    ("keyed", "Retrieval (keyed)"),
    ("oracle", "Retrieval (true keys)"),
    ("window60", "Last 60 days"),
    ("window180", "Last 180 days"),
    ("full", "Whole desk"),
    ("full_focus", "Whole desk + pointer"),
    ("full_keyed", "Whole desk + keyed pointer"),
    ("keyed_search", "Keyed search + mail search, 128k"),
    ("keyed_mailbox", "Keyed search + whole mailbox"),
    ("keyed_nomail", "Keyed search, no mail, 128k"),
    ("keyed_rules_chunked", "Keyed search + notices from 128k parts"),
    ("keyed_rules_whole", "Keyed search + notices from the whole mailbox"),
    ("full_dist", "Whole desk + 200 customers"),
]


def load(desk: str, split: str, rep: int, fmt: str, effort: str, version: str) -> dict[str, dict[str, Any]]:
    """Every arm's scored run of one prompt version, so a comparison never mixes versions."""
    found = {}
    for arm, _ in ARMS:
        path = ROOT / "results" / "runs" / f"{desk_prefix(desk)}{arm}-{split}-{fmt}-{effort}-r{rep}-p{version}.json"
        if path.exists():
            found[arm] = json.loads(path.read_text(encoding="utf-8"))
    return found


def later(desk: str, split: str, rep: int, fmt: str, effort: str, version: str, arm: str) -> tuple[str, dict[str, Any]] | None:
    """The arm's run of the newest prompt version after `version`, shown apart as post-hoc."""
    newer = []
    for path in (ROOT / "results" / "runs").glob(f"{desk_prefix(desk)}{arm}-{split}-{fmt}-{effort}-r{rep}-p*.json"):
        v = path.stem.rsplit("-p", 1)[1]
        if v.isdigit() and int(v) > int(version):
            newer.append((int(v), path))
    if not newer:
        return None
    v, path = max(newer)
    return str(v), json.loads(path.read_text(encoding="utf-8"))


def _x(v: float, lo: float, hi: float, width: float, log: bool) -> float:
    if log:
        v, lo, hi = math.log10(v), math.log10(lo), math.log10(hi)
    return 60 + (v - lo) / (hi - lo) * (width - 90)


def line_svg(points: list[tuple[str, float, float, float, float]], title: str) -> str:
    """points: (label, tokens, value, lo, hi); x on a log scale, y in percent."""
    width, height = 760, 360
    xs = [p[1] for p in points]
    lo_x, hi_x = min(xs) / 1.5, max(xs) * 1.5
    y = lambda v: 300 - v * 240
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" font-family="system-ui, sans-serif" font-size="12">',
             '<rect width="100%" height="100%" fill="white"/>',
             f'<text x="60" y="24" font-size="15" font-weight="600">{title}</text>']
    for tick in (0, 0.25, 0.5, 0.75, 1.0):
        parts.append(f'<line x1="60" x2="{width - 30}" y1="{y(tick)}" y2="{y(tick)}" stroke="#e5e7eb"/>')
        parts.append(f'<text x="52" y="{y(tick) + 4}" text-anchor="end" fill="#6b7280">{int(tick * 100)}%</text>')
    for tokens in (10_000, 100_000, 1_000_000, 4_000_000):
        if lo_x <= tokens <= hi_x:
            x = _x(tokens, lo_x, hi_x, width, True)
            label = f"{tokens // 1000}k" if tokens < 1_000_000 else f"{tokens // 1_000_000}M"
            parts.append(f'<text x="{x}" y="322" text-anchor="middle" fill="#6b7280">{label}</text>')
    parts.append(f'<text x="{width / 2}" y="345" text-anchor="middle" fill="#6b7280">tokens in the request (log scale)</text>')
    for label, tokens, value, lo, hi in points:
        x = _x(tokens, lo_x, hi_x, width, True)
        colour = "#7c3aed" if "Whole" in label else "#2563eb"
        parts.append(f'<line x1="{x}" x2="{x}" y1="{y(lo)}" y2="{y(hi)}" stroke="{colour}" stroke-width="2"/>')
        parts.append(f'<circle cx="{x}" cy="{y(value)}" r="5" fill="{colour}"/>')
        parts.append(f'<text x="{x + 8}" y="{y(value) - 8}" fill="#111827">{label} {value:.0%}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def bar_svg(rows: list[tuple[str, float]], title: str, fmt: str = "percent") -> str:
    width, bar = 760, 26
    height = 50 + len(rows) * (bar + 10)
    top = max((v for _, v in rows), default=1) or 1
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" font-family="system-ui, sans-serif" font-size="12">',
             '<rect width="100%" height="100%" fill="white"/>',
             f'<text x="10" y="24" font-size="15" font-weight="600">{title}</text>']
    for i, (label, value) in enumerate(rows):
        yy = 40 + i * (bar + 10)
        w = (value / (1 if fmt == "percent" else top)) * (width - 260)
        colour = "#7c3aed" if "Whole" in label else "#2563eb"
        text = f"{value:.0%}" if fmt == "percent" else f"{value:,.2f}"
        parts.append(f'<text x="200" y="{yy + 17}" text-anchor="end">{label}</text>')
        parts.append(f'<rect x="210" y="{yy}" width="{max(w, 1):.1f}" height="{bar}" rx="4" fill="{colour}"/>')
        parts.append(f'<text x="{216 + w:.1f}" y="{yy + 17}">{text}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def paired(run: str) -> list[list[Any]]:
    """The product method against each arm it was compared with, paired by mail (bench.score --compare)."""
    rows, names = [], dict(ARMS)
    for path in sorted((ROOT / "results" / "compare").glob(f"{run}-vs-*.json")):
        c = json.loads(path.read_text(encoding="utf-8"))
        d, r = c["habit_accuracy_diff"], c["ready"]
        arm = re.search(r"(?:^|-)([a-z0-9_]+)-(?:dev|test)-", c["a"])
        rows.append([names.get(arm.group(1), c["a"]) if arm else c["a"], f"{100 * d['value']:+.1f}", f"{100 * d['lo']:+.1f} to {100 * d['hi']:+.1f}",
                     f"{r['only_b']} / {r['only_a']}", f"{r['mcnemar_p']:.3f}"])
    return rows


CHANGE_ARMS = {"whole": "The whole desk, one request per field", "chunks": "128k pieces, customers kept whole",
               "bm25": "Search, filled to 128k"}


def notices_results() -> list[dict[str, Any]]:
    path = ROOT / "results" / "notices.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def notices_tile(builds: list[dict[str, Any]]) -> dict[str, str]:
    """Notices that need two mails, whole read against 128k parts, every run that gave notices."""
    def runs(prefix: str) -> str:
        got = [b["by_group"]["linked"].split(" of ")[0] for b in builds
               if b["build"].startswith(prefix) and "linked" in b["by_group"] and b["notices"] > 1]
        return " and ".join(got)
    return {"label": "Notices that need two mails weeks apart, written down right (whole mailbox, one request)",
            "value": f"{runs('v2x whole')} of 13", "note": f"read in 128k parts: {runs('v2x chunked')}"}


def notices_table(builds: list[dict[str, Any]]) -> dict[str, Any]:
    rows = [[b["build"], b["by_group"].get("single", "-"), b["by_group"].get("linked", "-"), b["notices"], b["extra"],
             b["calls"], b["seconds"]] for b in builds]
    return {"id": "notices", "title": "Every build of the notices: right, of the notices the test orders depend on",
            "columns": ["Build", "In one mail", "Needing two mails", "Written", "Extra", "Calls", "Seconds"], "rows": rows}


def changes_results() -> dict[str, Any] | None:
    path = ROOT / "results" / "changes.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def changes_tile(data: dict[str, Any]) -> dict[str, str] | None:
    arms = {r["arm"]: r for r in data["arms"]}
    if "whole" not in arms:
        return None
    w = arms["whole"]
    others = "; ".join(f"{CHANGE_ARMS[a].split(',')[0].lower()}: {arms[a]['matched']}" for a in ("chunks", "bm25") if a in arms)
    return {"label": "Habit changes found, one request per field", "value": f"{w['matched']} of {w['planted']}",
            "note": f"{w['requests']} requests" + (f"; {others}" if others else "")}


def changes_table(data: dict[str, Any]) -> dict[str, Any]:
    """What changed (bench.changes): the planted habit changes each arm found."""
    rows = [[CHANGE_ARMS.get(r["arm"], r["arm"]), r["requests"], f"{r['matched']} of {r['planted']} ({r['recall']:.0%})",
             f"{r['precision']:.0%}", f"{r['new_value_right']:.0%}", f"{r['day_within_14']:.0%}", f"${r['cost_usd']:.2f}"]
            for r in data["arms"]]
    return {"id": "changes", "title": f"What changed: the {data['planted']} habit changes planted in the desk, found",
            "columns": ["Savant reads", "Requests", "Found", "Precision", "New value right", "Day within 14 days",
                        "Cost at list price"], "rows": rows}


SHORT = {"keyed_nomail": "No mail", "keyed_search": "Mail search, 128k", "keyed_rules_chunked": "Notices, 128k parts",
         "keyed_rules_whole": "Notices, whole mailbox"}


def notice_mails(desk: str, split: str, rep: int, fmt: str, effort: str, version: str) -> dict[str, dict[str, Any]]:
    """Each notices arm scored on the same 30 notice mails: an arm run on all 80 has a copy of its 30 (``-n30``)."""
    found = {}
    for arm in SHORT:
        for name in (f"{arm}-n30", arm):
            path = ROOT / "results" / "runs" / f"{desk_prefix(desk)}{name}-{split}-{fmt}-{effort}-r{rep}-p{version}.json"
            if path.exists():
                found[arm] = json.loads(path.read_text(encoding="utf-8"))
                break
    return found if len({r["mails"] for r in found.values()}) == 1 else {}


def notice_charts(runs: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    arms = [a for a in SHORT if a in runs]
    one = runs[arms[0]]
    def bar(key: str, title: str) -> dict[str, Any]:
        values = [runs[a]["ready"]["rate"] if key == "ready" else runs[a][key]["value"] for a in arms]
        return {"id": key, "kind": "bar", "title": title, "y_format": "percent", "categories": [SHORT[a] for a in arms],
                "series": [{"name": key, "values": values}]}
    return [bar("ready", f"Orders ready as they are, on the {one['mails']} notice mails ({one['orders']} orders)"),
            bar("habit_accuracy", "Fields the mail leaves out, filled right, on the same mails")]


def summary(runs: dict[str, dict[str, Any]], tokens: dict[str, float], method: str,
            post_hoc: tuple[str, dict[str, Any]] | None = None, focus: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    names = dict(ARMS)
    present = [arm for arm, _ in ARMS if arm in runs]
    line = [{"name": "Fields the mail leaves out, right", "points": [[tokens[a], runs[a]["habit_accuracy"]["value"]] for a in present if tokens.get(a)]}]
    def arm_row(label: str, s: dict[str, Any]) -> list[Any]:
        return [label, s.get("mails", 0), round(s.get("mean_prompt_tokens", 0)), f"{s['habit_accuracy']['value']:.1%}", f"{s['stated_accuracy']['value']:.1%}",
                f"{s['ready']['rate']:.1%}", f"{s['pushable']['rate']:.1%}", f"{s['wrong_fills_per_100']:.1f}",
                f"{s.get('latency_s', {}).get('p50', 0):.0f}s", f"${s.get('cost_usd_per_order', 0):.4f}"]

    overview_rows = [arm_row(names[arm], runs[arm]) for arm in present]
    if post_hoc:
        overview_rows.append(arm_row(f"{names.get(method, method)}, version {post_hoc[0]} (post-hoc)", post_hoc[1]))
    headline, field_rows, tag_rows, paired_rows = [], [], [], []
    if method in runs:
        f = runs[method]
        headline.append({"label": f"Fields the mail leaves out, filled right ({names[method].lower()})", "value": f"{f['habit_accuracy']['value']:.0%}",
                         "note": f"95% interval {f['habit_accuracy']['lo']:.0%} to {f['habit_accuracy']['hi']:.0%}"})
        headline.append({"label": "Orders ready as they are", "value": f"{f['ready']['rate']:.0%}", "note": f"{f['ready']['count']} of {f['orders']}"})
        whole_read = "plus one read of the whole mailbox for the notices" if method.startswith("keyed_rules") else "the whole desk, one request"
        headline.append({"label": "Tokens Savant reads per mail", "value": f"{tokens.get(method, 0) / 1e3:.0f}k" if tokens.get(method, 0) < 1e6 else f"{tokens.get(method, 0) / 1e6:.2f}M", "note": whole_read})
        if "keyed" in runs:
            k = runs["keyed"]
            headline.append({"label": "Best retrieval under 128k (same model)", "value": f"{k['habit_accuracy']['value']:.0%}", "note": "fields the mail leaves out"})
        for key, v in sorted(f["fields"].items(), key=lambda kv: (not kv[1]["mandatory"], kv[0])):
            field_rows.append([("* " if v["mandatory"] else "") + key, v["right"], v["wrong"], v["empty"], v["spurious"],
                               f"{v['rate']:.0%}" if v["rate"] is not None else "-"])
        shown = [a for a in (method, "keyed", "bm25", "mail") if a in runs]
        for tag, c in f["challenges"].items():
            tag_rows.append([tag, c["n"], *(f"{runs[a]['challenges'][tag]['habit_accuracy']:.0%}" if tag in runs[a]["challenges"] else "-" for a in shown)])
        paired_rows = paired(f["run"])
    else:
        shown = []
    tables = [
        {"id": "arms", "title": "Every arm", "columns": ["Arm", "Mails", "Tokens", "Habit fields", "Stated fields", "Ready", "Mandatory right", "Wrong fills /100", "p50", "Cost / order"], "rows": overview_rows},
        {"id": "paired", "title": f"{names.get(method, method)} against each arm, paired by mail", "columns": ["Against", "Habit points", "95% interval", "Ready only it / only other", "McNemar p"], "rows": paired_rows},
        {"id": "challenges", "title": "Habit fields right, by what makes an order hard", "columns": ["Tag", "Orders", *(names[a] for a in shown)], "rows": tag_rows},
        {"id": "fields", "title": f"{names.get(method, method)}, field by field (* mandatory)", "columns": ["Field", "Right", "Wrong", "Empty", "Spurious", "Rate"], "rows": field_rows},
    ]
    changes = changes_results()
    if changes is not None:
        tables.append(changes_table(changes))
        tile = changes_tile(changes)
        if tile:
            headline.append(tile)
    builds = notices_results()
    if builds:
        tables.insert(0, notices_table(builds))
        headline.insert(0, notices_tile(builds))
    return {
        "headline": headline,
        "charts": notice_charts(focus) if focus else [
            {"id": "depth", "kind": "line", "title": "Accuracy on the fields the mail leaves out, by how much history Savant sees",
             "y_format": "percent", "x_scale": "log", "series": line},
            {"id": "ready", "kind": "bar", "title": "Orders ready as they are", "y_format": "percent",
             "categories": [names[a] for a in present], "series": [{"name": "ready", "values": [runs[a]["ready"]["rate"] for a in present]}]},
        ],
        "tables": tables,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--desk", default="desk-v2")
    parser.add_argument("--method", default="full_focus", help="the product's method, decided by the pre-registered rule")
    parser.add_argument("--split", default="test")
    parser.add_argument("--rep", type=int, default=1)
    parser.add_argument("--format", default="csv")
    parser.add_argument("--effort", default="low")
    parser.add_argument("--version", default="5", help="the prompt version compared; a later one of the method is shown apart")
    args = parser.parse_args(argv)
    runs = load(args.desk, args.split, args.rep, args.format, args.effort, args.version)
    if not runs:
        raise SystemExit("no scored runs: run bench.score first")
    tokens = {arm: s.get("mean_prompt_tokens", 0) for arm, s in runs.items()}
    focus = notice_mails(args.desk, args.split, args.rep, args.format, args.effort, args.version) if args.method.startswith("keyed_rules") else {}
    out = summary(runs, tokens, args.method, later(args.desk, args.split, args.rep, args.format, args.effort, args.version, args.method),
                  focus=focus)
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "summary.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    charts = ROOT / "docs" / "bench"
    charts.mkdir(parents=True, exist_ok=True)
    names = dict(ARMS)
    points = [(names[a], tokens[a], s["habit_accuracy"]["value"], s["habit_accuracy"]["lo"], s["habit_accuracy"]["hi"])
              for a, s in runs.items() if tokens.get(a)]
    (charts / "depth.svg").write_text(line_svg(points, "Fields the mail leaves out, filled right"), encoding="utf-8")
    (charts / "ready.svg").write_text(bar_svg([(names[a], runs[a]["ready"]["rate"]) for a, _ in ARMS if a in runs], "Orders ready as they are"), encoding="utf-8")
    print(f"wrote results/summary.json and {len(list(charts.glob('*.svg')))} charts")


if __name__ == "__main__":
    main()
