"""Load shapes: a habit's standard load on a day, its spread on a lane, a one-off change, what ships."""

from __future__ import annotations

import random
from dataclasses import replace
from datetime import date
from decimal import Decimal

from bench.desk.catalog import BOX45, BOX77, EQUIPMENT_ONE_OFF, MEGA, REEF, TAUT
from bench.desk.entities import Component, Customer, Lane, LoadShape
from sub_qperator.fieldtypes import canonical


def round_to(value: float, step: int) -> int:
    return max(step, round(value / step) * step)


def loading_meters(equipment: str, li: str, package: str, count: int) -> Decimal:
    if li == "LTL":
        per = Decimal("0.4") if package in ("PLT", "CRATE") else Decimal("0.8")
        return min(Decimal("13.6"), max(Decimal("0.4"), per * count)).normalize()
    return Decimal("7.7") if equipment == BOX77 else Decimal("13.6")


def component_shape(cust: Customer, comp: Component, day: date) -> LoadShape:
    g = cust.goods[comp.goods]
    tmpl = g.templates[comp.template]
    equipment = g.switch[2] if g.switch and day >= g.switch[0] and tmpl.equipment == g.switch[1] else tmpl.equipment
    weight = g.reweigh[1] if g.reweigh and day >= g.reweigh[0] and comp.template == g.template else tmpl.weight
    count, li = tmpl.count, tmpl.li
    if comp.variant == "partial":
        count = max(1, round(count * comp.ratio)) if count > 1 else 1
        weight = round_to(weight * comp.ratio, 500)
    elif comp.variant == "lane_weight":
        weight = max(2000, weight + comp.delta)
    elif comp.variant == "groupage":
        count, li, weight = max(2, count // 4), "LTL", round_to(weight * max(2, count // 4) / count, 50)
    return LoadShape(g.name_at(day), g.spec.group, equipment, li, tmpl.package, count, weight,
                     loading_meters(equipment, li, tmpl.package, count))


def field_distribution(cust: Customer, lane: Lane, day: date, key: str,
                       given: dict[str, str] | None = None) -> dict[str, float]:
    """The habit's spread of one field on a lane that day, narrowed by what the mail stated when it can be."""
    pairs = [(component_shape(cust, c, day), w) for c, w in zip(lane.habit.components, lane.habit.weights)]
    if given:
        kept = [(p, w) for p, w in pairs if all(canonical(p.value(k)) == v for k, v in given.items())]
        pairs = kept or pairs
    total = sum(w for _, w in pairs)
    out: dict[str, float] = {}
    for p, w in pairs:
        out[canonical(p.value(key))] = out.get(canonical(p.value(key)), 0.0) + w / total
    return out


def distribution_mode(dist: dict[str, float]) -> tuple[str, float]:
    return min(dist.items(), key=lambda kv: (-round(kv[1], 9), kv[0]))


def deviate(p: LoadShape, kind: str, rng: random.Random) -> LoadShape | None:
    """A mail's one-off change to the standard load, or None when the load cannot take it."""
    if kind == "equipment":
        new = REEF if p.group == "FOOD" and p.equipment in (TAUT, MEGA, BOX45) else EQUIPMENT_ONE_OFF.get(p.equipment)
        if new:
            return replace(p, equipment=new, ldm=loading_meters(new, p.li, p.package, p.count))
    if kind == "fewer" and p.count >= 4:
        count = max(1, round(p.count * rng.uniform(0.45, 0.75)))
        return replace(p, count=count, weight=round_to(p.weight * count / p.count, 10))
    if kind == "half" and p.weight >= 8000:
        weight = round_to(p.weight * rng.uniform(0.4, 0.6), 1000)
        count = max(1, round(p.count * weight / p.weight)) if p.count > 1 else 1
        return replace(p, count=count, weight=weight)
    if kind == "groupage" and p.li == "FTL" and p.package in ("PLT", "CRATE", "BIGBAG"):
        count = max(2, p.count // 4)
        return replace(p, li="LTL", count=count, weight=round_to(p.weight * count / p.count, 50),
                       ldm=loading_meters(p.equipment, "LTL", p.package, count))
    return None


def jitter(p: LoadShape, rng: random.Random) -> LoadShape:
    """What actually ships: count and weight move a little around the standard."""
    count, weight = p.count, p.weight
    if count >= 4 and rng.random() < 0.25:
        count = max(1, count - max(1, count // 20) * rng.randint(1, 4))
        weight = round_to(weight * count / p.count, 10)
    elif rng.random() < 0.5:
        weight = round_to(weight * (1 + max(-0.08, min(0.08, rng.gauss(0, 0.03)))), 10)
    return replace(p, count=count, weight=min(weight, 29000))
