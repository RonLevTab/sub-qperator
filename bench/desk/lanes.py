"""Lanes: the CRP that opens them, the pickers of their two sites, the habit each keeps, its reference rules."""

from __future__ import annotations

import math
import random
from datetime import date

from bench.desk.config import LAST_SIX_MONTHS
from bench.desk.entities import Component, Customer, Habit, Lane, Site, World
from bench.desk.text import choose, rng_for


def lane_alpha(volume: int, multiplier: float, power: float) -> float:
    return multiplier * (math.sqrt(volume) if power == 0.5 else volume**power)


def crp_choice(rng: random.Random, counts: list[int], alpha: float) -> int:
    """-1 opens a new lane; otherwise a known lane, by how often it was used."""
    n = sum(counts)
    if not counts or rng.random() < alpha / (n + alpha):
        return -1
    return rng.choices(range(len(counts)), weights=counts, k=1)[0]


def repeat_share(world: World, multiplier: float) -> float:
    repeat = total = 0
    for c in world.ordering:
        rng = rng_for(world.seed, world.stream, "crp", c.code)
        counts: list[int] = []
        for day in c.order_dates:
            i = crp_choice(rng, counts, lane_alpha(c.volume, multiplier, world.config.crp_power))
            if i < 0:
                counts.append(1)
            else:
                counts[i] += 1
            if day >= LAST_SIX_MONTHS:
                total += 1
                repeat += i >= 0
    return repeat / total if total else 1.0


def calibrate_crp(world: World, target: float) -> float:
    lo, hi = 0.1, 8.0
    for _ in range(16):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if repeat_share(world, mid) > target else (lo, mid)
    return round((lo + hi) / 2, 4)


def site_pool(world: World, cust: Customer) -> list[Site]:
    pool = world.sites + (world.shared_sites if cust.uses_shared else [])
    return [s for s in pool if s.twin_of is None and s.active and s.kind in ("warehouse", "consignee")]


def pick_market(cust: Customer, rng: random.Random, exclude: str = "BE") -> str:
    items = [(k, v) for k, v in cust.markets.items() if k != exclude]
    return choose(rng, [k for k, _ in items], [v for _, v in items])


def pick_consignee(world: World, cust: Customer, country: str, rng: random.Random) -> Site | None:
    known = [lane.unload for lane in cust.lanes if lane.unload.kind == "consignee" and lane.unload.country == country]
    if known and rng.random() < 0.35:
        return rng.choice(known)
    pool = [s for s in site_pool(world, cust) if s.kind == "consignee" and s.country == country]
    return choose(rng, pool, [s.popularity for s in pool]) if pool else None


def pick_origin(cust: Customer, rng: random.Random) -> Site:
    home_wh = [w for w in cust.warehouses if w.country == cust.country]
    items = cust.plants + home_wh
    return choose(rng, items, [3.0 if i == 0 else 1.5 for i in range(len(cust.plants))] + [1.2] * len(home_wh))


def pick_supplier(world: World, cust: Customer, country: str, rng: random.Random) -> Site | None:
    own = [w for w in cust.warehouses if w.country == country]
    if own and rng.random() < 0.5:
        return rng.choice(own)
    pool = [s for s in site_pool(world, cust) if s.country == country]
    return choose(rng, pool, [s.popularity * (1.0 if s.kind == "consignee" else 0.4) for s in pool]) if pool else None


def pick_be_origin(world: World, cust: Customer, rng: random.Random) -> Site | None:
    be_wh = [w for w in cust.warehouses if w.country == "BE"]
    return rng.choice(be_wh) if be_wh and rng.random() < 0.75 else pick_supplier(world, cust, "BE", rng)


def pick_pair(world: World, cust: Customer, direction: str, rng: random.Random) -> tuple[Site | None, Site | None]:
    if cust.country == "BE":
        if direction == "EXP":
            return pick_origin(cust, rng), pick_consignee(world, cust, pick_market(cust, rng), rng)
        if direction == "DOM":
            return pick_origin(cust, rng), pick_consignee(world, cust, "BE", rng)
        if direction == "IMP":
            return pick_supplier(world, cust, pick_market(cust, rng), rng), pick_origin(cust, rng)
        return (pick_supplier(world, cust, pick_market(cust, rng), rng),
                pick_consignee(world, cust, pick_market(cust, rng), rng))
    if direction == "IMP":
        return pick_origin(cust, rng), pick_consignee(world, cust, "BE", rng)
    if direction == "XTR":
        country = cust.country if rng.random() < 0.15 else pick_market(cust, rng)
        return pick_origin(cust, rng), pick_consignee(world, cust, country, rng)
    if direction == "EXP":
        unload = pick_origin(cust, rng) if rng.random() < 0.6 else pick_consignee(world, cust, cust.country, rng)
        return pick_be_origin(world, cust, rng), unload
    return pick_be_origin(world, cust, rng), pick_consignee(world, cust, "BE", rng)


def make_habit(cust: Customer, rng: random.Random) -> Habit:
    main = choose(rng, list(range(len(cust.goods))), cust.goods_weights)
    g = cust.goods[main]
    r = rng.random()
    if r < 0.7 or (len(g.templates) == 1 and r < 0.85):
        mode = Component(main, g.template)
    elif r < 0.85:
        mode = Component(main, rng.choice([i for i in range(len(g.templates)) if i != g.template]))
    else:
        mode = Component(main, g.template, "lane_weight", delta=rng.choice((-4000, -2000, -1000, 1000)))
    options = [Component(i, cust.goods[i].template) for i in range(len(cust.goods)) if i != main]
    options += [Component(main, t) for t in range(len(g.templates)) if t != mode.template]
    options += [Component(main, g.template, "partial", ratio=x) for x in (0.5, 0.67, 0.75)]
    options = [o for o in options if o != mode]
    stable = rng.random() < 0.75
    p_mode = rng.uniform(0.95, 0.99) if stable else rng.uniform(0.30, 0.60)
    n_alt = (1 if rng.random() < 0.6 else 2) if stable else max(math.floor((1 - p_mode) / p_mode) + 1,
                                                                    rng.randint(2, 4))
    alts = rng.sample(options, k=min(n_alt, len(options)))
    if not alts:
        return Habit("stable", (mode,), (1.0,))
    raw = [rng.uniform(0.6, 1.0) for _ in alts]
    weights = [(1 - p_mode) * w / sum(raw) for w in raw]
    if max(weights) >= p_mode:
        weights = [(1 - p_mode) / len(alts)] * len(alts)
    return Habit("stable" if stable else "mixed", (mode, *alts), (p_mode, *weights))


def new_lane(world: World, cust: Customer, day: date, rng: random.Random, persist: bool = True) -> Lane:
    for _ in range(60):
        direction = choose(rng, list(cust.directions), list(cust.directions.values()))
        load, unload = pick_pair(world, cust, direction, rng)
        if load is None or unload is None or load is unload or (load.uid, unload.uid) in cust.lane_index:
            continue
        lane = Lane(cust.code, len(cust.lanes), load, unload, make_habit(cust, rng), day)
        if world.config.lane_rules:
            lane.load_rule, lane.unload_rule = lane_rules(cust, load, unload, rng)
        if persist:
            cust.lanes.append(lane)
            cust.lane_index[(load.uid, unload.uid)] = lane
        return lane
    return max(cust.lanes, key=lambda x: x.count)


def lane_rules(cust: Customer, load: Site, unload: Site, rng: random.Random) -> tuple[str, str]:
    """A lane's own reference habit: a warehouse hands out pickup numbers, a large DC wants a delivery number."""
    load_rule, unload_rule = cust.load_rule, cust.unload_rule
    if load.kind == "warehouse" and rng.random() < 0.7:
        load_rule = "pickup" if rng.random() < 0.7 else "release"
    elif rng.random() < 0.15:
        load_rule = choose(rng, ["same", "pickup", "prefixed", "empty", "release"], [0.40, 0.25, 0.15, 0.10, 0.10])
    if unload.kind == "consignee" and unload.popularity > 0.5 and rng.random() < 0.6:
        unload_rule = "delivery"
    elif rng.random() < 0.15:
        unload_rule = choose(rng, ["empty", "delivery", "same"], [0.5, 0.3, 0.2])
    return load_rule, unload_rule


def rules(cust: Customer, lane: Lane | None) -> tuple[str, str]:
    """The load and unload reference rule that applies on a lane."""
    if lane is None:
        return cust.load_rule, cust.unload_rule
    return lane.load_rule or cust.load_rule, lane.unload_rule or cust.unload_rule
