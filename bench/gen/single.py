"""A mail about one load: the customer or its warehouse writes, perhaps forwarded, replying, or booking a quote."""

from __future__ import annotations

import random
from datetime import datetime

from bench.desk.orders import draw_order
from bench.desk.stated import draw_plan
from bench.gen.candidate import Candidate
from bench.gen.describe import decoys_for, describe_order
from bench.gen.index import DeskIndex, identifiable, pick_contact, pick_customer, pick_lane, pick_stale
from bench.gen.render import eml_fields, mail_text, render, sender_line
from bench.gen.setups import SplitPlan
from bench.gen.truth import check_surfaces, make_part, truth_fields


def single_order(desk: DeskIndex, plan: SplitPlan, k: int, keys: list[str], rng: random.Random, style: str,
                 inner: str, received: datetime) -> Candidate | None:
    day = received.date()
    cust = pick_customer(desk, rng, style == "warehouse")
    lane, is_new = pick_lane(desk, cust, rng, day, style == "warehouse")
    if style == "warehouse" and lane.load.kind != "warehouse":
        style = inner = "formal"
    stale = pick_stale(desk, cust, lane, day) if style == "quoted" else None
    if style == "quoted" and stale is None:
        style = inner
    draw = draw_order(desk.world, cust, lane, day, draw_plan(rng, style, inner, cust, lane), rng)
    pick = plan.picker(rng)
    contact = rng.choice(lane.load.operator.contacts) if style == "warehouse" else pick_contact(cust, rng)
    lex = desk.lex[contact.lang]
    content, surf, detail = describe_order(desk, draw, pick, lex)
    warehouse = style == "warehouse"
    content.decoys = decoys_for(cust, rng, day) if content.cref and rng.random() < (0.6 if warehouse else 0.3) else []
    detail["principal_named"] = rng.random() < 0.5 or not identifiable(desk, cust, lane, day)
    key = f"{desk.world.seed}|{plan.name}|{k}"
    rendered = render(desk, draw, style, inner, content, detail, pick, contact, lex, received, key, stale)
    fields = truth_fields(draw, surf, rendered.identity, keys)
    text = mail_text(rendered)
    check_surfaces(fields, text, f"{plan.name}-{k}")
    part = make_part(desk, draw, fields, text, rendered, is_new, detail, content.decoys, pick, set())
    if part is None:
        return None
    label = f"{style}:{inner}" if style in ("forward", "quoted", "quote_booking") else style
    return Candidate(plan.name, k, received, label, lex.lang, sender_line(rendered), eml_fields(rendered, received, key),
                     [part], list(dict.fromkeys(pick.used)))
