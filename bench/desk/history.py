"""The desk's history: every customer's orders, numbered by date, with the desk's own typos."""

from __future__ import annotations

import random

from bench.desk.entities import Customer, World
from bench.desk.lanes import crp_choice, new_lane
from bench.desk.orders import OrderDraw, draw_order
from bench.desk.stated import draw_plan, draw_style
from bench.desk.text import choose, rng_for

TYPO_FIELDS = {"goods": "goods_description", "weight": "gross_weight_kg", "reference": "customer_reference"}


def simulate_customer(world: World, cust: Customer) -> list[OrderDraw]:
    rng_crp = rng_for(world.seed, world.stream, "crp", cust.code)
    rng_lane = rng_for(world.seed, world.stream, "newlane", cust.code)
    rng_order = rng_for(world.seed, world.stream, "orders", cust.code)
    out = []
    for day in cust.order_dates:
        i = crp_choice(rng_crp, [lane.count for lane in cust.lanes], cust.alpha)
        lane = new_lane(world, cust, day, rng_lane) if i < 0 else cust.lanes[i]
        style, inner = draw_style(rng_order, world.config.style_rates())
        draw = draw_order(world, cust, lane, day, draw_plan(rng_order, style, inner, cust, lane), rng_order)
        lane.count += 1
        lane.last = day
        out.append(draw)
    return out


def simulate_history(world: World, first_number: int, typo_rate: float = 0.005) -> list[OrderDraw]:
    orders = [o for cust in world.ordering for o in simulate_customer(world, cust)]
    orders.sort(key=lambda o: (o.day, o.customer.code, o.reference))
    for n, order in enumerate(orders):
        order.order_no = f"SF{first_number + n}"
    add_typos(world, orders, typo_rate)
    return orders


def add_typos(world: World, orders: list[OrderDraw], rate: float) -> None:
    rng = rng_for(world.seed, world.stream, "typos")
    renamed = {(e.customer, v) for e in world.drift if e.kind == "goods_rename" for v in (e.old, e.new)}
    for order in orders:
        if rng.random() >= rate:
            continue
        row = order.keyed
        kind = choose(rng, ["goods", "weight", "reference"], [0.6, 0.25, 0.15])
        key = TYPO_FIELDS[kind]
        before = row[key]
        if kind == "goods" and (order.customer.code, before) not in renamed:
            row[key] = misspell(before, rng)
        elif kind == "weight" and before >= 10000 and before % 10 == 0:
            row[key] = before // 10
        elif kind == "reference" and before:
            row[key] = swap_digits(before, rng)
        if row[key] != before:
            world.typos.append({"order_no": order.order_no, "field": key, "intended": str(before),
                                "keyed": str(row[key])})


def misspell(text: str, rng: random.Random) -> str:
    letters = [i for i, c in enumerate(text) if c.isalpha()]
    i = rng.choice(letters[1:-1])
    r = rng.random()
    if r < 0.4:
        return text[:i] + text[i + 1:]
    if r < 0.7 and text[i + 1:i + 2].isalpha() and text[i + 1] != text[i]:
        return text[:i] + text[i + 1] + text[i] + text[i + 2:]
    return text[:i] + text[i] + text[i:]


def swap_digits(text: str, rng: random.Random) -> str:
    spots = [i for i in range(len(text) - 1) if text[i].isdigit() and text[i + 1].isdigit() and text[i] != text[i + 1]]
    if not spots:
        return text
    i = rng.choice(spots)
    return text[:i] + text[i + 1] + text[i] + text[i + 2:]
