"""A split: a pool of candidate mails, the natural share kept, boosters added for the hard tags, then its files."""

from __future__ import annotations

import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

from pydantic import TypeAdapter

from bench.desk.config import TZ
from bench.desk.stated import draw_style
from bench.desk.text import choose, rng_for
from bench.gen.candidate import Candidate
from bench.gen.index import DeskIndex
from bench.gen.multi import LAYOUTS, draw_list
from bench.gen.setups import HARD, SplitPlan
from bench.gen.single import single_order
from bench.mailgen.eml import message_bytes
from bench.truth import TruthRecord

V1_OMITS = {"order_index", "order_count"}  # desk v1 truth files were frozen before these fields
RECORDS = TypeAdapter(list[TruthRecord])


def draw_received(rng: random.Random, plan: SplitPlan) -> datetime:
    """A moment in the split's days: working days, Saturdays rarely, office hours peaking mid-morning."""
    days = [plan.first + timedelta(days=i) for i in range((plan.last - plan.first).days + 1)]
    day = choose(rng, days, [1.0 if d.weekday() < 5 else 0.06 if d.weekday() == 5 else 0.0 for d in days])
    minutes = int(rng.triangular(6.5 * 60, 18 * 60, 9.5 * 60))
    return datetime(day.year, day.month, day.day, minutes // 60, minutes % 60, rng.randint(0, 59), tzinfo=TZ)


def draw_candidate(desk: DeskIndex, plan: SplitPlan, k: int, keys: list[str]) -> Candidate | None:
    rng = rng_for(desk.world.seed, "mail", plan.name, k)
    style, inner = draw_style(rng, desk.world.config.style_rates())
    received = draw_received(rng, plan)
    if style == "list":
        return draw_list(desk, plan, k, keys, rng, received)
    return single_order(desk, plan, k, keys, rng, style, inner, received)


def layout_of(c: Candidate) -> str:
    return c.style.rsplit(":", 1)[-1]


def quotas(n: int) -> dict[str, int]:
    """n lists shared over the layouts by their rates, largest remainders first."""
    raw = {k: v * n for k, v in LAYOUTS.items()}
    out = {k: int(v) for k, v in raw.items()}
    for k in sorted(raw, key=lambda k: out[k] - raw[k])[: n - sum(out.values())]:
        out[k] += 1
    return out


def make_split(desk: DeskIndex, plan: SplitPlan, keys: list[str]) -> list[Candidate]:
    pool = [c for k in range(plan.pool) if (c := draw_candidate(desk, plan, k, keys)) is not None]
    want = round(plan.lists * plan.natural)
    multi = [c for c in pool if len(c.parts) > 1]
    lists_ = [c for layout, n in quotas(want).items() for c in [x for x in multi if layout_of(x) == layout][:n]]
    picked = {c.index for c in lists_}
    lists_ += [c for c in multi if c.index not in picked][: want - len(lists_)]
    singles = [c for c in pool if len(c.parts) == 1]
    quotes = [c for c in singles if c.style.startswith("quote_booking")][: plan.quotes]
    picked = {c.index for c in quotes}
    singles = quotes + [c for c in singles if c.index not in picked][: plan.natural - len(lists_) - len(quotes)]
    natural = sorted(lists_ + singles, key=lambda c: c.index)
    taken = {c.index for c in natural}
    boosters = select_boosters(natural, [c for c in pool if c.index not in taken], plan)
    chosen = sorted(natural + boosters, key=lambda c: (c.received, c.index))
    for n, cand in enumerate(chosen, 1):
        cand.mail_id = f"{plan.name}-{n:03d}"
    return chosen


def select_boosters(natural: list[Candidate], rest: list[Candidate], plan: SplitPlan) -> list[Candidate]:
    need = {t: plan.minimum - sum(t in c.tags for c in natural) for t in HARD}
    if plan.principals:
        need["multi_principal"] = plan.principals - sum("multi_principal" in c.tags for c in natural)
    pool = [c for c in rest if set(c.tags) & set(need)]
    chosen: list[Candidate] = []
    cap = round(plan.lists * plan.boosters)  # the boosters keep the natural share of lists
    while len(chosen) < plan.boosters and pool:
        n_lists = sum(len(c.parts) > 1 for c in chosen)
        singles_left = not plan.lists or len(chosen) - n_lists < plan.boosters - cap
        open_pool = [c for c in pool if (len(c.parts) == 1 and singles_left) or len(c.parts) > 1 and (
            ("multi_principal" in c.tags and need["multi_principal"] > 0)
            or ("multi_principal" not in c.tags and n_lists < cap))]
        if not open_pool:
            break
        best = max(open_pool, key=lambda c: (sum(max(need[t], 0) for t in c.tags if t in need), -c.index))
        pool.remove(best)
        best.booster = True
        chosen.append(best)
        for t in best.tags:
            if t in need:
                need[t] -= 1
    short = {t: n for t, n in need.items() if n > 0}
    if short:
        print(f"warning: {plan.name} is short of {short}", file=sys.stderr)
    return chosen


def write_split(out: Path, split: str, chosen: list[Candidate], single: bool = True) -> None:
    """One truth file per mail: a record (desk v1, frozen in that shape) or a list of records, one per order."""
    mails, truths = out / "mails" / split, out / "truth" / split
    mails.mkdir(parents=True, exist_ok=True)
    truths.mkdir(parents=True, exist_ok=True)
    for c in chosen:
        (mails / f"{c.mail_id}.eml").write_bytes(message_bytes(**c.eml))
        records = [TruthRecord(mail_id=c.mail_id, split=split, booster=c.booster, received_at=c.received,  # type: ignore[arg-type]
                               sender=c.sender, customer_code=p.customer, lane=p.lane, style=c.style, language=c.lang,
                               template_ids=c.template_ids, has_pdf=c.has_pdf, fields=p.fields, challenges=p.tags,
                               challenge_detail=p.detail, order_index=i, order_count=len(c.parts))
                   for i, p in enumerate(c.parts)]
        text = (records[0].model_dump_json(indent=2, exclude=V1_OMITS) if single
                else RECORDS.dump_json(records, indent=2).decode("utf-8"))
        (truths / f"{c.mail_id}.json").write_text(text + "\n", encoding="utf-8", newline="\n")
