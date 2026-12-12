"""How a mail words an order: its places, dates, times, references, cargo and equipment, and decoy numbers."""

from __future__ import annotations

import random
import re
from datetime import date
from typing import Any

from bench.desk.catalog import DECOY_FORMATS
from bench.desk.entities import Customer, Site
from bench.desk.lanes import rules
from bench.desk.orders import OrderDraw
from bench.desk.text import choose, fold, make_ref, name_key, ref_regex, site_abbrev
from bench.gen.index import DeskIndex
from bench.mailgen import styles as st
from bench.mailgen import surfaces as sf
from bench.mailgen.lexicon import Lexicon, Picker


def same_place(a: Site, b: Site) -> bool:
    return fold(a.street).lower() == fold(b.street).lower() and a.postcode == b.postcode and a.city is b.city


def site_candidates(desk: DeskIndex, cust: Customer, site: Site, kind: str, text: str) -> list[str]:
    """Every active directory site the mail's wording of a place fits."""
    sites = [s for s in desk.world.sites if s.active]
    if kind == "full":
        fit = [s for s in sites if same_place(s, site) and name_key(s.name) == name_key(site.name)]
    elif kind == "name_city":
        fit = [s for s in sites if name_key(s.name) == name_key(site.name) and s.city is site.city]
    elif kind == "address":
        fit = [s for s in sites if same_place(s, site)]
    elif kind == "abbrev":
        fit = [s for s in sites if site_abbrev(s.name) == text
               and (s.code in desk.used_codes[cust.code] or s.owner == cust.code or s.city is site.city)]
    elif kind == "city":
        fit = [s for s in sites if s.code in desk.used_codes[cust.code] and s.city is site.city]
    elif kind == "alias_label":
        fit = [s for s in sites if s.owner == cust.code and s.alias == text]
    else:
        fit = [s for s in sites if s.owner == cust.code and s.city is site.city]
    return sorted(s.code for s in fit)


def describe_site(desk: DeskIndex, cust: Customer, site: Site, code: str, pick: Picker,
                  lex: Lexicon) -> tuple[str, str, list[str]]:
    kinds = dict(sf.SITE_KINDS)
    if site.owner != cust.code:
        kinds.pop("alias")
    if code not in desk.used_codes[cust.code]:
        kinds.pop("city")
    kind = choose(pick.rng, list(kinds), list(kinds.values()))
    text = sf.site_text(pick, lex, site, kind)
    if kind == "alias":
        kind = "alias_label" if text == site.alias else "alias_city"
    return text, kind, site_candidates(desk, cust, site, kind, text)


def describe_sites(desk: DeskIndex, draw: OrderDraw, c: st.Content, surf: dict[str, str], pick: Picker, lex: Lexicon,
                   seen: dict[str, tuple[str, str]] | None) -> dict[str, Any]:
    """The stated places, worded once per mail: a list reuses what it already wrote for a site."""
    cust, lane, plan = draw.customer, draw.lane, draw.plan
    load_code, unload_code = lane.codes_at(draw.day)
    sites = {}
    for key, leg, site, code, stated in (("load_site_code", c.load, lane.load, load_code, plan.load_site),
                                         ("unload_site_code", c.unload, lane.unload, unload_code, plan.unload_site)):
        if stated:
            if seen is not None and code in seen:
                leg.site, kind = seen[code]
                candidates = site_candidates(desk, cust, site, kind, leg.site)
            else:
                leg.site, kind, candidates = describe_site(desk, cust, site, code, pick, lex)
                if seen is not None:
                    seen[code] = (leg.site, kind)
            surf[key] = leg.site
            sites[key] = {"kind": kind, "candidates": candidates}
    return sites


def describe_dates(draw: OrderDraw, c: st.Content, surf: dict[str, str], pick: Picker, lex: Lexicon,
                   form: str | None) -> None:
    """The load date always (a date, a relative day or a week), the unload date and the times when stated."""
    plan, rng = draw.plan, pick.rng
    if form is not None:
        c.load.when, c.load.when_kind = sf.format_date(form, lex, draw.load_date), "absolute"
    elif plan.load_date:
        relative = sf.relative_text(rng, lex, draw.load_date, draw.day)
        c.load.when, c.load.when_kind = (relative, "relative") if relative else (sf.date_text(rng, lex, draw.load_date),
                                                                                 "absolute")
    else:
        c.load.when, c.load.when_kind = pick(lex, "when_vague").format(week=draw.load_date.isocalendar()[1]), "vague"
    surf["load_date"] = c.load.when
    if plan.unload_date:
        c.unload.when = sf.format_date(form, lex, draw.unload_date) if form else sf.date_text(rng, lex, draw.unload_date)
        c.unload.when_kind = "absolute"
        surf["unload_date"] = c.unload.when
    else:
        c.unload_open = rng.random() < 0.25
    if plan.load_time:
        c.load.time = surf["load_time"] = sf.time_text(rng, lex, draw.load_time)
    if plan.unload_time:
        c.unload.time = surf["unload_time"] = sf.time_text(rng, lex, draw.unload_time)


def describe_references(draw: OrderDraw, c: st.Content, surf: dict[str, str]) -> None:
    plan = draw.plan
    if plan.load_reference:
        c.load.ref, c.load.ref_kind = draw.pickup, rules(draw.customer, draw.lane)[0]
        surf["load_reference"] = draw.pickup
    if plan.unload_reference:
        c.unload.ref, c.unload.ref_kind = draw.delivery, "delivery"
        surf["unload_reference"] = draw.delivery
    if plan.customer_reference:
        c.cref = surf["customer_reference"] = draw.reference


def describe_cargo(draw: OrderDraw, c: st.Content, surf: dict[str, str], pick: Picker, lex: Lexicon) -> None:
    """The goods exactly or in a word, the count, weight and loading metres, the equipment and FTL or LTL."""
    plan, rng = draw.plan, pick.rng
    if plan.goods == "exact":
        c.goods = draw.keyed["goods_description"]
    elif plan.goods == "vague":
        c.goods = pick(lex, f"goods/{draw.family}")
    if c.goods:
        surf["goods_description"] = c.goods
    if plan.package:
        c.package, surf["package_type"] = sf.count_text(pick, lex, draw.actual.package, draw.actual.count)
        surf["package_count"] = c.package
    if plan.weight:
        c.weight = surf["gross_weight_kg"] = sf.weight_text(rng, lex.lang, draw.actual.weight)
    if plan.loading_meters:
        c.ldm = surf["loading_meters"] = sf.ldm_text(rng, lex, draw.actual.ldm)
    if plan.equipment:
        c.equipment = surf["equipment_type"] = pick(lex, f"equipment/{draw.actual.equipment}")
    if plan.load_indicator:
        c.li = surf["load_indicator"] = pick(lex, f"load_indicator/{draw.actual.li}")


def describe_order(desk: DeskIndex, draw: OrderDraw, pick: Picker, lex: Lexicon, form: str | None = None,
                   seen: dict[str, tuple[str, str]] | None = None) -> tuple[st.Content, dict[str, str], dict[str, Any]]:
    """What the mail says, as surfaces; a list passes its one date form and the places it already wrote."""
    c, surf = st.Content(), {}
    sites = describe_sites(desk, draw, c, surf, pick, lex, seen)
    describe_dates(draw, c, surf, pick, lex, form)
    describe_references(draw, c, surf)
    describe_cargo(draw, c, surf, pick, lex)
    c.deviation = draw.deviation or ""
    return c, surf, {"sites": sites, "load_date_kind": c.load.when_kind}


def decoys_for(cust: Customer, rng: random.Random, day: date) -> list[str]:
    """Numbers of other kinds the mail may also carry, none in a shape of the customer's own references."""
    own = cust.ref_formats + ([cust.ref_switch[1]] if cust.ref_switch else [])
    patterns = [ref_regex(p) for p in own + [cust.pickup_format, cust.release_format, cust.delivery_format]]
    out: list[str] = []
    for _ in range(choose(rng, [1, 2, 3], [0.5, 0.35, 0.15])):
        value = make_ref(rng.choice(DECOY_FORMATS), rng, day)
        if not any(re.fullmatch(p, value) for p in patterns) and value not in out:
            out.append(value)
    return out
