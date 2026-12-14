"""Does Snap keep every order and set the rest aside? Bench order mails plus the made-up rest of the inbox.

    uv run python -m bench.triage_eval --splits dev test
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sub_qperator.engine.client import load_env
from sub_qperator.engine.triage import SnapClassifier
from sub_qperator.mail import parse_mime

ROOT = Path(__file__).resolve().parents[1]


def cases(splits: list[str], data: Path) -> list[tuple[Path, str, str]]:
    found = [(p, "order", "bench_order") for s in splits for p in sorted((data / "mails" / s).glob("*.eml"))]
    labels = json.loads((ROOT / "data" / "triage" / "labels.json").read_text(encoding="utf-8"))
    found += [(ROOT / "data" / "triage" / "mails" / name, v["want"], v["label"]) for name, v in labels.items()]
    return found


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--splits", nargs="*", default=["dev"])
    parser.add_argument("--data", default="data/desk-v1")
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args(argv)
    load_env(ROOT / ".env")
    classifier = SnapClassifier()

    def run(case: tuple[Path, str, str]) -> dict:
        path, want, label = case
        mail, _ = parse_mime(path.read_bytes())
        t = classifier.classify(mail)
        return {"mail": path.name, "want": want, "label": label, "got": t.decision, "category": t.category,
                "confidence": t.confidence, "order_probability": t.order_probability, "latency_ms": t.latency_ms}

    with ThreadPoolExecutor(args.workers) as pool:
        results = list(pool.map(run, cases(args.splits, ROOT / args.data)))
    orders = [r for r in results if r["want"] == "order"]
    rest = [r for r in results if r["want"] == "not_order"]
    kept = sum(r["got"] == "order" for r in orders)
    set_aside = sum(r["got"] == "not_order" for r in rest)
    print(f"orders read: {kept}/{len(orders)}; other mails set aside: {set_aside}/{len(rest)}")
    print("by label (got order / n):", {k: f"{sum(r['got'] == 'order' for r in results if r['label'] == k)}/{n}"
                                         for k, n in Counter(r["label"] for r in results).items()})
    for r in results:
        if (r["got"] == "order") != (r["want"] == "order"):
            print(f"  wrong: {r['mail']} want {r['want']} ({r['label']}), got {r['category']} {r['confidence']:.2f}")
    latency = sorted(r["latency_ms"] for r in results)
    summary = {"orders": len(orders), "orders_read": kept, "others": len(rest), "others_set_aside": set_aside,
               "latency_ms_p50": statistics.median(latency), "latency_ms_p95": latency[int(0.95 * (len(latency) - 1))],
               "results": results}
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "triage.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(f"latency p50 {summary['latency_ms_p50']} ms, p95 {summary['latency_ms_p95']} ms")


if __name__ == "__main__":
    main()
