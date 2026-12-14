"""The challenge tags an order carries: what makes it hard for a reader, recomputable from the files."""

from __future__ import annotations

from typing import Any

from bench.desk.entities import SHAPE_FIELDS, Customer
from bench.desk.orders import OrderDraw
from bench.gen.bayes import CATEGORICAL, mode_of
from bench.gen.index import DeskIndex, lane_history
from bench.gen.render import Rendered
from bench.mailgen.lexicon import Picker
from bench.truth import CHALLENGES, FieldTruth
from sub_qperator.fieldtypes import canonical


def names_customer(text: str, cust: Customer) -> bool:
    low = text.casefold()
    return any(x.casefold() in low for x in (cust.name, cust.short, cust.email_domain))


def drifted(desk: DeskIndex, draw: OrderDraw, fields: dict[str, FieldTruth], sites: dict[str, Any]) -> list[dict]:
    """Drift events that changed a field the history decides, where the new value is not the all-history mode."""
    cust, day = draw.customer, draw.day
    lane = (fields["load_site_code"].expected, fields["unload_site_code"].expected)
    out = []
    for e in cust.drift:
        if e.day > day:
            continue
        keys = [e.field] if e.field != "site" else [k for k in ("load_site_code", "unload_site_code")
                                                       if fields[k].expected == e.new]
        for key in keys:
            ft = fields[key]
            by_history = not ft.stated or len(sites.get(key, {}).get("candidates", [])) >= 2
            if not by_history or ft.expected != e.new:
                continue
            mode = mode_of([canonical(o.keyed[key]) for o in lane_history(desk, cust, lane)])[0]
            if mode != ft.expected:
                out.append({"kind": e.kind, "field": key, "day": e.day.isoformat(), "new": e.new, "history_mode": mode})
    return out


def differs(key: str, stated: str, habit: str) -> bool:
    if key in CATEGORICAL:
        return stated != habit
    a, b = float(stated), float(habit)
    if key == "package_count":
        return a != b and abs(a - b) / b >= 0.15
    if key == "gross_weight_kg":
        return abs(a - b) / b >= 0.10
    return abs(a - b) >= 1.0


def overridden(fields: dict[str, FieldTruth], modes: dict[str, Any]) -> dict[str, Any]:
    return {key: {"stated": fields[key].expected, "habit": modes[key]["habit_mode"]}
            for key in SHAPE_FIELDS if fields[key].stated
            and differs(key, fields[key].expected, modes[key]["habit_mode"])}


def challenge_tags(desk: DeskIndex, draw: OrderDraw, fields: dict[str, FieldTruth], text: str, r: Rendered,
                   is_new: bool, detail: dict[str, Any], decoys: list[str], pick: Picker,
                   modes: dict[str, Any]) -> list[str]:
    cust, lane, day = draw.customer, draw.lane, draw.day
    tags: set[str] = set()
    detail["sender_domain"] = r.sender_domain
    if r.sender_domain != cust.email_domain:
        tags.add("sender_not_customer")
        if not names_customer(text, cust):
            tags.add("principal_unnamed")
    if cust.shared_domain:
        detail["shared_domain"] = sorted(c.code for c in desk.world.customers if c.email_domain == cust.email_domain)
    drift = drifted(desk, draw, fields, detail["sites"])
    if drift:
        tags.add("drifted_habit")
        detail["drift"] = drift
    if is_new:
        tags.add("new_lane")
    elif lane.last is not None and (day - lane.last).days > 60:
        tags.add("old_lane")
    detail["lane_last_order"] = lane.last.isoformat() if lane.last and not is_new else ""
    if any(len(v["candidates"]) >= 2 for v in detail["sites"].values()):
        tags.add("ambiguous_site")
    overrides = overridden(fields, modes)
    if overrides:
        tags.add("mail_overrides_habit")
        detail["overrides"] = overrides
    if decoys and fields["customer_reference"].stated:
        tags.add("reference_shape")
        detail["decoys"] = decoys
    if r.stale is not None:
        tags.add("quoted_stale_order")
        detail["stale_order"] = {"order_no": r.stale.order_no, "customer_reference": r.stale.keyed["customer_reference"]}
    if detail["load_date_kind"] == "relative":
        tags.add("relative_date")
    if detail["load_date_kind"] == "vague":
        tags.add("date_is_week")
    unseen = [i for i in pick.used if i in desk.lex[i.split(".")[0]].test_only]
    if unseen:
        tags.add("unseen_template")
        detail["unseen_ids"] = sorted(set(unseen))
    return [t for t in CHALLENGES if t in tags]
