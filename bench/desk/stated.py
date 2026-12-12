"""What a mail states: the style it is written in, and which of the order's fields it gives."""

from __future__ import annotations

import random
from dataclasses import dataclass

from bench.desk.config import STYLE_RATES
from bench.desk.entities import Customer, Lane
from bench.desk.lanes import rules
from bench.desk.text import choose

INNER_RATES = {"short": 0.25, "formal": 0.20, "form": 0.15, "table": 0.10}
STYLE_SCALE = {"short": 0.6, "formal": 1.0, "form": 1.4, "table": 1.35, "warehouse": 1.1, "list": 0.9}
BASE_STATED = {
    "customer_reference": 0.85, "load_site": 0.85, "unload_site": 0.95, "load_date": 0.92, "unload_date": 0.45,
    "load_time": 0.35, "unload_time": 0.25, "equipment": 0.20, "load_indicator": 0.15, "goods_exact": 0.10,
    "goods_vague": 0.55, "package": 0.50, "weight": 0.60, "loading_meters": 0.10, "number_given": 0.9,
}
SCALED = ("unload_date", "load_time", "unload_time", "equipment", "load_indicator", "goods_exact", "package", "weight",
          "loading_meters")
P_DEVIATION = 0.05
DEVIATIONS = {"equipment": 0.35, "fewer": 0.30, "half": 0.20, "groupage": 0.15}


def draw_style(rng: random.Random, rates: dict[str, float] | None = None) -> tuple[str, str]:
    rates = rates or STYLE_RATES
    style = choose(rng, list(rates), list(rates.values()))
    if style in ("forward", "quoted", "quote_booking"):
        return style, choose(rng, list(INNER_RATES), list(INNER_RATES.values()))
    return style, style


@dataclass
class StatedPlan:
    """Which of the order's fields the mail states."""

    customer_reference: bool = True
    load_site: bool = True
    unload_site: bool = True
    load_date: bool = True
    unload_date: bool = False
    load_time: bool = False
    unload_time: bool = False
    load_reference: bool = False
    unload_reference: bool = False
    equipment: bool = False
    load_indicator: bool = False
    goods: str = "none"  # exact | vague | none
    package: bool = False
    weight: bool = False
    loading_meters: bool = False
    deviation: str | None = None


def draw_plan(rng: random.Random, style: str, inner: str, cust: Customer, lane: Lane | None = None) -> StatedPlan:
    """Which fields the mail states: the same probabilities for a history order and a test mail."""
    scale = STYLE_SCALE["warehouse" if style == "warehouse" else inner]
    load_rule, unload_rule = rules(cust, lane)

    def p(key: str) -> float:
        return min(0.98, BASE_STATED[key] * scale) if key in SCALED else BASE_STATED[key]

    plan = StatedPlan()
    plan.customer_reference = rng.random() < p("customer_reference")
    plan.load_site = rng.random() < p("load_site") or style == "warehouse"
    plan.unload_site = rng.random() < p("unload_site")
    plan.load_date = rng.random() < p("load_date")
    plan.unload_date = rng.random() < p("unload_date")
    plan.load_time = rng.random() < p("load_time")
    plan.unload_time = rng.random() < p("unload_time")
    plan.load_reference = rng.random() < p("number_given") and load_rule in ("pickup", "release")
    plan.unload_reference = rng.random() < p("number_given") and unload_rule == "delivery"
    plan.equipment = rng.random() < p("equipment")
    plan.load_indicator = rng.random() < p("load_indicator")
    r = rng.random()
    plan.goods = "exact" if r < p("goods_exact") else "vague" if r < p("goods_exact") + p("goods_vague") else "none"
    plan.package = rng.random() < p("package")
    plan.weight = rng.random() < p("weight")
    plan.loading_meters = rng.random() < p("loading_meters")
    if rng.random() < P_DEVIATION:
        plan.deviation = choose(rng, list(DEVIATIONS), list(DEVIATIONS.values()))
        plan.equipment = plan.equipment or plan.deviation == "equipment"
        plan.package = plan.package or plan.deviation == "fewer"
        plan.weight = plan.weight or plan.deviation in ("fewer", "half", "groupage")
        plan.load_indicator = plan.load_indicator or plan.deviation == "groupage"
    return plan
