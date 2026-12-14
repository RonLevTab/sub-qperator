"""Several loads in one mail: a customer's plan or a warehouse's pickup list, in the body, a sheet or a PDF."""

from __future__ import annotations

import random
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from typing import Any

from bench.desk.calendar import add_working_days
from bench.desk.entities import Customer, Lane
from bench.desk.lanes import rules
from bench.desk.orders import OrderDraw, draw_order
from bench.desk.stated import StatedPlan, draw_plan
from bench.desk.text import choose
from bench.gen.candidate import Candidate, Part
from bench.gen.describe import describe_order
from bench.gen.index import DeskIndex, identifiable, pick_contact, pick_customer, pick_lane
from bench.gen.render import (
    Rendered,
    customer_signature,
    desk_recipient,
    eml_fields,
    forward,
    mail_text,
    plain_text,
    sender_line,
    warehouse_signature,
)
from bench.gen.setups import SplitPlan
from bench.gen.truth import check_surfaces, make_part, truth_fields
from bench.mailgen import lists
from bench.mailgen import styles as st
from bench.mailgen import surfaces as sf
from bench.mailgen.lexicon import Lexicon, Picker
from sub_qperator.mail import xlsx_to_text

LAYOUTS = {"lines": 0.35, "grid": 0.15, "xlsx": 0.30, "pdf": 0.20}
LOAD_COUNTS = {2: 0.25, 3: 0.22, 4: 0.17, 5: 0.13, 6: 0.10, 7: 0.07, 8: 0.06}


@dataclass
class Load:
    customer: Customer
    lane: Lane
    new: bool
    day: date  # the load date


@dataclass
class ListLook:
    """What a list writes the same way on every row."""

    principals: bool
    columns: StatedPlan
    numbers: tuple[bool, bool]  # pickup and delivery numbers given where the lane has them
    layout: str
    typed: bool  # a sheet that holds real dates, times and numbers
    form: str
    clock: str
    sep: str
    unit: str
    named: bool
    full_name: bool
    words: dict[str, str] = field(default_factory=dict)
    seen: dict[str, tuple[str, str]] = field(default_factory=dict)


def week_days(rng: random.Random, day: date) -> list[date]:
    """The working days a plan covers: the coming days, or next week."""
    start = add_working_days(day, 1) if rng.random() < 0.5 else day + timedelta(days=7 - day.weekday())
    return [add_working_days(start, i) for i in range(5)]


def plan_loads(rng: random.Random, lanes: list[tuple[Customer, Lane, bool]], n: int,
               days: list[date]) -> list[Load] | None:
    """n loads over the lanes, each lane at least once and never twice on one day, on two or more days."""
    picks = lanes + rng.choices(lanes, weights=[max(1, lane.count) for _, lane, _ in lanes], k=n - len(lanes))
    taken: set[tuple[str, int, int, date]] = set()
    loads = []
    for cust, lane, new in picks:
        free = [d for d in days if (cust.code, lane.load.uid, lane.unload.uid, d) not in taken]
        if not free:
            return None
        day = rng.choice(free)
        taken.add((cust.code, lane.load.uid, lane.unload.uid, day))
        loads.append(Load(cust, lane, new, day))
    if len({x.day for x in loads}) < 2:
        return None
    return sorted(loads, key=lambda x: (x.day, x.lane.load.code, x.lane.unload.code, x.customer.code))


def customer_loads(desk: DeskIndex, rng: random.Random, day: date) -> list[Load] | None:
    """A customer's plan: two to eight loads over two to six of its lanes."""
    cust = pick_customer(desk, rng, False)
    n = choose(rng, list(LOAD_COUNTS), list(LOAD_COUNTS.values()))
    want = rng.randint(2, min(6, n))
    lanes: list[tuple[Customer, Lane, bool]] = []
    for _ in range(4 * want):
        lane, new = pick_lane(desk, cust, rng, day, False)
        if all((lane.load.uid, lane.unload.uid) != (x.load.uid, x.unload.uid) for _, x, _ in lanes):
            lanes.append((cust, lane, new))
        if len(lanes) == want:
            break
    return plan_loads(rng, lanes, n, week_days(rng, day)) if len(lanes) >= 2 else None


def principal_loads(desk: DeskIndex, rng: random.Random, day: date) -> list[Load] | None:
    """A warehouse's pickup list: three to six loads for two to four of the principals it stores goods for."""
    sites = sorted(code for code, users in desk.principals.items() if sum(desk.recent[c] > 0 for c in users) >= 2)
    if not sites:
        return None
    code = choose(rng, sites, [sum(x.count for lanes in desk.principals[s].values() for x in lanes) for s in sites])
    users = sorted(c for c in desk.principals[code] if desk.recent[c] > 0)
    n = rng.randint(3, 6)
    lanes = []
    for c in rng.sample(users, k=rng.randint(2, min(4, len(users), n))):
        options = desk.principals[code][c]
        lanes.append((desk.world.customer(c), choose(rng, options, [x.count for x in options]), False))
    return plan_loads(rng, lanes, n, week_days(rng, day))


def list_look(desk: DeskIndex, rng: random.Random, lex: Lexicon, first: Customer, loads: list[Load],
              principals: bool, day: date) -> ListLook:
    columns = replace(draw_plan(rng, "warehouse" if principals else "list", "list", first), load_site=True,
                      unload_site=True, load_date=True, deviation=None)
    numbers = (rng.random() < 0.9, rng.random() < 0.9)
    layout = choose(rng, list(LAYOUTS), list(LAYOUTS.values()))
    typed = layout == "xlsx" and rng.random() < 0.6
    form, clock, sep = sf.date_form(rng, lex), sf.time_form(rng, lex), rng.choice(sf.KG_SEPARATORS[lex.lang])
    unit = rng.choice(sf.LDM_UNITS)
    named = not principals or rng.random() < 0.6 or not all(identifiable(desk, x.customer, x.lane, day) for x in loads)
    return ListLook(principals, columns, numbers, layout, typed, form, clock, sep, unit, named, rng.random() < 0.6)


def list_row(c: st.Content, principal: str) -> dict[str, Any]:
    return {"principal": principal, "ref": c.cref, "date": c.load.when, "time": c.load.time, "from": c.load.site,
            "to": c.unload.site, "unload_date": c.unload.when, "unload_time": c.unload.time, "load_ref": c.load.ref,
            "unload_ref": c.unload.ref, "goods": c.goods, "package": c.package, "weight": c.weight, "ldm": c.ldm,
            "equipment": c.equipment, "li": c.li}


def same_words(c: st.Content, surf: dict[str, str], draw: OrderDraw, pick: Picker, lex: Lexicon,
               words: dict[str, str]) -> None:
    """A list calls one kind of goods and one package by the same word on every row."""
    if c.goods and draw.plan.goods == "vague":
        c.goods = surf["goods_description"] = words.setdefault(f"goods/{draw.family}", c.goods)
    if c.package:
        package = draw.actual.package
        if f"package/{package}" not in words:
            words[f"package/{package}"] = pick(lex, f"package/{package}")
        c.package, surf["package_type"] = sf.count_text(pick, lex, package, draw.actual.count,
                                                        words[f"package/{package}"])
        surf["package_count"] = c.package


def typed_cells(row: dict[str, Any], draw: OrderDraw, surf: dict[str, str]) -> None:
    """A sheet that holds real dates, times and numbers: the parser shows them in its own form."""
    for col, key, value in (("date", "load_date", datetime.combine(draw.load_date, time())),
                            ("unload_date", "unload_date", datetime.combine(draw.unload_date, time())),
                            ("time", "load_time", draw.load_time), ("unload_time", "unload_time", draw.unload_time),
                            ("weight", "gross_weight_kg", int(draw.actual.weight))):
        if row[col]:
            row[col] = value
            surf[key] = lists.text(value)


def list_order(desk: DeskIndex, load: Load, look: ListLook, pick: Picker, lex: Lexicon,
               day: date) -> tuple[dict[str, Any], OrderDraw, dict[str, str], dict[str, Any]]:
    """One load of the list: its order, and its row written the list's way."""
    load_rule, unload_rule = rules(load.customer, load.lane)
    row_plan = replace(look.columns, load_reference=look.numbers[0] and load_rule in ("pickup", "release"),
                       unload_reference=look.numbers[1] and unload_rule == "delivery")
    draw = draw_order(desk.world, load.customer, load.lane, day, row_plan, pick.rng, load_date=load.day)
    content, surf, detail = describe_order(desk, draw, pick, lex, look.form, look.seen)
    for leg, key, value in ((content.load, "load_time", draw.load_time), (content.unload, "unload_time",
                                                                          draw.unload_time)):
        if leg.time and value:
            leg.time = surf[key] = sf.format_time(look.clock, value)
    same_words(content, surf, draw, pick, lex, look.words)
    if content.weight:
        content.weight = surf["gross_weight_kg"] = sf.kg_text(look.sep, draw.actual.weight)
    if content.ldm:
        content.ldm = surf["loading_meters"] = sf.format_ldm(look.unit, lex, draw.actual.ldm)
    principal = (load.customer.name if look.full_name else load.customer.short) if look.principals and look.named else ""
    if principal:
        surf["customer_code"] = principal
    row = list_row(content, principal)
    if look.typed:
        typed_cells(row, draw, surf)
    return row, draw, surf, detail


def attach(layout: str, title: str, rows: list[dict[str, Any]], cols: list[str], labels: dict[str, str],
           name: str) -> tuple[str, tuple[str, str, bytes], str]:
    """The list as a file: the layout, the attachment, and the text a reader gets from it."""
    if layout == "pdf":
        data = lists.pdf(title, rows, cols, labels)
        if data is not None:
            return "pdf", (f"{name}.pdf", "application/pdf", data), "\n".join(lists.pdf_strings(data))
    data = lists.xlsx(title, rows, cols, labels)
    return "xlsx", (f"{name}.xlsx", lists.XLSX, data), xlsx_to_text(data)


def list_body(rows: list[dict[str, Any]], look: ListLook, pick: Picker, lex: Lexicon,
              week: int) -> tuple[list[str], list[str], tuple[tuple[str, str, bytes], ...], str]:
    """The intro and the table, or the file it is attached as (a PDF too wide for its page becomes a sheet)."""
    intro: list[str] = []
    if look.principals and len({r["from"] for r in rows}) == 1 and pick.rng.random() < 0.5:
        intro.append(f"{pick(lex, 'label_load_site')}: {rows[0]['from']}")
        for r in rows:
            r["from"] = ""
    cols = lists.columns(rows)
    labels = {c: pick(lex, lists.LABELS[c]) for c in cols}
    if look.layout in ("xlsx", "pdf"):
        intro.insert(0, pick(lex, "list_attached").format(week=week))
        name = f"{pick(lex, 'file_word')}_{week}"
        look.layout, attachment, attached = attach(look.layout, pick(lex, "list_title").format(week=week), rows, cols,
                                                   labels, name)
        return intro, [], (attachment,), attached
    intro.insert(0, pick(lex, "principals_intro" if look.principals else "list_intro").format(week=week))
    table = lists.body_list(rows, cols, labels) if look.layout == "lines" else lists.grid(rows, cols, labels)
    return intro, table, (), ""


def list_parts(desk: DeskIndex, orders: list[tuple[Load, OrderDraw, dict[str, str], dict[str, Any]]],
               look: ListLook, text: str, rendered: Rendered, pick: Picker, keys: list[str],
               where: str) -> list[Part] | None:
    """Every load's order record; None when the mail leaks an unstated value of any of them."""
    shared = {"multi_load"} | ({"multi_principal"} if len({load.customer.code for load, *_ in orders}) > 1 else set())
    shared |= {"pdf_only"} if look.layout == "pdf" else set()
    parts = []
    for i, (load, draw, surf, detail) in enumerate(orders):
        identity = surf.get("customer_code", "") if look.principals else load.customer.email_domain
        fields = truth_fields(draw, surf, identity, keys)
        check_surfaces(fields, text, f"{where}#{i}")
        detail |= {"principal_named": bool(identity) if look.principals else True, "layout": look.layout}
        part = make_part(desk, draw, fields, text, rendered, load.new, detail, [], pick, shared)
        if part is None:
            return None
        parts.append(part)
    return parts


def draw_list(desk: DeskIndex, plan: SplitPlan, k: int, keys: list[str], rng: random.Random,
              received: datetime) -> Candidate | None:
    """A plan or pickup list: several loads of one customer, or a warehouse's loads for several principals."""
    day = received.date()
    principals = rng.random() < 0.2
    loads = principal_loads(desk, rng, day) if principals else customer_loads(desk, rng, day)
    if not loads:
        return None
    first, site = loads[0].customer, loads[0].lane.load
    contact = rng.choice(site.operator.contacts) if principals and site.operator else pick_contact(first, rng)
    lex = desk.lex[contact.lang]
    pick = plan.picker(rng)
    look = list_look(desk, rng, lex, first, loads, principals, day)
    rows, orders = [], []
    for load in loads:
        row, draw, surf, detail = list_order(desk, load, look, pick, lex, day)
        rows.append(row)
        orders.append((load, draw, surf, detail))
    week = loads[0].day.isocalendar()[1]
    intro, table, attachments, attached = list_body(rows, look, pick, lex, week)
    sig = warehouse_signature(site, contact, lex.lang) if principals else customer_signature(first, contact, lex.lang)
    lines = st.list_mail(intro, table, pick(lex, "list_close"), lex, pick, sig)
    subject = pick(lex, "subject_list").format(week=week)
    sender, style = contact, ("warehouse_list" if principals else "list")
    if not principals and rng.random() < 0.12:
        lines, subject, sender = forward(desk, first, contact, lines, subject, received, pick)
        style = "forward:list"
    rendered = Rendered(subject, plain_text(lines), "", sender, sender.email.split("@")[1], desk_recipient(), [], "", "",
                        None)
    text = mail_text(rendered) + ("\n" + attached if attached else "")
    parts = list_parts(desk, orders, look, text, rendered, pick, keys, f"{plan.name}-{k}")
    if parts is None:
        return None
    key = f"{desk.world.seed}|{plan.name}|{k}"
    return Candidate(plan.name, k, received, f"{style}:{look.layout}", lex.lang, sender_line(rendered),
                     eml_fields(rendered, received, key, attachments), parts, list(dict.fromkeys(pick.used)),
                     has_pdf=look.layout == "pdf")
