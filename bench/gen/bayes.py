"""The Bayes ceiling: per unstated field, the most likely value the history gives at the mail's date."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from datetime import date
from typing import Any

from bench.desk.entities import SHAPE_FIELDS, Customer
from bench.desk.loads import distribution_mode, field_distribution
from bench.desk.orders import OrderDraw
from bench.gen.index import DeskIndex
from bench.truth import FieldTruth

CATEGORICAL = ("equipment_type", "load_indicator", "package_type", "goods_description")


def mode_of(values: Sequence[str]) -> tuple[str, int]:
    """The most frequent value and its count; a tie goes to the smallest value."""
    if not values:
        return "", 0
    counts = Counter(values)
    return min(counts.items(), key=lambda kv: (-kv[1], kv[0]))


def share_of_mode(counts: Counter) -> tuple[str, float]:
    if not counts:
        return "", 0.0
    mode, n = mode_of(list(counts.elements()))
    return mode, round(n / sum(counts.values()), 4)


def site_posterior(cust: Customer, key: str, fields: dict[str, FieldTruth], day: date) -> tuple[str, float]:
    """The customer's lanes, by use, that fit the other site when the mail states it."""
    other = "unload_site_code" if key == "load_site_code" else "load_site_code"
    counts: Counter = Counter()
    for lane in cust.lanes:
        codes = dict(zip(("load_site_code", "unload_site_code"), lane.codes_at(day)))
        if not fields[other].stated or codes[other] == fields[other].expected:
            counts[codes[key]] += lane.count
    return share_of_mode(counts)


def customer_posterior(desk: DeskIndex, lane: tuple[str, str]) -> tuple[str, float]:
    counts = desk.lane_owners.get((desk.code(lane[0]), desk.code(lane[1]))) or desk.site_users.get(desk.code(lane[0]))
    return share_of_mode(Counter(counts)) if counts else ("", 0.0)


def time_posterior(desk: DeskIndex, key: str, code: str) -> tuple[str, float]:
    return share_of_mode(desk.site_times.get((key, code)) or Counter())


def bayes_modes(desk: DeskIndex, draw: OrderDraw, fields: dict[str, FieldTruth]) -> dict[str, Any]:
    """Per unstated field the most likely value the history gives at the mail date, and its probability."""
    cust, lane, day = draw.customer, draw.lane, draw.day
    given = {k: fields[k].expected for k in CATEGORICAL if fields[k].stated}
    out: dict[str, Any] = {}
    for key, ft in fields.items():
        entry: dict[str, Any] = {"expected": ft.expected, "stated": ft.stated, "basis": ft.basis}
        if key in SHAPE_FIELDS:
            habit, hp = distribution_mode(field_distribution(cust, lane, day, key))
            entry.update(habit_mode=habit, habit_p=round(hp, 4))
        if ft.stated:
            mode, p = ft.expected, 1.0
        elif key in SHAPE_FIELDS:
            mode, p = distribution_mode(field_distribution(cust, lane, day, key, given))
        elif key in ("load_site_code", "unload_site_code"):
            mode, p = site_posterior(cust, key, fields, day)
        elif key == "customer_code":
            mode, p = customer_posterior(desk, (fields["load_site_code"].expected, fields["unload_site_code"].expected))
        elif key in ("load_time", "unload_time"):
            site = fields["load_site_code" if key == "load_time" else "unload_site_code"].expected
            mode, p = time_posterior(desk, key, site)
        else:
            mode, p = ft.expected, 1.0
        entry.update(mode=mode, p=round(p, 4), hit=mode == ft.expected)
        out[key] = entry
    return out
