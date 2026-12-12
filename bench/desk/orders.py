"""One order: a lane's habit drawn on a day, with the dates, times and references the desk keys."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, time, timedelta
from typing import Any

from bench.desk.calendar import add_working_days, next_working_day, transit_days
from bench.desk.entities import Customer, Lane, LoadShape, Site, World
from bench.desk.lanes import rules
from bench.desk.loads import component_shape, deviate, jitter
from bench.desk.stated import StatedPlan
from bench.desk.text import make_ref

LEAD_DAYS = tuple(range(15))
LEAD_WEIGHTS = (0.08, 0.38, 0.22, 0.11, 0.06, 0.04, 0.03, 0.02, 0.015, 0.01, 0.01, 0.005, 0.005, 0.005, 0.005)


@dataclass
class OrderDraw:
    """One order: the habit component drawn, the load that shipped, its dates and numbers, and the keyed row."""

    customer: Customer
    lane: Lane
    day: date
    plan: StatedPlan
    component: int
    standard: LoadShape
    actual: LoadShape
    deviation: str | None
    load_date: date
    unload_date: date
    load_time: time | None
    unload_time: time | None
    reference: str
    pickup: str | None
    delivery: str | None
    keyed: dict[str, Any] = field(default_factory=dict)
    order_no: str = ""

    @property
    def family(self) -> str:
        """The goods family of the habit component the order was drawn from."""
        return self.customer.goods[self.lane.habit.components[self.component].goods].spec.family


def department(cust: Customer, load: Site, unload: Site, day: date) -> str:
    if cust.is_key_account(day):
        return "KA1"
    lb, ub = load.country == "BE", unload.country == "BE"
    return "DOM" if lb and ub else "EXP" if lb else "IMP" if ub else "XTR"


def unique_ref(world: World, pattern: str, rng: random.Random, day: date) -> str:
    for _ in range(100):
        ref = make_ref(pattern, rng, day)
        if ref not in world.used_refs:
            world.used_refs.add(ref)
            return ref
    raise RuntimeError(pattern)


def stated_time(usual: time | None, rng: random.Random, unload: bool) -> time:
    if usual is not None and rng.random() < 0.5:
        return usual
    base = usual.hour * 60 + usual.minute if usual else (8 if unload else 9) * 60
    minutes = max(5 * 60, min(17 * 60, base + rng.choice((-120, -90, -60, -30, 30, 60, 90, 120, 180, 240))))
    return time(minutes // 60, minutes % 60)


def shipped(standard: LoadShape, plan: StatedPlan, rng: random.Random) -> tuple[LoadShape, str | None]:
    """What ships: the standard with jitter, or the mail's one-off change when the load can take it."""
    actual, deviation = jitter(standard, rng), None
    if plan.deviation:
        changed = deviate(standard, plan.deviation, rng)
        if changed is not None:
            actual, deviation = changed, plan.deviation
    return actual, deviation


def draw_dates(lane: Lane, day: date, rng: random.Random, load_date: date | None) -> tuple[date, date]:
    """The load date (a few working days ahead unless given) and the unload date after transit."""
    if load_date is None:
        lead = rng.choices(LEAD_DAYS, weights=LEAD_WEIGHTS, k=1)[0]
        load_date = day if lead == 0 else add_working_days(day, lead)
    return load_date, next_working_day(load_date + timedelta(days=transit_days(lane.load, lane.unload)))


def draw_references(world: World, cust: Customer, lane: Lane, day: date,
                    rng: random.Random) -> tuple[str, str | None, str | None]:
    """The customer's reference, and the pickup and delivery numbers the lane's rules ask for."""
    load_rule, unload_rule = rules(cust, lane)
    patterns = cust.ref_patterns_at(day)
    reference = unique_ref(world, patterns[0] if len(patterns) == 1 or rng.random() < 0.7 else patterns[1], rng, day)
    pickup = None
    if load_rule in ("pickup", "release"):
        fmt = cust.pickup_format if load_rule == "pickup" else cust.release_format
        pickup = unique_ref(world, fmt, rng, day)
    delivery = unique_ref(world, cust.delivery_format, rng, day) if unload_rule == "delivery" else None
    return reference, pickup, delivery


def keyed_row(d: OrderDraw) -> dict[str, Any]:
    """The row the desk keys: stated fields as shipped, the rest as the lane's standard that day."""
    cust, lane, plan, actual, standard = d.customer, d.lane, d.plan, d.actual, d.standard
    load_rule, unload_rule = rules(cust, lane)
    cref = d.reference if plan.customer_reference else None
    load_ref = {"same": cref, "prefixed": f"{cust.abbr}-{cref}" if cref else None, "empty": None}.get(
        load_rule, d.pickup if plan.load_reference else None)
    unload_ref = {"same": cref, "empty": None}.get(unload_rule, d.delivery if plan.unload_reference else None)
    load_code, unload_code = lane.codes_at(d.day)
    return {
        "customer_code": cust.code,
        "invoice_party_code": cust.invoice_code,
        "customer_reference": cref,
        "office_code": cust.office,
        "department_code": department(cust, lane.load, lane.unload, d.day),
        "load_indicator": actual.li if plan.load_indicator else standard.li,
        "equipment_type": actual.equipment if plan.equipment else standard.equipment,
        "load_site_code": load_code,
        "load_date": d.load_date,
        "load_time": d.load_time if plan.load_time else lane.load.load_hour,
        "load_reference": load_ref,
        "unload_site_code": unload_code,
        "unload_date": d.unload_date,
        "unload_time": d.unload_time if plan.unload_time else lane.unload.unload_hour,
        "unload_reference": unload_ref,
        "goods_description": standard.goods,
        "product_group": standard.group,
        "package_type": actual.package if plan.package else standard.package,
        "package_count": actual.count if plan.package else standard.count,
        "gross_weight_kg": actual.weight if plan.weight else standard.weight,
        "loading_meters": actual.ldm if plan.loading_meters else standard.ldm,
    }


def draw_order(world: World, cust: Customer, lane: Lane, day: date, plan: StatedPlan, rng: random.Random,
               load_date: date | None = None) -> OrderDraw:
    """One order: stated fields keyed as shipped (with jitter), the rest as the lane's standard that day."""
    k = rng.choices(range(len(lane.habit.components)), weights=lane.habit.weights, k=1)[0]
    standard = component_shape(cust, lane.habit.components[k], day)
    actual, deviation = shipped(standard, plan, rng)
    load_date, unload_date = draw_dates(lane, day, rng, load_date)
    load_time = stated_time(lane.load.load_hour, rng, False)
    unload_time = stated_time(lane.unload.unload_hour, rng, True)
    reference, pickup, delivery = draw_references(world, cust, lane, day, rng)
    draw = OrderDraw(cust, lane, day, plan, k, standard, actual, deviation, load_date, unload_date,
                     load_time if plan.load_time else None, unload_time if plan.unload_time else None, reference,
                     pickup, delivery)
    draw.keyed = keyed_row(draw)
    return draw
