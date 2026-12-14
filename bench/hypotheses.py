"""The pre-registered hypotheses of desk v2 (bench/PREREGISTRATION.md), computed from the scored test runs.

    uv run python -m bench.hypotheses --data data/desk-v2
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from typing import Any

from bench.score import HOURS, ROOT, RunScores, _by_mail, cell_rate, load_run
from bench.stats import bootstrap, mcnemar_exact
from sub_qperator.profile import load_profile

Mails = dict[str, list[Any]]
Stat = Callable[[Mails, list[str]], float]


def run_id(arm: str, version: str) -> str:
    return f"v2-{arm}-test-csv-low-r1-p{version}"


def paired(a: Mails, b: Mails, ids: list[str], stat: Stat) -> dict[str, float]:
    """b minus a, with the 95% interval over resampled mails."""
    lo, hi = bootstrap(ids, lambda sample: stat(b, sample) - stat(a, sample))
    return {"value": stat(b, ids) - stat(a, ids), "lo": lo, "hi": hi}


def habit(core: set[str], tag: str | None = None) -> Stat:
    return lambda m, sample: cell_rate([s for i in sample for s in m[i] if tag is None or tag in s.challenges], {"habit", "rule"}, core)


def ready_share(core: set[str]) -> Stat:
    return lambda m, sample: sum(sum(s.edits(core) == 0 for s in m[i]) / len(m[i]) for i in sample) / len(sample)


def wrong_fills(core: set[str]) -> Stat:
    def stat(m: Mails, sample: list[str]) -> float:
        orders = [s for i in sample for s in m[i]]
        return 100 * sum(s.verdicts[k] in ("WRONG", "SPURIOUS") for s in orders for k in core) / len(orders)
    return stat


def count_right(run: RunScores, m: Mails, ids: list[str]) -> int:
    return sum(1 for i in ids if not any(s.missed for s in m[i]) and run.extra_orders.get(i, 0) == 0)


def hypotheses(runs: dict[str, RunScores], core: set[str]) -> dict[str, dict[str, Any]]:
    m = {arm: _by_mail(r.orders) for arm, r in runs.items()}
    p, k, b = m["full_focus"], m["keyed"], m["bm25"]
    ids = sorted(set(p) & set(k) & set(b))
    tagged = {t: [i for i in ids if any(t in s.challenges for s in p[i])] for t in ("big_customer", "multi_load")}
    ready_p = {(s.mail_id, s.order_index) for i in ids for s in p[i] if s.edits(core) == 0}
    ready_k = {(s.mail_id, s.order_index) for i in ids for s in k[i] if s.edits(core) == 0}
    out = {
        "H1": paired(k, p, ids, habit(core)),
        "H2": paired(k, p, ids, ready_share(core)) | {
            "ready_p": len(ready_p), "ready_keyed": len(ready_k),
            "mcnemar_p": mcnemar_exact(len(ready_p - ready_k), len(ready_k - ready_p))},
        "G": paired(k, p, ids, wrong_fills(core)),
        "H3": paired(k, p, tagged["big_customer"], habit(core, "big_customer")),
        "H4": paired(k, p, tagged["multi_load"], habit(core, "multi_load")) | {
            "count_right_p": count_right(runs["full_focus"], p, tagged["multi_load"]),
            "count_right_keyed": count_right(runs["keyed"], k, tagged["multi_load"]), "mails": len(tagged["multi_load"])},
        "H5": paired(b, p, ids, habit(core)),
    }
    for name in ("H1", "H2", "H3"):
        out[name]["holds"] = out[name]["lo"] > 0
    out["G"]["holds"] = out["G"]["hi"] <= 2
    out["H4"]["holds"] = out["H4"]["lo"] > 0 and out["H4"]["count_right_p"] >= out["H4"]["count_right_keyed"]
    out["H5"]["holds"] = out["H5"]["lo"] > -0.01
    return out


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="data/desk-v2")
    parser.add_argument("--version", default="5")
    args = parser.parse_args(argv)
    profile = load_profile(ROOT / "profiles" / "road-freight.yaml")
    core = {f.key for f in profile.fields} - HOURS
    runs = {arm: load_run(run_id(arm, args.version), ROOT / args.data) for arm in ("full_focus", "keyed", "bm25")}
    out = hypotheses(runs, core)
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "hypotheses.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    for name, h in out.items():
        scale = 1 if name == "G" else 100
        extra = {key: v for key, v in h.items() if key not in ("value", "lo", "hi", "holds")}
        print(f"{name}: {scale * h['value']:+.1f} [{scale * h['lo']:+.1f}, {scale * h['hi']:+.1f}] "
              f"{'holds' if h['holds'] else 'does not hold'} {extra if extra else ''}")


if __name__ == "__main__":
    main()
