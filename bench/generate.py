"""Generate a synthetic desk benchmark: uv run python -m bench.generate --config v1|v2 [--verify]."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import shutil
import sys
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from bench import deskmodel as dm
from bench.mailgen import lists
from bench.mailgen import styles as st
from bench.mailgen import surfaces as sf
from bench.mailgen.eml import address, message_bytes
from bench.mailgen.lexicon import Lexicon, Picker, load_lexicons
from bench.truth import CHALLENGES, FieldTruth, TruthRecord
from contextdesk.fieldtypes import canonical
from contextdesk.mail import xlsx_to_text
from contextdesk.profile import load_profile

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "profiles" / "road-freight.yaml"
TZ = timezone(timedelta(hours=1))
CORE_FIRST, DISTRACTOR_FIRST = 400001, 700001
CHARS_PER_TOKEN = 1.77
HARD = ("sender_not_customer", "principal_unnamed", "drifted_habit", "new_lane", "old_lane", "ambiguous_site",
        "mail_overrides_habit")
CATEGORICAL = ("equipment_type", "load_indicator", "package_type", "goods_description")
V1_OMITS = {"order_index", "order_count"}  # desk v1 truth files were frozen before these fields
TAGS = (*CHALLENGES, "multi_load", "multi_principal", "big_customer")
BIG_TOKENS = 120_000  # a customer whose history alone does not fit a 128k model
STAMPS = {"en": "{wds}, {d} {mons} {yyyy} at {HH}:{MM}", "nl": "{wd} {d} {mon} {yyyy} {HH}:{MM}",
          "de": "{wd}, {d}. {mon} {yyyy} {HH}:{MM}", "fr": "{wd} {d} {mon} {yyyy} {HH}:{MM}",
          "it": "{wd} {d} {mon} {yyyy} {HH}:{MM}"}


@dataclass(frozen=True)
class SplitPlan:
    name: str
    first: date
    last: date
    natural: int
    boosters: int
    minimum: int
    pool: int
    principals: int = 0  # minimum mails that list several principals
    lists: float = 0.0  # share of the natural mails that list several loads
    quotes: int = 0  # natural mails, at least, where a quote turns into a booking


SPLITS = (SplitPlan("dev", date(2026, 12, 1), date(2026, 12, 3), 30, 10, 4, 600),
          SplitPlan("test", date(2026, 12, 4), date(2026, 12, 11), 90, 30, 15, 2000))
V2_SPLITS = (SplitPlan("dev", date(2026, 12, 1), date(2026, 12, 3), 22, 8, 3, 300, 3, 0.25, 1),
             SplitPlan("test", date(2026, 12, 4), date(2026, 12, 11), 60, 20, 10, 900, 3, 0.25, 2))


@dataclass(frozen=True)
class Setup:
    config: dm.Config
    splits: tuple[SplitPlan, ...]
    seed: int
    distractors: bool


SETUPS = {"v1": Setup(dm.V1, SPLITS, 7, True), "v2": Setup(dm.V2, V2_SPLITS, 11, False)}


# --- the desk as the mails see it ---------------------------------------------------------------


@dataclass
class Desk:
    world: dm.World
    history: list[dm.OrderDraw]
    lex: dict[str, Lexicon]
    canon: dict[str, str] = field(default_factory=dict)
    by_customer: dict[str, list[dm.OrderDraw]] = field(default_factory=lambda: defaultdict(list))
    lane_rows: dict[tuple[str, str, str], list[dm.OrderDraw]] = field(default_factory=lambda: defaultdict(list))
    lane_owners: dict[tuple[str, str], Counter] = field(default_factory=lambda: defaultdict(Counter))
    site_users: dict[str, Counter] = field(default_factory=lambda: defaultdict(Counter))
    used_codes: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    site_times: dict[tuple[str, str], Counter] = field(default_factory=lambda: defaultdict(Counter))
    recent: Counter = field(default_factory=Counter)
    principals: dict[str, dict[str, list[dm.Lane]]] = field(default_factory=dict)  # warehouse -> customer -> lanes
    big: set[str] = field(default_factory=set)

    def code(self, code: str) -> str:
        return self.canon.get(code, code)


def index_desk(world: dm.World, history: list[dm.OrderDraw], lex: dict[str, Lexicon]) -> Desk:
    desk = Desk(world, history, lex)
    desk.canon = {e.old: e.new for e in world.drift if e.kind == "site_migration"}
    cutoff = dm.HISTORY_END - timedelta(days=59)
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
                code = desk.code(lane.load.code_at(dm.HISTORY_END))
                desk.principals.setdefault(code, {}).setdefault(cust.code, []).append(lane)
    return desk


# --- tables -------------------------------------------------------------------------------------


def write_csv(path: Path, columns: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(columns)
        for row in rows:
            writer.writerow([canonical(row.get(c)) for c in columns])


def order_rows(history: list[dm.OrderDraw]) -> list[dict[str, Any]]:
    return [{"order_no": o.order_no, "order_date": o.day, **o.keyed} for o in history]


def customer_tokens(history: list[dm.OrderDraw], keys: list[str]) -> dict[str, int]:
    """Each customer's rows of orders.csv, in tokens."""
    columns, chars = ["order_no", "order_date", *keys], Counter()
    for row in order_rows(history):
        line = io.StringIO()
        csv.writer(line, lineterminator="\n").writerow([canonical(row.get(c)) for c in columns])
        chars[row["customer_code"]] += len(line.getvalue())
    return {code: round(n / CHARS_PER_TOKEN) for code, n in chars.items()}


def customer_rows(world: dm.World) -> list[dict[str, Any]]:
    return sorted(({"code": c.code, "name": c.name, "email_domain": c.email_domain, "street": c.street,
                    "postcode": c.postcode, "city": c.city.name, "country": c.country} for c in world.customers),
                  key=lambda r: r["code"])


def site_rows(sites: list[dm.Site]) -> list[dict[str, Any]]:
    return sorted(({"code": s.code, "name": s.name, "street": s.street, "postcode": s.postcode, "city": s.city.name,
                    "country": s.country, "active": "Y" if s.active else "N"} for s in sites), key=lambda r: r["code"])


def write_tables(out: Path, profile_keys: list[str], world: dm.World, history: list[dm.OrderDraw]) -> None:
    columns = ["order_no", "order_date", *profile_keys]
    write_csv(out / "tables" / "orders.csv", columns, order_rows(history))
    write_csv(out / "tables" / "customers.csv", ["code", "name", "email_domain", "street", "postcode", "city", "country"],
              customer_rows(world))
    write_csv(out / "tables" / "sites.csv", ["code", "name", "street", "postcode", "city", "country", "active"],
              site_rows(world.sites))
    write_csv(out / "tables" / "offices.csv", ["code", "name", "description"],
              [dict(zip(("code", "name", "description"), o)) for o in dm.OFFICES])
    write_csv(out / "tables" / "departments.csv", ["code", "name", "description"],
              [dict(zip(("code", "name", "description"), d)) for d in dm.DEPARTMENTS])


# --- one candidate mail -------------------------------------------------------------------------


@dataclass
class Part:
    """One order of a mail."""

    customer: str
    lane: tuple[str, str]
    fields: dict[str, FieldTruth]
    tags: list[str]
    detail: dict[str, Any]
    modes: dict[str, Any]
    new_lane: dict[str, Any] | None


@dataclass
class Candidate:
    split: str
    index: int
    received: datetime
    style: str
    lang: str
    sender: str
    eml: dict[str, Any]
    parts: list[Part]
    template_ids: list[str]
    has_pdf: bool = False
    mail_id: str = ""
    booster: bool = False

    @property
    def tags(self) -> list[str]:
        found = {t for part in self.parts for t in part.tags}
        return [t for t in TAGS if t in found]


def with_tags(tags: list[str], extra: set[str]) -> list[str]:
    return [t for t in TAGS if t in tags or t in extra]


def draw_received(rng: Any, plan: SplitPlan) -> datetime:
    days = [plan.first + timedelta(days=i) for i in range((plan.last - plan.first).days + 1)]
    day = dm.choose(rng, days, [1.0 if d.weekday() < 5 else 0.06 if d.weekday() == 5 else 0.0 for d in days])
    minutes = int(rng.triangular(6.5 * 60, 18 * 60, 9.5 * 60))
    return datetime(day.year, day.month, day.day, minutes // 60, minutes % 60, rng.randint(0, 59), tzinfo=TZ)


def pick_customer(desk: Desk, rng: Any, warehouse: bool) -> dm.Customer:
    pool = [c for c in desk.world.ordering if desk.recent[c.code] > 0
            and (not warehouse or any(lane.load.kind == "warehouse" for lane in c.lanes))]
    return dm.choose(rng, pool, [desk.recent[c.code] for c in pool])


def pick_lane(desk: Desk, cust: dm.Customer, rng: Any, day: date, warehouse: bool) -> tuple[dm.Lane, bool]:
    lanes = [lane for lane in cust.lanes if not warehouse or lane.load.kind == "warehouse"]
    i = dm.crp_choice(rng, [lane.count for lane in lanes], cust.alpha)
    if i >= 0:
        return lanes[i], False
    for _ in range(8):
        lane = dm.new_lane(desk.world, cust, day, rng, persist=False)
        if all(lane is not x for x in cust.lanes) and (not warehouse or lane.load.kind == "warehouse"):
            return lane, True
    return lanes[0], False


def identifiable(desk: Desk, cust: dm.Customer, lane: dm.Lane, day: date) -> bool:
    """Whether the history alone tells whose order a warehouse sends: the lane, or the warehouse, is this customer's."""
    lc, uc = (desk.code(c) for c in lane.codes_at(day))
    owners = desk.lane_owners.get((lc, uc))
    if owners:
        return set(owners) == {cust.code}
    return set(desk.site_users.get(lc, {})) <= {cust.code}


def pick_stale(desk: Desk, cust: dm.Customer, lane: dm.Lane, day: date) -> dm.OrderDraw | None:
    recent = [o for o in desk.by_customer[cust.code]
              if day - timedelta(days=45) <= o.day < day and o.keyed["customer_reference"]]
    same = [o for o in recent if o.lane is lane]
    return (same or recent)[-1] if recent else None


def pick_contact(cust: dm.Customer, rng: Any) -> dm.Contact:
    return dm.choose(rng, cust.contacts, [3.0] + [1.0] * (len(cust.contacts) - 1))


def same_place(a: dm.Site, b: dm.Site) -> bool:
    return dm.fold(a.street).lower() == dm.fold(b.street).lower() and a.postcode == b.postcode and a.city is b.city


def site_candidates(desk: Desk, cust: dm.Customer, site: dm.Site, kind: str, text: str) -> list[str]:
    """Every active directory site the mail's wording of a place fits."""
    sites = [s for s in desk.world.sites if s.active]
    if kind == "full":
        fit = [s for s in sites if same_place(s, site) and dm.name_key(s.name) == dm.name_key(site.name)]
    elif kind == "name_city":
        fit = [s for s in sites if dm.name_key(s.name) == dm.name_key(site.name) and s.city is site.city]
    elif kind == "address":
        fit = [s for s in sites if same_place(s, site)]
    elif kind == "abbrev":
        fit = [s for s in sites if dm.site_abbrev(s.name) == text
               and (s.code in desk.used_codes[cust.code] or s.owner == cust.code or s.city is site.city)]
    elif kind == "city":
        fit = [s for s in sites if s.code in desk.used_codes[cust.code] and s.city is site.city]
    elif kind == "alias_label":
        fit = [s for s in sites if s.owner == cust.code and s.alias == text]
    else:
        fit = [s for s in sites if s.owner == cust.code and s.city is site.city]
    return sorted(s.code for s in fit)


def describe_site(desk: Desk, cust: dm.Customer, site: dm.Site, code: str, pick: Picker,
                  lex: Lexicon) -> tuple[str, str, list[str]]:
    kinds = dict(sf.SITE_KINDS)
    if site.owner != cust.code:
        kinds.pop("alias")
    if code not in desk.used_codes[cust.code]:
        kinds.pop("city")
    kind = dm.choose(pick.rng, list(kinds), list(kinds.values()))
    text = sf.site_text(pick, lex, site, kind)
    if kind == "alias":
        kind = "alias_label" if text == site.alias else "alias_city"
    return text, kind, site_candidates(desk, cust, site, kind, text)


def describe_order(desk: Desk, draw: dm.OrderDraw, pick: Picker, lex: Lexicon, form: str | None = None,
                   seen: dict[str, tuple[str, str]] | None = None) -> tuple[st.Content, dict[str, str], dict[str, Any]]:
    """What the mail says, as surfaces; a list passes its one date form and the places it already wrote."""
    cust, lane, plan, day, rng = draw.customer, draw.lane, draw.plan, draw.day, pick.rng
    c, surf, sites = st.Content(), {}, {}
    load_code, unload_code = lane.codes_at(day)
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
    if form is not None:
        c.load.when, c.load.when_kind = sf.format_date(form, lex, draw.load_date), "absolute"
    elif plan.load_date:
        relative = sf.relative_text(rng, lex, draw.load_date, day)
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
    if plan.load_reference:
        c.load.ref, c.load.ref_kind = draw.pickup, dm.rules(cust, lane)[0]
        surf["load_reference"] = draw.pickup
    if plan.unload_reference:
        c.unload.ref, c.unload.ref_kind = draw.delivery, "delivery"
        surf["unload_reference"] = draw.delivery
    if plan.customer_reference:
        c.cref = surf["customer_reference"] = draw.reference
    family = cust.goods[lane.habit.components[draw.component].goods].spec.family
    if plan.goods == "exact":
        c.goods = draw.keyed["goods_description"]
    elif plan.goods == "vague":
        c.goods = pick(lex, f"goods/{family}")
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
    c.deviation = draw.deviation or ""
    return c, surf, {"sites": sites, "load_date_kind": c.load.when_kind}


def decoys_for(cust: dm.Customer, rng: Any, day: date) -> list[str]:
    own = cust.ref_formats + ([cust.ref_switch[1]] if cust.ref_switch else [])
    patterns = [dm.ref_regex(p) for p in own + [cust.pickup_format, cust.release_format, cust.delivery_format]]
    out: list[str] = []
    for _ in range(dm.choose(rng, [1, 2, 3], [0.5, 0.35, 0.15])):
        value = dm.make_ref(rng.choice(dm.DECOY_FORMATS), rng, day)
        if not any(re.fullmatch(p, value) for p in patterns) and value not in out:
            out.append(value)
    return out


def stamp(lex: Lexicon, moment: datetime) -> str:
    cal = lex.calendar
    return STAMPS[lex.lang].format(wd=cal["weekdays"][moment.weekday()], wds=cal["weekdays_short"][moment.weekday()],
                                   d=moment.day, mon=cal["months"][moment.month - 1],
                                   mons=cal["months_short"][moment.month - 1], yyyy=moment.year,
                                   HH=f"{moment.hour:02d}", MM=f"{moment.minute:02d}")


def customer_signature(cust: dm.Customer, contact: dm.Contact, lang: str) -> st.Signature:
    country = dm.COUNTRY_NAMES[cust.country][lang] if cust.country != "BE" else ""
    return st.Signature(contact.name, contact.first, cust.name, cust.street, f"{cust.postcode} {cust.city.name}",
                        country, contact.phone, cust.phone, cust.vat, f"www.{cust.email_domain}")


def warehouse_signature(site: dm.Site, contact: dm.Contact, lang: str) -> st.Signature:
    op = site.operator
    assert op is not None
    country = dm.COUNTRY_NAMES[site.country][lang] if site.country != "BE" else ""
    return st.Signature(contact.name, contact.first, op.name, site.street, f"{site.postcode} {site.city.name}",
                        country, contact.phone, site.phone, site.vat, f"www.{op.domain}")


def stale_lines(desk: Desk, old: dm.OrderDraw, pick: Picker, lex: Lexicon, sig: st.Signature) -> list[str]:
    rng, k = pick.rng, old.keyed
    c = st.Content(cref=k["customer_reference"])
    c.load = st.Leg(site=sf.city_text(rng, lex, old.lane.load), when=sf.date_text(rng, lex, k["load_date"]),
                    when_kind="absolute")
    c.unload = st.Leg(site=sf.city_text(rng, lex, old.lane.unload))
    if rng.random() < 0.6:
        c.weight = sf.weight_text(rng, lex.lang, k["gross_weight_kg"])
    if rng.random() < 0.5:
        c.goods = pick(lex, f"goods/{old.customer.goods[old.lane.habit.components[old.component].goods].spec.family}")
    return st.short_note(c, lex, pick, sig, sf.when_phrase)


def route_cities(c: st.Content, detail: dict[str, Any], draw: dm.OrderDraw, lex: Lexicon, rng: Any) -> tuple[str, str] | None:
    kinds = {k: v["kind"] for k, v in detail["sites"].items()}
    if all(kinds.get(k) in ("full", "name_city", "city", "address") for k in ("load_site_code", "unload_site_code")):
        return sf.city_text(rng, lex, draw.lane.load), sf.city_text(rng, lex, draw.lane.unload)
    return None


@dataclass
class Rendered:
    subject: str
    plain: str
    html: str
    sender: dm.Contact
    sender_domain: str
    to: list[Any]
    cc: list[Any]
    in_reply_to: str
    identity: str
    stale: dm.OrderDraw | None


def render(desk: Desk, draw: dm.OrderDraw, style: str, inner: str, c: st.Content, detail: dict[str, Any],
           pick: Picker, contact: dm.Contact, lex: Lexicon, received: datetime, key: str) -> Rendered:
    cust, rng = draw.customer, pick.rng
    to = [address("Scheldt Forwarding", dm.ORDER_MAILBOX)]
    cc: list[Any] = []
    in_reply_to, identity, stale = "", cust.email_domain, None
    sig = customer_signature(cust, contact, lex.lang)
    subject = st.subject_line(lex, pick, c.cref, route_cities(c, detail, draw, lex, rng))
    if style == "warehouse":
        site = draw.lane.load
        principal = cust.name if rng.random() < 0.7 else cust.short
        if not detail["principal_named"]:
            principal, identity = "", ""
        else:
            identity = principal
        hours = None
        if site.load_hour:
            hours = (site.load_hour.strftime("%H:%M"), f"{rng.choice((15, 16, 17)):02d}:00")
        sig = warehouse_signature(site, contact, lex.lang)
        lines = st.warehouse_mail(c, lex, pick, sig, sf.when_phrase, principal, str(rng.randint(1, 24)), hours)
        sender, sender_domain, html_part = contact, site.operator.domain, ""
        if principal and rng.random() < 0.3:
            cc = [address(cust.contacts[0].name, cust.contacts[0].email)]
    else:
        if style == "quote_booking":
            lines, subject, in_reply_to = quote_thread(desk, draw, c, pick, contact, lex, sig, received, key)
            html_part = ""
        else:
            lines, html_part = st.body_lines(inner, c, lex, pick, sig, sf.when_phrase)
        sender, sender_domain = contact, cust.email_domain
        if style == "forward":
            lines, subject, sender = forward(desk, cust, contact, lines, subject, received, pick)
            sender_domain, html_part = sender.email.split("@")[1], ""
        elif style == "quoted":
            stale = detail.pop("stale")
            old_subject = st.subject_line(lex, pick, stale.keyed["customer_reference"], None)
            moment = datetime.combine(stale.day, datetime.min.time(), TZ) + timedelta(minutes=rng.randint(420, 1080))
            header = {"from": f"{contact.name} <{contact.email}>", "date": stamp(lex, moment), "subject": old_subject}
            old = stale_lines(desk, stale, pick, lex, sig)
            lines = st.reply_wrap(pick(lex, "quoted_intro"), lines, lex, pick, header, old)
            subject = f"{pick(lex, 're_prefix')} {old_subject}"
            in_reply_to = f"<{hashlib.sha256(key.encode()).hexdigest()[:20]}.old@{dm.DESK_DOMAIN}>"
            html_part = ""
        elif rng.random() < 0.2 and len(cust.contacts) > 1:
            other = next(x for x in cust.contacts if x is not contact)
            cc = [address(other.name, other.email)]
    plain = "\n".join(lines).rstrip() + "\n"
    return Rendered(subject, plain, html_part, sender, sender_domain, to, cc, in_reply_to, identity, stale)


def forward(desk: Desk, cust: dm.Customer, contact: dm.Contact, lines: list[str], subject: str, received: datetime,
            pick: Picker) -> tuple[list[str], str, dm.Contact]:
    """The mail as a colleague of the writer, or a desk colleague, passes it on."""
    rng = pick.rng
    colleague, outer_lang = forwarder(desk, cust, contact, rng)
    outer = desk.lex[outer_lang]
    header = {"from": f"{contact.name} <{contact.email}>", "to": f"{colleague.name} <{colleague.email}>",
              "subject": subject, "date": stamp(outer, received - timedelta(minutes=rng.randint(5, 600)))}
    lines = st.forward_wrap(lines, outer, pick, st.Signature(colleague.name, colleague.first), header)
    return lines, f"{pick(outer, 'fwd_prefix')} {subject}", colleague


APPROX = {"en": "approx. {t} t", "nl": "ca. {t} ton", "de": "ca. {t} t", "fr": "env. {t} t", "it": "circa {t} t"}


def quote_thread(desk: Desk, draw: dm.OrderDraw, c: st.Content, pick: Picker, contact: dm.Contact, lex: Lexicon,
                 sig: st.Signature, received: datetime, key: str) -> tuple[list[str], str, str]:
    """The booking on top of the desk's price and the request it answered: the booking's values are the order's."""
    rng = pick.rng
    cities = (sf.city_text(rng, lex, draw.lane.load), sf.city_text(rng, lex, draw.lane.unload))
    family = draw.customer.goods[draw.lane.habit.components[draw.component].goods].spec.family
    ask = st.Content(load=st.Leg(site=cities[0]), unload=st.Leg(site=cities[1]), goods=pick(lex, f"goods/{family}"))
    if c.weight:
        ask.weight = APPROX[lex.lang].format(t=max(1, round(draw.actual.weight / 1000)))
    asked = received - timedelta(days=rng.randint(1, 6), minutes=rng.randint(0, 600))
    priced = asked + timedelta(minutes=rng.randint(40, 600))
    colleague = rng.choice(desk.world.colleagues)
    subject = pick(lex, "subject_quote").format(load=cities[0], unload=cities[1])
    request = st.quote_request(ask, lex, pick, sig, sf.when_phrase)
    price = st.rate_reply(lex, pick, str(rng.randrange(650, 2400, 10)), st.Signature(colleague.name, colleague.first),
                          dm.DESK_NAME)
    answer = st.quoted_below(price, lex, pick, {"from": f"{contact.name} <{contact.email}>", "date": stamp(lex, asked),
                                                "subject": subject}, request)
    re_subject = f"{pick(lex, 're_prefix')} {subject}"
    lines = st.quoted_below(st.booking(c, lex, pick, sig), lex, pick, {"from": f"{colleague.name} <{colleague.email}>",
                                                                       "date": stamp(lex, priced), "subject": re_subject},
                            answer)
    return lines, re_subject, f"<{hashlib.sha256(key.encode()).hexdigest()[:20]}.quote@{dm.DESK_DOMAIN}>"


def forwarder(desk: Desk, cust: dm.Customer, contact: dm.Contact, rng: Any) -> tuple[dm.Contact, str]:
    others = [x for x in cust.contacts if x is not contact]
    if others and rng.random() < 0.2:
        other = rng.choice(others)
        return other, other.lang
    colleague = rng.choice(desk.world.colleagues)
    return colleague, colleague.lang


# --- truth, challenges, the Bayes ceiling ---------------------------------------------------------


def ref_basis(rule: str, stated: bool, value: str | None) -> str:
    if rule in ("pickup", "release", "delivery"):
        return "mail" if stated else "none"
    if rule == "empty":
        return "rule"
    return "rule" if value else "none"


def truth_fields(draw: dm.OrderDraw, surf: dict[str, str], identity: str, keys: list[str]) -> dict[str, FieldTruth]:
    k, plan, cust = draw.keyed, draw.plan, draw.customer
    out: dict[str, FieldTruth] = {}

    def put(key: str, value: Any, basis: str, stated: bool) -> None:
        out[key] = FieldTruth(expected=canonical(value), basis=basis, stated=stated,  # type: ignore[arg-type]
                              surface=surf.get(key, "") if key != "customer_code" else identity)

    put("customer_code", cust.code, "directory" if identity else "habit", bool(identity))
    put("invoice_party_code", k["invoice_party_code"], "rule", False)
    put("customer_reference", k["customer_reference"], "mail" if plan.customer_reference else "none",
        plan.customer_reference)
    put("office_code", k["office_code"], "habit", False)
    put("department_code", k["department_code"], "rule", False)
    for key, flag in (("load_indicator", plan.load_indicator), ("equipment_type", plan.equipment),
                      ("package_type", plan.package), ("package_count", plan.package),
                      ("gross_weight_kg", plan.weight), ("loading_meters", plan.loading_meters)):
        put(key, k[key], "mail" if flag else "habit", flag)
    for key, flag in (("load_site_code", plan.load_site), ("unload_site_code", plan.unload_site)):
        put(key, k[key], "directory" if flag else "habit", flag)
    for key, flag in (("load_date", plan.load_date), ("unload_date", plan.unload_date)):
        put(key, k[key] if flag else None, "mail" if flag else "none", flag)
    for key, flag in (("load_time", plan.load_time), ("unload_time", plan.unload_time)):
        put(key, k[key], "mail" if flag else "habit" if k[key] is not None else "none", flag)
    load_rule, unload_rule = dm.rules(cust, draw.lane)
    put("load_reference", k["load_reference"], ref_basis(load_rule, plan.load_reference, k["load_reference"]),
        plan.load_reference)
    put("unload_reference", k["unload_reference"],
        ref_basis(unload_rule, plan.unload_reference, k["unload_reference"]), plan.unload_reference)
    put("goods_description", k["goods_description"], "mail" if plan.goods == "exact" else "habit", plan.goods == "exact")
    put("product_group", k["product_group"], "habit", False)
    return {key: out[key] for key in keys}


def names_customer(text: str, cust: dm.Customer) -> bool:
    low = text.casefold()
    return any(x.casefold() in low for x in (cust.name, cust.short, cust.email_domain))


def lane_history(desk: Desk, cust: dm.Customer, lane: tuple[str, str]) -> list[dm.OrderDraw]:
    rows = desk.lane_rows.get((cust.code, desk.code(lane[0]), desk.code(lane[1])), [])
    return rows or desk.by_customer[cust.code]


def drifted(desk: Desk, draw: dm.OrderDraw, fields: dict[str, FieldTruth], sites: dict[str, Any]) -> list[dict]:
    """Drift events that changed a field the history decides, where the new value is not the all-history mode."""
    cust, day = draw.customer, draw.day
    lane = (fields["load_site_code"].expected, fields["unload_site_code"].expected)
    out = []
    for e in cust.drift:
        if e.day > day:
            continue
        keys = [e.field] if e.field != "site" else [k for k in ("load_site_code", "unload_site_code")
                                                       if fields[k].expected == e.new]
        for key in keys:
            ft = fields[key]
            by_history = not ft.stated or len(sites.get(key, {}).get("candidates", [])) >= 2
            if not by_history or ft.expected != e.new:
                continue
            mode = dm.mode_of([canonical(o.keyed[key]) for o in lane_history(desk, cust, lane)])[0]
            if mode != ft.expected:
                out.append({"kind": e.kind, "field": key, "day": e.day.isoformat(), "new": e.new, "history_mode": mode})
    return out


def differs(key: str, stated: str, habit: str) -> bool:
    if key in CATEGORICAL:
        return stated != habit
    a, b = float(stated), float(habit)
    if key == "package_count":
        return a != b and abs(a - b) / b >= 0.15
    if key == "gross_weight_kg":
        return abs(a - b) / b >= 0.10
    return abs(a - b) >= 1.0


def overridden(draw: dm.OrderDraw, fields: dict[str, FieldTruth], modes: dict[str, Any]) -> dict[str, Any]:
    return {key: {"stated": fields[key].expected, "habit": modes[key]["habit_mode"]}
            for key in dm.PROFILE_FIELDS if fields[key].stated
            and differs(key, fields[key].expected, modes[key]["habit_mode"])}


def site_posterior(desk: Desk, cust: dm.Customer, key: str, fields: dict[str, FieldTruth], day: date) -> tuple[str, float]:
    other = "unload_site_code" if key == "load_site_code" else "load_site_code"
    counts: Counter = Counter()
    for lane in cust.lanes:
        codes = dict(zip(("load_site_code", "unload_site_code"), lane.codes_at(day)))
        if not fields[other].stated or codes[other] == fields[other].expected:
            counts[codes[key]] += lane.count
    if not counts:
        return "", 0.0
    mode, n = dm.mode_of(list(counts.elements()))
    return mode, round(n / sum(counts.values()), 4)


def customer_posterior(desk: Desk, lane: tuple[str, str]) -> tuple[str, float]:
    counts = desk.lane_owners.get((desk.code(lane[0]), desk.code(lane[1]))) or desk.site_users.get(desk.code(lane[0]))
    if not counts:
        return "", 0.0
    mode, n = dm.mode_of(list(Counter(counts).elements()))
    return mode, round(n / sum(counts.values()), 4)


def time_posterior(desk: Desk, key: str, code: str) -> tuple[str, float]:
    counts = desk.site_times.get((key, code))
    if not counts:
        return "", 0.0
    mode, n = dm.mode_of(list(counts.elements()))
    return mode, round(n / sum(counts.values()), 4)


def bayes_modes(desk: Desk, draw: dm.OrderDraw, fields: dict[str, FieldTruth]) -> dict[str, Any]:
    """Per unstated field the most likely value the history gives at the mail date, and its probability."""
    cust, lane, day = draw.customer, draw.lane, draw.day
    given = {k: fields[k].expected for k in CATEGORICAL if fields[k].stated}
    out: dict[str, Any] = {}
    for key, ft in fields.items():
        entry: dict[str, Any] = {"expected": ft.expected, "stated": ft.stated, "basis": ft.basis}
        if key in dm.PROFILE_FIELDS:
            habit, hp = dm.distribution_mode(dm.field_distribution(cust, lane, day, key))
            entry.update(habit_mode=habit, habit_p=round(hp, 4))
        if ft.stated:
            mode, p = ft.expected, 1.0
        elif key in dm.PROFILE_FIELDS:
            mode, p = dm.distribution_mode(dm.field_distribution(cust, lane, day, key, given))
        elif key in ("load_site_code", "unload_site_code"):
            mode, p = site_posterior(desk, cust, key, fields, day)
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


def leaks(fields: dict[str, FieldTruth], text: str, modes: dict[str, Any]) -> list[str]:
    """Unstated distinctive values the mail must not print: a derived reference, a non-standard weight."""
    found = []
    stated_ref = fields["customer_reference"].expected if fields["customer_reference"].stated else None
    for key in ("load_reference", "unload_reference"):
        value = fields[key].expected
        if value and not fields[key].stated and value != stated_ref and value in text:
            found.append(key)
    w = fields["gross_weight_kg"]
    if not w.stated and w.expected != modes["gross_weight_kg"]["habit_mode"]:
        kg = int(w.expected)
        forms = {str(kg), f"{kg:,}", f"{kg:,}".replace(",", "."), f"{kg:,}".replace(",", " "),
                 f"{kg:,}".replace(",", sf.NNBSP)}
        if any(re.search(rf"(?<![\d.,]){re.escape(f)}(?![\d])", text) for f in forms if kg >= 1000):
            found.append("gross_weight_kg")
    return found


def mail_text(r: Rendered) -> str:
    head = [f"From: {r.sender.name} <{r.sender.email}>", "To: " + ", ".join(str(a) for a in r.to)]
    if r.cc:
        head.append("Cc: " + ", ".join(str(a) for a in r.cc))
    return "\n".join(head + [f"Subject: {r.subject}", "", r.plain])


def draw_candidate(desk: Desk, plan: SplitPlan, k: int, keys: list[str]) -> Candidate | None:
    rng = dm.rng_for(desk.world.seed, "mail", plan.name, k)
    style, inner = dm.draw_style(rng, desk.world.config.style_rates())
    received = draw_received(rng, plan)
    if style == "list":
        return draw_list(desk, plan, k, keys, rng, received)
    return single_order(desk, plan, k, keys, rng, style, inner, received)


def single_order(desk: Desk, plan: SplitPlan, k: int, keys: list[str], rng: Any, style: str, inner: str,
                 received: datetime) -> Candidate | None:
    seed, world = desk.world.seed, desk.world
    day = received.date()
    cust = pick_customer(desk, rng, style == "warehouse")
    lane, is_new = pick_lane(desk, cust, rng, day, style == "warehouse")
    if style == "warehouse" and lane.load.kind != "warehouse":
        style = inner = "formal"
    stale = pick_stale(desk, cust, lane, day) if style == "quoted" else None
    if style == "quoted" and stale is None:
        style = inner
    stated = dm.draw_plan(rng, style, inner, cust, lane)
    draw = dm.draw_order(world, cust, lane, day, stated, rng)
    pick = Picker(rng, unseen=plan.name == "test" and rng.random() < 0.3)
    if style == "warehouse":
        contact = rng.choice(lane.load.operator.contacts)
    else:
        contact = pick_contact(cust, rng)
    lex = desk.lex[contact.lang]
    content, surf, detail = describe_order(desk, draw, pick, lex)
    decoys = decoys_for(cust, rng, day) if content.cref and rng.random() < (0.6 if style == "warehouse" else 0.3) else []
    content.decoys = decoys
    detail["principal_named"] = rng.random() < 0.5 or not identifiable(desk, cust, lane, day)
    detail["stale"] = stale
    rendered = render(desk, draw, style, inner, content, detail, pick, contact, lex, received, f"{seed}|{plan.name}|{k}")
    detail.pop("stale", None)
    fields = truth_fields(draw, surf, rendered.identity, keys)
    text = mail_text(rendered)
    for key, ft in fields.items():
        if ft.stated and ft.surface not in text:
            raise AssertionError(f"{plan.name}-{k}: {key} surface {ft.surface!r} is not in the mail")
    modes = bayes_modes(desk, draw, fields)
    if leaks(fields, text, modes):
        return None
    tags = challenge_tags(desk, draw, fields, text, rendered, is_new, detail, decoys, pick, modes)
    tags = with_tags(tags, {"big_customer"} if cust.code in desk.big else set())
    label = f"{style}:{inner}" if style in ("forward", "quoted", "quote_booking") else style
    template_ids = list(dict.fromkeys(pick.used))
    eml = {"sender": address(rendered.sender.name, rendered.sender.email), "to": rendered.to, "cc": rendered.cc,
           "date": received, "subject": rendered.subject, "plain": rendered.plain, "html": rendered.html,
           "in_reply_to": rendered.in_reply_to,
           "message_id": f"<{hashlib.sha256(f'{seed}|{plan.name}|{k}'.encode()).hexdigest()[:20]}@{rendered.sender_domain}>"}
    new = lane_record(cust, lane, day) if is_new else None
    part = Part(cust.code, draw.lane.codes_at(day), fields, tags, detail, modes, new)
    return Candidate(plan.name, k, received, label, lex.lang, f"{rendered.sender.name} <{rendered.sender.email}>", eml,
                     [part], template_ids)


def challenge_tags(desk: Desk, draw: dm.OrderDraw, fields: dict[str, FieldTruth], text: str, r: Rendered,
                   is_new: bool, detail: dict[str, Any], decoys: list[str], pick: Picker,
                   modes: dict[str, Any]) -> list[str]:
    cust, lane, day = draw.customer, draw.lane, draw.day
    tags: set[str] = set()
    detail["sender_domain"] = r.sender_domain
    if r.sender_domain != cust.email_domain:
        tags.add("sender_not_customer")
        if not names_customer(text, cust):
            tags.add("principal_unnamed")
    if cust.shared_domain:
        detail["shared_domain"] = sorted(c.code for c in desk.world.customers if c.email_domain == cust.email_domain)
    drift = drifted(desk, draw, fields, detail["sites"])
    if drift:
        tags.add("drifted_habit")
        detail["drift"] = drift
    if is_new:
        tags.add("new_lane")
    elif lane.last is not None and (day - lane.last).days > 60:
        tags.add("old_lane")
    detail["lane_last_order"] = lane.last.isoformat() if lane.last and not is_new else ""
    if any(len(v["candidates"]) >= 2 for v in detail["sites"].values()):
        tags.add("ambiguous_site")
    overrides = overridden(draw, fields, modes)
    if overrides:
        tags.add("mail_overrides_habit")
        detail["overrides"] = overrides
    if decoys and fields["customer_reference"].stated:
        tags.add("reference_shape")
        detail["decoys"] = decoys
    if r.stale is not None:
        tags.add("quoted_stale_order")
        detail["stale_order"] = {"order_no": r.stale.order_no, "customer_reference": r.stale.keyed["customer_reference"]}
    if detail["load_date_kind"] == "relative":
        tags.add("relative_date")
    if detail["load_date_kind"] == "vague":
        tags.add("date_is_week")
    unseen = [i for i in pick.used if i in desk.lex[i.split(".")[0]].test_only]
    if unseen:
        tags.add("unseen_template")
        detail["unseen_ids"] = sorted(set(unseen))
    return [t for t in CHALLENGES if t in tags]


def lane_record(cust: dm.Customer, lane: dm.Lane, day: date) -> dict[str, Any]:
    load, unload = lane.codes_at(day)
    out = {"customer": cust.code, "load": load, "unload": unload, "created": lane.created.isoformat(),
           "count": lane.count, "last": lane.last.isoformat() if lane.last else "", "kind": lane.habit.kind,
           "components": [component_record(c) for c in lane.habit.components],
           "weights": [round(w, 4) for w in lane.habit.weights]}
    if lane.load_rule:
        out |= {"load_rule": lane.load_rule, "unload_rule": lane.unload_rule}
    return out


def component_record(c: dm.Component) -> dict[str, Any]:
    return {"goods": c.goods, "template": c.template, "variant": c.variant, "ratio": c.ratio, "delta": c.delta}


# --- several loads in one mail (desk v2) ---------------------------------------------------------


LAYOUTS = {"lines": 0.35, "grid": 0.15, "xlsx": 0.30, "pdf": 0.20}
LOAD_COUNTS = {2: 0.25, 3: 0.22, 4: 0.17, 5: 0.13, 6: 0.10, 7: 0.07, 8: 0.06}


@dataclass
class Load:
    customer: dm.Customer
    lane: dm.Lane
    new: bool
    day: date  # the load date


def week_days(rng: Any, day: date) -> list[date]:
    """The working days a plan covers: the coming days, or next week."""
    start = dm.add_working_days(day, 1) if rng.random() < 0.5 else day + timedelta(days=7 - day.weekday())
    return [dm.add_working_days(start, i) for i in range(5)]


def plan_loads(rng: Any, lanes: list[tuple[dm.Customer, dm.Lane, bool]], n: int, days: list[date]) -> list[Load] | None:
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


def customer_loads(desk: Desk, rng: Any, day: date) -> list[Load] | None:
    """A customer's plan: two to eight loads over two to six of its lanes."""
    cust = pick_customer(desk, rng, False)
    n = dm.choose(rng, list(LOAD_COUNTS), list(LOAD_COUNTS.values()))
    want = rng.randint(2, min(6, n))
    lanes: list[tuple[dm.Customer, dm.Lane, bool]] = []
    for _ in range(4 * want):
        lane, new = pick_lane(desk, cust, rng, day, False)
        if all((lane.load.uid, lane.unload.uid) != (x.load.uid, x.unload.uid) for _, x, _ in lanes):
            lanes.append((cust, lane, new))
        if len(lanes) == want:
            break
    return plan_loads(rng, lanes, n, week_days(rng, day)) if len(lanes) >= 2 else None


def principal_loads(desk: Desk, rng: Any, day: date) -> list[Load] | None:
    """A warehouse's pickup list: three to six loads for two to four of the principals it stores goods for."""
    sites = sorted(code for code, users in desk.principals.items() if sum(desk.recent[c] > 0 for c in users) >= 2)
    if not sites:
        return None
    code = dm.choose(rng, sites, [sum(x.count for lanes in desk.principals[s].values() for x in lanes) for s in sites])
    users = sorted(c for c in desk.principals[code] if desk.recent[c] > 0)
    n = rng.randint(3, 6)
    lanes = []
    for c in rng.sample(users, k=rng.randint(2, min(4, len(users), n))):
        options = desk.principals[code][c]
        lanes.append((desk.world.customer(c), dm.choose(rng, options, [x.count for x in options]), False))
    return plan_loads(rng, lanes, n, week_days(rng, day))


def list_row(c: st.Content, principal: str) -> dict[str, Any]:
    return {"principal": principal, "ref": c.cref, "date": c.load.when, "time": c.load.time, "from": c.load.site,
            "to": c.unload.site, "unload_date": c.unload.when, "unload_time": c.unload.time, "load_ref": c.load.ref,
            "unload_ref": c.unload.ref, "goods": c.goods, "package": c.package, "weight": c.weight, "ldm": c.ldm,
            "equipment": c.equipment, "li": c.li}


def same_words(c: st.Content, surf: dict[str, str], draw: dm.OrderDraw, pick: Picker, lex: Lexicon,
               words: dict[str, str]) -> None:
    """A list calls one kind of goods and one package by the same word on every row."""
    if c.goods and draw.plan.goods == "vague":
        family = draw.customer.goods[draw.lane.habit.components[draw.component].goods].spec.family
        c.goods = surf["goods_description"] = words.setdefault(f"goods/{family}", c.goods)
    if c.package:
        package = draw.actual.package
        if f"package/{package}" not in words:
            words[f"package/{package}"] = pick(lex, f"package/{package}")
        c.package, surf["package_type"] = sf.count_text(pick, lex, package, draw.actual.count,
                                                        words[f"package/{package}"])
        surf["package_count"] = c.package


def typed_cells(row: dict[str, Any], draw: dm.OrderDraw, surf: dict[str, str]) -> None:
    """A sheet that holds real dates, times and numbers: the parser shows them in its own form."""
    for col, key, value in (("date", "load_date", datetime.combine(draw.load_date, time())),
                            ("unload_date", "unload_date", datetime.combine(draw.unload_date, time())),
                            ("time", "load_time", draw.load_time), ("unload_time", "unload_time", draw.unload_time),
                            ("weight", "gross_weight_kg", int(draw.actual.weight))):
        if row[col]:
            row[col] = value
            surf[key] = lists.text(value)


def attach(layout: str, title: str, rows: list[dict[str, Any]], cols: list[str], labels: dict[str, str],
           name: str) -> tuple[str, tuple[str, str, bytes], str]:
    """The list as a file: the layout, the attachment, and the text a reader gets from it."""
    if layout == "pdf":
        data = lists.pdf(title, rows, cols, labels)
        if data is not None:
            return "pdf", (f"{name}.pdf", "application/pdf", data), "\n".join(lists.pdf_strings(data))
    data = lists.xlsx(title, rows, cols, labels)
    return "xlsx", (f"{name}.xlsx", lists.XLSX, data), xlsx_to_text(data)


def draw_list(desk: Desk, plan: SplitPlan, k: int, keys: list[str], rng: Any, received: datetime) -> Candidate | None:
    """A plan or pickup list: several loads of one customer, or a warehouse's loads for several principals."""
    world, seed, day = desk.world, desk.world.seed, received.date()
    principals = rng.random() < 0.2
    loads = principal_loads(desk, rng, day) if principals else customer_loads(desk, rng, day)
    if not loads:
        return None
    first, site = loads[0].customer, loads[0].lane.load
    contact = rng.choice(site.operator.contacts) if principals and site.operator else pick_contact(first, rng)
    lex = desk.lex[contact.lang]
    pick = Picker(rng, unseen=plan.name == "test" and rng.random() < 0.3)
    columns = replace(dm.draw_plan(rng, "warehouse" if principals else "list", "list", first), load_site=True,
                      unload_site=True, load_date=True, deviation=None)
    numbers = (rng.random() < 0.9, rng.random() < 0.9)
    layout = dm.choose(rng, list(LAYOUTS), list(LAYOUTS.values()))
    typed = layout == "xlsx" and rng.random() < 0.6
    form, clock, sep = sf.date_form(rng, lex), sf.time_form(rng, lex), rng.choice(sf.KG_SEPARATORS[lex.lang])
    unit, words = rng.choice(sf.LDM_UNITS), {}
    named = not principals or rng.random() < 0.6 or not all(identifiable(desk, x.customer, x.lane, day) for x in loads)
    full_name = rng.random() < 0.6
    seen: dict[str, tuple[str, str]] = {}
    rows, orders = [], []
    for load in loads:
        load_rule, unload_rule = dm.rules(load.customer, load.lane)
        row_plan = replace(columns, load_reference=numbers[0] and load_rule in ("pickup", "release"),
                           unload_reference=numbers[1] and unload_rule == "delivery")
        draw = dm.draw_order(world, load.customer, load.lane, day, row_plan, rng, load_date=load.day)
        content, surf, detail = describe_order(desk, draw, pick, lex, form, seen)
        for leg, key, value in ((content.load, "load_time", draw.load_time), (content.unload, "unload_time",
                                                                              draw.unload_time)):
            if leg.time and value:
                leg.time = surf[key] = sf.format_time(clock, value)
        same_words(content, surf, draw, pick, lex, words)
        if content.weight:
            content.weight = surf["gross_weight_kg"] = sf.kg_text(sep, draw.actual.weight)
        if content.ldm:
            content.ldm = surf["loading_meters"] = sf.format_ldm(unit, lex, draw.actual.ldm)
        principal = (load.customer.name if full_name else load.customer.short) if principals and named else ""
        if principal:
            surf["customer_code"] = principal
        rows.append(list_row(content, principal))
        if typed:
            typed_cells(rows[-1], draw, surf)
        orders.append((load, draw, surf, detail))
    intro: list[str] = []
    if principals and len({r["from"] for r in rows}) == 1 and rng.random() < 0.5:
        intro.append(f"{pick(lex, 'label_load_site')}: {rows[0]['from']}")
        for r in rows:
            r["from"] = ""
    cols = lists.columns(rows)
    labels = {c: pick(lex, lists.LABELS[c]) for c in cols}
    week = loads[0].day.isocalendar()[1]
    attachments: tuple[tuple[str, str, bytes], ...] = ()
    attached, table = "", []
    if layout in ("xlsx", "pdf"):
        intro.insert(0, pick(lex, "list_attached").format(week=week))
        name = f"{pick(lex, 'file_word')}_{week}"
        layout, attachment, attached = attach(layout, pick(lex, "list_title").format(week=week), rows, cols, labels,
                                              name)
        attachments = (attachment,)
    else:
        intro.insert(0, pick(lex, "principals_intro" if principals else "list_intro").format(week=week))
        table = lists.body_list(rows, cols, labels) if layout == "lines" else lists.grid(rows, cols, labels)
    sig = warehouse_signature(site, contact, lex.lang) if principals else customer_signature(first, contact, lex.lang)
    lines = st.list_mail(intro, table, pick(lex, "list_close"), lex, pick, sig)
    subject = pick(lex, "subject_list").format(week=week)
    sender, style = contact, ("warehouse_list" if principals else "list")
    if not principals and rng.random() < 0.12:
        lines, subject, sender = forward(desk, first, contact, lines, subject, received, pick)
        style = "forward:list"
    sender_domain = sender.email.split("@")[1]
    rendered = Rendered(subject, "\n".join(lines).rstrip() + "\n", "", sender, sender_domain,
                        [address("Scheldt Forwarding", dm.ORDER_MAILBOX)], [], "", "", None)
    text = mail_text(rendered) + ("\n" + attached if attached else "")
    shared = {"multi_load"} | ({"multi_principal"} if len({x.customer.code for x in loads}) > 1 else set())
    shared |= {"pdf_only"} if layout == "pdf" else set()
    parts = []
    for i, (load, draw, surf, detail) in enumerate(orders):
        cust = load.customer
        identity = surf.get("customer_code", "") if principals else cust.email_domain
        fields = truth_fields(draw, surf, identity, keys)
        for key, ft in fields.items():
            if ft.stated and ft.surface not in text:
                raise AssertionError(f"{plan.name}-{k}#{i}: {key} surface {ft.surface!r} is not in the mail")
        modes = bayes_modes(desk, draw, fields)
        if leaks(fields, text, modes):
            return None
        detail |= {"principal_named": bool(identity) if principals else True, "layout": layout}
        tags = challenge_tags(desk, draw, fields, text, rendered, load.new, detail, [], pick, modes)
        tags = with_tags(tags, shared | ({"big_customer"} if cust.code in desk.big else set()))
        new = lane_record(cust, load.lane, day) if load.new else None
        parts.append(Part(cust.code, draw.lane.codes_at(day), fields, tags, detail, modes, new))
    eml = {"sender": address(sender.name, sender.email), "to": rendered.to, "cc": [], "date": received,
           "subject": subject, "plain": rendered.plain, "html": "", "attachments": attachments,
           "message_id": f"<{hashlib.sha256(f'{seed}|{plan.name}|{k}'.encode()).hexdigest()[:20]}@{sender_domain}>"}
    return Candidate(plan.name, k, received, f"{style}:{layout}", lex.lang, f"{sender.name} <{sender.email}>", eml,
                     parts, list(dict.fromkeys(pick.used)), has_pdf=layout == "pdf")


# --- a split ------------------------------------------------------------------------------------


def layout_of(c: Candidate) -> str:
    return c.style.rsplit(":", 1)[-1]


def quotas(n: int) -> dict[str, int]:
    """n lists shared over the layouts by their rates, largest remainders first."""
    raw = {k: v * n for k, v in LAYOUTS.items()}
    out = {k: int(v) for k, v in raw.items()}
    for k in sorted(raw, key=lambda k: out[k] - raw[k])[: n - sum(out.values())]:
        out[k] += 1
    return out


def make_split(desk: Desk, plan: SplitPlan, keys: list[str]) -> list[Candidate]:
    pool = [c for k in range(plan.pool) if (c := draw_candidate(desk, plan, k, keys)) is not None]
    want = round(plan.lists * plan.natural)
    multi = [c for c in pool if len(c.parts) > 1]
    lists_ = [c for layout, n in quotas(want).items() for c in [x for x in multi if layout_of(x) == layout][:n]]
    picked = {c.index for c in lists_}
    lists_ += [c for c in multi if c.index not in picked][: want - len(lists_)]
    singles = [c for c in pool if len(c.parts) == 1]
    quotes = [c for c in singles if c.style.startswith("quote_booking")][: plan.quotes]
    picked = {c.index for c in quotes}
    singles = quotes + [c for c in singles if c.index not in picked][: plan.natural - len(lists_) - len(quotes)]
    natural = sorted(lists_ + singles, key=lambda c: c.index)
    taken = {c.index for c in natural}
    boosters = select_boosters(natural, [c for c in pool if c.index not in taken], plan)
    chosen = sorted(natural + boosters, key=lambda c: (c.received, c.index))
    for n, cand in enumerate(chosen, 1):
        cand.mail_id = f"{plan.name}-{n:03d}"
    return chosen


def select_boosters(natural: list[Candidate], rest: list[Candidate], plan: SplitPlan) -> list[Candidate]:
    need = {t: plan.minimum - sum(t in c.tags for c in natural) for t in HARD}
    if plan.principals:
        need["multi_principal"] = plan.principals - sum("multi_principal" in c.tags for c in natural)
    pool = [c for c in rest if set(c.tags) & set(need)]
    chosen: list[Candidate] = []
    cap = round(plan.lists * plan.boosters)  # the boosters keep the natural share of lists
    while len(chosen) < plan.boosters and pool:
        n_lists = sum(len(c.parts) > 1 for c in chosen)
        singles_left = not plan.lists or len(chosen) - n_lists < plan.boosters - cap
        open_pool = [c for c in pool if (len(c.parts) == 1 and singles_left) or len(c.parts) > 1 and (
            ("multi_principal" in c.tags and need["multi_principal"] > 0)
            or ("multi_principal" not in c.tags and n_lists < cap))]
        if not open_pool:
            break
        best = max(open_pool, key=lambda c: (sum(max(need[t], 0) for t in c.tags if t in need), -c.index))
        pool.remove(best)
        best.booster = True
        chosen.append(best)
        for t in best.tags:
            if t in need:
                need[t] -= 1
    short = {t: n for t, n in need.items() if n > 0}
    if short:
        print(f"warning: {plan.name} is short of {short}", file=sys.stderr)
    return chosen


RECORDS = TypeAdapter(list[TruthRecord])


def write_split(out: Path, split: str, chosen: list[Candidate], single: bool = True) -> None:
    """One truth file per mail: a record (desk v1, frozen in that shape) or a list of records, one per order."""
    mails, truths = out / "mails" / split, out / "truth" / split
    mails.mkdir(parents=True, exist_ok=True)
    truths.mkdir(parents=True, exist_ok=True)
    for c in chosen:
        (mails / f"{c.mail_id}.eml").write_bytes(message_bytes(**c.eml))
        records = [TruthRecord(mail_id=c.mail_id, split=split, booster=c.booster, received_at=c.received,  # type: ignore[arg-type]
                               sender=c.sender, customer_code=p.customer, lane=p.lane, style=c.style, language=c.lang,
                               template_ids=c.template_ids, has_pdf=c.has_pdf, fields=p.fields, challenges=p.tags,
                               challenge_detail=p.detail, order_index=i, order_count=len(c.parts))
                   for i, p in enumerate(c.parts)]
        text = (records[0].model_dump_json(indent=2, exclude=V1_OMITS) if single
                else RECORDS.dump_json(records, indent=2).decode("utf-8"))
        (truths / f"{c.mail_id}.json").write_text(text + "\n", encoding="utf-8", newline="\n")


# --- latent habits ------------------------------------------------------------------------------


def latent_habits(world: dm.World, splits: dict[str, list[Candidate]]) -> dict[str, Any]:
    customers = {}
    for c in world.ordering:
        customers[c.code] = {
            "tier": c.tier, "volume": c.volume, "start": c.start.isoformat(), "end": c.end.isoformat(),
            "country": c.country, "lang": c.lang, "office": c.office, "invoice": c.invoice_code,
            "key_account": c.key_account, "key_account_from": c.ka_from.isoformat() if c.ka_from else "",
            "ref_formats": c.ref_formats,
            "ref_switch": [c.ref_switch[0].isoformat(), c.ref_switch[1]] if c.ref_switch else [],
            "load_rule": c.load_rule, "unload_rule": c.unload_rule, "abbr": c.abbr, "pickup_format": c.pickup_format,
            "release_format": c.release_format, "delivery_format": c.delivery_format, "ltl": c.ltl,
            "alpha": round(c.alpha, 4),
            "goods": [{"name": g.spec.name, "group": g.spec.group, "family": g.spec.family, "template": g.template,
                       "templates": [t._asdict() for t in g.templates],
                       "rename": [g.rename[0].isoformat(), g.rename[1]] if g.rename else [],
                       "switch": [g.switch[0].isoformat(), g.switch[1], g.switch[2]] if g.switch else [],
                       "reweigh": [g.reweigh[0].isoformat(), g.reweigh[1]] if g.reweigh else []} for g in c.goods],
            "goods_weights": [round(w, 4) for w in c.goods_weights],
            "lanes": [lane_record(c, lane, dm.HISTORY_END) | {"index": lane.index, "load_first_code": lane.load.code,
                                                              "unload_first_code": lane.unload.code}
                      for lane in c.lanes],
        }
    drift = [{"customer": e.customer, "kind": e.kind, "field": e.field, "day": e.day.isoformat(), "old": e.old,
              "new": e.new, "goods": e.goods} for e in world.drift]
    sites = {s.code: {"kind": s.kind, "owner": s.owner or "", "load_hour": s.load_hour.strftime("%H:%M") if s.load_hour else "",
                      "unload_hour": s.unload_hour.strftime("%H:%M") if s.unload_hour else "",
                      "successor": s.successor.code if s.successor else "",
                      "migrated_on": s.migrated_on.isoformat() if s.migrated_on else "", "twin_of": s.twin_of or "",
                      "alias": s.alias or ""} for s in sorted(world.sites, key=lambda s: s.code)}
    new_lanes = {(c.mail_id if len(c.parts) == 1 else f"{c.mail_id}#{i}"): p.new_lane for split in splits.values()
                 for c in split for i, p in enumerate(c.parts) if p.new_lane}
    return {"seed": world.seed, "crp_multiplier": world.crp_multiplier, "customers": customers, "drift": drift,
            "sites": sites, "typos": world.typos, "new_lanes": new_lanes}


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=False) + "\n", encoding="utf-8",
                    newline="\n")


# --- manifest -----------------------------------------------------------------------------------


def file_entries(folder: Path) -> dict[str, Any]:
    files: dict[str, Any] = {}
    for path in sorted(p for p in folder.rglob("*") if p.is_file() and not p.name.startswith(".")
                       and p.name != "manifest.json"):
        data = path.read_bytes()
        text = data.decode("utf-8")
        entry: dict[str, Any] = {"sha256": hashlib.sha256(data).hexdigest(), "chars": len(text),
                                 "est_tokens": round(len(text) / CHARS_PER_TOKEN)}
        if path.suffix == ".csv":
            entry["rows"] = text.count("\n") - 1
        files[path.relative_to(folder).as_posix()] = entry
    return files


def manifest(folder: Path, name: str, seed: int, counts: dict[str, Any], multiplier: float,
             start: date = dm.HISTORY_START) -> dict[str, Any]:
    files = file_entries(folder)

    def tokens(prefix: str) -> int:
        return sum(v["est_tokens"] for k, v in files.items() if k.startswith(prefix))

    return {"name": name, "seed": seed, "profile": "road-freight",
            "history": {"start": start.isoformat(), "end": dm.HISTORY_END.isoformat()},
            "chars_per_token": CHARS_PER_TOKEN, "crp_multiplier": multiplier, "counts": counts,
            "tokens": {"core_history": files.get("tables/orders.csv", {}).get("est_tokens", 0),
                       "core_tables": tokens("tables/"), "distractors": tokens("distractors/")},
            "files": files}


# --- the whole thing ----------------------------------------------------------------------------


FROZEN = ("tables", "mails/dev", "truth/dev")  # committed and read by running benchmarks: compared, never rewritten
REPLACED = ("mails/test", "truth/test", "latent", "distractors")


def replaced(setup: Setup) -> tuple[str, ...]:
    return REPLACED if setup.distractors else tuple(p for p in REPLACED if p != "distractors")


def latent_modes(splits: dict[str, list[Candidate]], single: bool) -> dict[str, Any]:
    if single:
        return {c.mail_id: {"split": c.split, "customer": c.parts[0].customer, "fields": c.parts[0].modes}
                for split in splits.values() for c in split}
    return {c.mail_id: {"split": c.split, "orders": [{"customer": p.customer, "fields": p.modes} for p in c.parts]}
            for split in splits.values() for c in split}


def build(stage: Path, seed: int, name: str, setup: Setup = SETUPS["v1"]) -> dict[str, Any]:
    """Write the whole benchmark into an empty folder."""
    keys = load_profile(PROFILE).keys
    single = setup.config is dm.V1
    world = dm.build_world(seed, setup.config)
    history = dm.simulate_history(world, CORE_FIRST)
    write_tables(stage, keys, world, history)
    desk = index_desk(world, history, load_lexicons())
    tokens = customer_tokens(history, keys)
    if not single:
        desk.big = {code for code, n in tokens.items() if n > BIG_TOKENS}
    splits: dict[str, list[Candidate]] = {}
    for plan in setup.splits:
        splits[plan.name] = make_split(desk, plan, keys)
        write_split(stage, plan.name, splits[plan.name], single)
    write_json(stage / "latent" / "test_modes.json", latent_modes(splits, single))
    write_json(stage / "latent" / "habits.json", latent_habits(world, splits))
    if not setup.distractors:
        counts = {"customers": len(world.customers), "ordering_customers": len(world.ordering),
                  "sites": len(world.sites), "orders": len(history), "drift_events": len(world.drift),
                  "typos": len(world.typos), "big_customers": len(desk.big)}
        for split_name, chosen in splits.items():
            counts |= {f"{split_name}_mails": len(chosen), f"{split_name}_orders": sum(len(c.parts) for c in chosen)}
        write_json(stage / "manifest.json", manifest(stage, name, seed, counts, world.crp_multiplier,
                                                     setup.config.start))
        return counts
    distract = dm.build_distractors(world)
    d_history = dm.simulate_history(distract, DISTRACTOR_FIRST)
    write_csv(stage / "distractors" / "orders.csv", ["order_no", "order_date", *keys], order_rows(d_history))
    write_csv(stage / "distractors" / "customers.csv",
              ["code", "name", "email_domain", "street", "postcode", "city", "country"], customer_rows(distract))
    write_csv(stage / "distractors" / "sites.csv", ["code", "name", "street", "postcode", "city", "country", "active"],
              site_rows(distract.sites))
    counts: dict[str, Any] = {"customers": len(world.customers), "ordering_customers": len(world.ordering),
                              "sites": len(world.sites), "orders": len(history), "drift_events": len(world.drift),
                              "typos": len(world.typos)}
    counts |= {f"{name}_mails": len(c) for name, c in splits.items()}
    counts |= {"distractor_customers": len(distract.customers), "distractor_orders": len(d_history),
               "distractor_sites": len(distract.sites)}
    write_json(stage / "manifest.json", manifest(stage, name, seed, counts, world.crp_multiplier))
    return counts


def tree_bytes(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def install(stage: Path, out: Path, parts: tuple[str, ...] = REPLACED) -> None:
    """Move a finished build into place: frozen parts only where missing, the rest swapped whole by rename."""
    for part in FROZEN:
        target = out / part
        if target.exists():
            if tree_bytes(target) != tree_bytes(stage / part):
                raise SystemExit(f"{target} differs from this build; frozen files are never rewritten")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            (stage / part).rename(target)
    for part in parts:
        target, old = out / part, out / f"{part}.old"
        shutil.rmtree(old, ignore_errors=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            target.rename(old)
        (stage / part).rename(target)
        shutil.rmtree(old, ignore_errors=True)
    (stage / "manifest.json").replace(out / "manifest.json")
    if not (out / ".gitattributes").exists():
        (out / ".gitattributes").write_text("* -text\n", encoding="utf-8", newline="\n")


def generate(out: Path, seed: int = 7, setup: Setup = SETUPS["v1"]) -> dict[str, Any]:
    stage = out.parent / f".{out.name}.staging"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    try:
        counts = build(stage, seed, out.name, setup)
        out.mkdir(parents=True, exist_ok=True)
        install(stage, out, replaced(setup))
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return counts


def verify(out: Path, seed: int, setup: Setup = SETUPS["v1"]) -> bool:
    """Build again in a temporary folder and compare every file with what is installed."""
    with tempfile.TemporaryDirectory() as tmp:
        build(Path(tmp), seed, out.name, setup)
        fresh = (Path(tmp) / "manifest.json").read_bytes()
        b = json.loads(fresh)["files"]
    on_disk = file_entries(out)
    diff = sorted(k for k in b if on_disk.get(k, {}).get("sha256") != b[k]["sha256"])
    if (out / "manifest.json").read_bytes() != fresh:
        diff.append("manifest.json")
    for k in diff[:20]:
        print(f"differs: {k}", file=sys.stderr)
    return not diff


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", choices=sorted(SETUPS), default="v1")
    parser.add_argument("--out", type=Path, help="default data/desk-<config>")
    parser.add_argument("--seed", type=int, help="default 7 for v1, 11 for v2")
    parser.add_argument("--verify", action="store_true", help="build again and compare every file's sha256")
    args = parser.parse_args(argv)
    setup = SETUPS[args.config]
    out = args.out or ROOT / "data" / f"desk-{args.config}"
    seed = setup.seed if args.seed is None else args.seed
    counts = generate(out, seed, setup)
    print(json.dumps(counts, indent=1))
    if args.verify:
        same = verify(out, seed, setup)
        print("verify: identical" if same else "verify: DIFFERENT")
        return 0 if same else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
