"""Drift: a customer renames goods, switches equipment, reweighs, moves a site, changes references."""

from __future__ import annotations

import random
from datetime import date

from bench.desk.calendar import working_days
from bench.desk.catalog import CREF_FORMATS, EQUIPMENT_SWITCH, RENAME_SUFFIXES
from bench.desk.config import DRIFT_FROM, DRIFT_TO, HISTORY_END
from bench.desk.entities import Customer, DriftEvent, World
from bench.desk.loads import round_to
from bench.desk.sites import migrate
from bench.desk.text import choose

DRIFT_KINDS = {"goods_rename": 0.25, "equipment_switch": 0.2, "site_migration": 0.15, "weight_change": 0.2,
               "reference_format": 0.1, "department_change": 0.1}


def plan_drift(world: World, rng: random.Random, share: float = 0.3) -> None:
    eligible = [c for c in world.ordering if c.start <= world.config.drift_by and c.end == HISTORY_END and c.volume >= 15]
    keys = [c for c in eligible if c.tier == "key"]
    chosen = [c for c in eligible if c.tier == "giant"] + rng.sample(keys, k=min(4, len(keys)))
    rest = [c for c in eligible if c.tier not in ("key", "giant")]
    chosen += rng.sample(rest, k=min(len(rest), round(share * len(world.ordering)) - len(chosen)))
    window = working_days(DRIFT_FROM, DRIFT_TO)
    migrations = 0
    for cust in sorted(chosen, key=lambda c: c.code):
        kinds: list[str] = []
        while len(kinds) < (3 if cust.tier == "giant" else 1 if rng.random() < 0.65 else 2):
            kind = choose(rng, list(DRIFT_KINDS), list(DRIFT_KINDS.values()))
            if kind not in kinds:
                kinds.append(kind)
        for kind in kinds:
            event = apply_drift(world, cust, kind, rng.choice(window), rng, migrations % 2 == 0)
            if event is not None:
                migrations += kind == "site_migration"
                cust.drift.append(event)
                world.drift.append(event)


def apply_drift(world: World, cust: Customer, kind: str, day: date, rng: random.Random,
                old_active: bool) -> DriftEvent | None:
    gi = 0 if rng.random() < 0.7 else rng.randrange(len(cust.goods))
    g = cust.goods[gi]
    if kind == "goods_rename" and not g.rename:
        g.rename = (day, g.spec.name + rng.choice(RENAME_SUFFIXES))
        return DriftEvent(cust.code, kind, "goods_description", day, g.spec.name, g.rename[1], gi)
    if kind == "equipment_switch" and not g.switch and g.templates[g.template].equipment in EQUIPMENT_SWITCH:
        old = g.templates[g.template].equipment
        g.switch = (day, old, EQUIPMENT_SWITCH[old])
        return DriftEvent(cust.code, kind, "equipment_type", day, old, g.switch[2], gi)
    if kind == "weight_change" and not g.reweigh and g.templates[g.template].weight >= 4000:
        base = g.templates[g.template].weight
        new = min(28000, round_to(base * rng.choice((0.85, 0.88, 0.9, 1.08, 1.1, 1.12)), 500))
        if new != base:
            g.reweigh = (day, new)
            return DriftEvent(cust.code, kind, "gross_weight_kg", day, str(base), str(new), gi)
    if kind == "site_migration":
        plants = [p for p in cust.plants if p.successor is None]
        site = plants[0] if rng.random() < 0.7 else rng.choice(plants)
        successor = migrate(world, site, day, rng, old_active)
        return DriftEvent(cust.code, kind, "site", day, site.code, successor.code)
    if kind == "reference_format":
        cust.ref_switch = (day, rng.choice([f for f in CREF_FORMATS if f not in cust.ref_formats]))
        return DriftEvent(cust.code, kind, "customer_reference", day, cust.ref_formats[0], cust.ref_switch[1])
    if kind == "department_change" and not cust.key_account:
        cust.ka_from = day
        return DriftEvent(cust.code, kind, "department_code", day, "", "KA1")
    return None
