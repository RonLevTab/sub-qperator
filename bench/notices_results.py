"""Every build of the desk's notices from the notices tests, scored, in one file: results/notices.json.

    python -m bench.notices_results NAME=FOLDER:DATA [...] --out results/notices.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from bench.rulebook import load, score


def row(name: str, folder: Path, data: Path) -> dict[str, Any]:
    book = load(folder)
    s = score(book, data)
    u = book.usage
    return {
        "build": name, "desk": data.name, "method": book.method, "notices": len(book.rules), "verified": s["verified"],
        "right": s["notices_right"], "by_group": s["by_group"], "extra": s["false_rules"], "error": book.error,
        "calls": book.calls, "prompt_tokens": u.prompt_tokens if u else 0, "cached_tokens": u.cached_tokens if u else 0,
        "output_tokens": u.completion_tokens if u else 0, "seconds": round((u.latency_ms if u else 0) / 1000),
        "missed": [r["notice"] for r in s["by_notice"] if not r["right"]],
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("builds", nargs="+", help="NAME=FOLDER:DATA")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    rows = []
    for spec in args.builds:
        name, _, rest = spec.partition("=")
        folder, _, data = rest.rpartition(":")
        rows.append(row(name, Path(folder), Path(data)))
        print(f"{name}: {rows[-1]['right']} {rows[-1]['by_group']}, {rows[-1]['notices']} notices, extra {rows[-1]['extra']}")
    args.out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
