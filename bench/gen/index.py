"""The history indexed the way the mail generator reads it, and the draws it serves: a customer, a lane, a contact."""

from __future__ import annotations

import random
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from bench.desk.config import HISTORY_END
from bench.desk.entities import Contact, Customer, Lane, World
from bench.desk.lanes import crp_choice, new_lane
from bench.desk.orders import OrderDraw
from bench.desk.text import choose
from bench.mailgen.lexicon import Lexicon
from sub_qperator.fieldtypes import canonical


@dataclass
class DeskIndex:
    world: World
    lex: dict[str, Lexicon]
    canon: dict[str, str] = field(default_factory=dict)
    by_customer: dict[str, list[OrderDraw]] = field(default_factory=lambda: defaultdict(list))
    lane_rows: dict[tuple[str, str, str], list[OrderDraw]] = field(default_factory=lambda: defaultdict(list))
    lane_owners: dict[tuple[str, str], Counter] = field(default_factory=lambda: defaultdict(Counter))
    site_users: dict[str, Counter] = field(default_factory=lambda: defaultdict(Counter))
    used_codes: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    site_times: dict[tuple[str, str], Counter] = field(default_factory=lambda: defaultdict(Counter))
    recent: Counter = field(default_factory=Counter)
    principals: dict[str, dict[str, list[Lane]]] = field(default_factory=dict)  # warehouse -> customer -> lanes
    big: set[str] = field(default_factory=set)

    def code(self, code: str) -> str:
        return self.canon.get(code, code)


def index_desk(world: World, history: list[OrderDraw], lex: dict[str, Lexicon]) -> DeskIndex:
    desk = DeskIndex(world, lex)
    desk.canon = {e.old: e.new for e in world.drift if e.kind == "site_migration"}
    cutoff = HISTORY_END - timedelta(days=59)
    for o in history:
        c, k = o.customer.code, o.keyed
        lc, uc = desk.code(k["load_site_code"]), desk.code(k["unload_site_code"])
        desk.by_customer[c].append(o)
        desk.lane_rows[(c, lc, uc)].append(o)
        desk.lane_owners[(lc, uc)][c] += 1
        desk.site_users[lc][c] += 1
        desk.site_users[uc][c] += 1
        desk.used_codes[c].update((k["load_site_code"], k["unload_site_code"]))
        desk.site_times[("load_time", lc)][canonical(k["load_time"])] += 1
        desk.site_times[("unload_time", uc)][canonical(k["unload_time"])] += 1
        desk.recent[c] += o.day >= cutoff
    for cust in world.ordering:
        for lane in cust.lanes:
            if lane.load.kind == "warehouse" and lane.count:
                code = desk.code(lane.load.code_at(HISTORY_END))
                desk.principals.setdefault(code, {}).setdefault(cust.code, []).append(lane)
    return desk


def pick_customer(desk: DeskIndex, rng: random.Random, warehouse: bool) -> Customer:
    pool = [c for c in desk.world.ordering if desk.recent[c.code] > 0
            and (not warehouse or any(lane.load.kind == "warehouse" for lane in c.lanes))]
    return choose(rng, pool, [desk.recent[c.code] for c in pool])


def pick_lane(desk: DeskIndex, cust: Customer, rng: random.Random, day: date, warehouse: bool) -> tuple[Lane, bool]:
    lanes = [lane for lane in cust.lanes if not warehouse or lane.load.kind == "warehouse"]
    i = crp_choice(rng, [lane.count for lane in lanes], cust.alpha)
    if i >= 0:
        return lanes[i], False
    for _ in range(8):
        lane = new_lane(desk.world, cust, day, rng, persist=False)
        if all(lane is not x for x in cust.lanes) and (not warehouse or lane.load.kind == "warehouse"):
            return lane, True
    return lanes[0], False


def identifiable(desk: DeskIndex, cust: Customer, lane: Lane, day: date) -> bool:
    """Whether the history alone tells whose order a warehouse sends: the lane, or the warehouse, is this customer's."""
    lc, uc = (desk.code(c) for c in lane.codes_at(day))
    owners = desk.lane_owners.get((lc, uc))
    if owners:
        return set(owners) == {cust.code}
    return set(desk.site_users.get(lc, {})) <= {cust.code}


def pick_stale(desk: DeskIndex, cust: Customer, lane: Lane, day: date) -> OrderDraw | None:
    """An order of the last 45 days a reply may quote, on the same lane when there is one."""
    recent = [o for o in desk.by_customer[cust.code]
              if day - timedelta(days=45) <= o.day < day and o.keyed["customer_reference"]]
    same = [o for o in recent if o.lane is lane]
    return (same or recent)[-1] if recent else None


def pick_contact(cust: Customer, rng: random.Random) -> Contact:
    return choose(rng, cust.contacts, [3.0] + [1.0] * (len(cust.contacts) - 1))


def lane_history(desk: DeskIndex, cust: Customer, lane: tuple[str, str]) -> list[OrderDraw]:
    """The customer's orders on the lane, or all its orders when the lane is new."""
    rows = desk.lane_rows.get((cust.code, desk.code(lane[0]), desk.code(lane[1])), [])
    return rows or desk.by_customer[cust.code]
