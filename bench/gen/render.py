"""A mail's text and headers: signatures, date stamps, and the warehouse, forward, reply and quote-thread styles."""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from bench.desk.catalog import COUNTRY_NAMES
from bench.desk.config import DESK_DOMAIN, DESK_NAME, ORDER_MAILBOX, TZ
from bench.desk.entities import Contact, Customer, Site
from bench.desk.orders import OrderDraw
from bench.gen.index import DeskIndex
from bench.mailgen import styles as st
from bench.mailgen import surfaces as sf
from bench.mailgen.eml import address
from bench.mailgen.lexicon import Lexicon, Picker

STAMPS = {"en": "{wds}, {d} {mons} {yyyy} at {HH}:{MM}", "nl": "{wd} {d} {mon} {yyyy} {HH}:{MM}",
          "de": "{wd}, {d}. {mon} {yyyy} {HH}:{MM}", "fr": "{wd} {d} {mon} {yyyy} {HH}:{MM}",
          "it": "{wd} {d} {mon} {yyyy} {HH}:{MM}"}
ROUGH_WEIGHT = {"en": "approx. {t} t", "nl": "ca. {t} ton", "de": "ca. {t} t", "fr": "env. {t} t", "it": "circa {t} t"}


@dataclass
class Rendered:
    subject: str
    plain: str
    html: str
    sender: Contact
    sender_domain: str
    to: list[Any]
    cc: list[Any]
    in_reply_to: str
    identity: str
    stale: OrderDraw | None


def message_id(key: str, domain: str, kind: str = "") -> str:
    """A stable Message-ID from the mail's key; kind marks the older mail it answers ('.old', '.quote')."""
    return f"<{hashlib.sha256(key.encode()).hexdigest()[:20]}{kind}@{domain}>"


def desk_recipient() -> list[Any]:
    return [address("Scheldt Forwarding", ORDER_MAILBOX)]


def plain_text(lines: list[str]) -> str:
    return "\n".join(lines).rstrip() + "\n"


def sender_line(r: Rendered) -> str:
    return f"{r.sender.name} <{r.sender.email}>"


def mail_text(r: Rendered) -> str:
    """The mail as a reader gets it: From, To, Cc, Subject and the body."""
    head = [f"From: {sender_line(r)}", "To: " + ", ".join(str(a) for a in r.to)]
    if r.cc:
        head.append("Cc: " + ", ".join(str(a) for a in r.cc))
    return "\n".join(head + [f"Subject: {r.subject}", "", r.plain])


def eml_fields(r: Rendered, received: datetime, key: str,
               attachments: tuple[tuple[str, str, bytes], ...] = ()) -> dict[str, Any]:
    return {"sender": address(r.sender.name, r.sender.email), "to": r.to, "cc": r.cc, "date": received,
            "subject": r.subject, "plain": r.plain, "html": r.html, "in_reply_to": r.in_reply_to,
            "attachments": attachments, "message_id": message_id(key, r.sender_domain)}


def stamp(lex: Lexicon, moment: datetime) -> str:
    cal = lex.calendar
    return STAMPS[lex.lang].format(wd=cal["weekdays"][moment.weekday()], wds=cal["weekdays_short"][moment.weekday()],
                                   d=moment.day, mon=cal["months"][moment.month - 1],
                                   mons=cal["months_short"][moment.month - 1], yyyy=moment.year,
                                   HH=f"{moment.hour:02d}", MM=f"{moment.minute:02d}")


def customer_signature(cust: Customer, contact: Contact, lang: str) -> st.Signature:
    country = COUNTRY_NAMES[cust.country][lang] if cust.country != "BE" else ""
    return st.Signature(contact.name, contact.first, cust.name, cust.street, f"{cust.postcode} {cust.city.name}",
                        country, contact.phone, cust.phone, cust.vat, f"www.{cust.email_domain}")


def warehouse_signature(site: Site, contact: Contact, lang: str) -> st.Signature:
    op = site.operator
    assert op is not None
    country = COUNTRY_NAMES[site.country][lang] if site.country != "BE" else ""
    return st.Signature(contact.name, contact.first, op.name, site.street, f"{site.postcode} {site.city.name}",
                        country, contact.phone, site.phone, site.vat, f"www.{op.domain}")


def route_cities(detail: dict[str, Any], draw: OrderDraw, lex: Lexicon,
                 rng: random.Random) -> tuple[str, str] | None:
    """The route for a subject line, when the mail names both places by city or better."""
    kinds = {k: v["kind"] for k, v in detail["sites"].items()}
    if all(kinds.get(k) in ("full", "name_city", "city", "address") for k in ("load_site_code", "unload_site_code")):
        return sf.city_text(rng, lex, draw.lane.load), sf.city_text(rng, lex, draw.lane.unload)
    return None


def render(desk: DeskIndex, draw: OrderDraw, style: str, inner: str, c: st.Content, detail: dict[str, Any],
           pick: Picker, contact: Contact, lex: Lexicon, received: datetime, key: str,
           stale: OrderDraw | None) -> Rendered:
    """The mail in its style: a warehouse's, or the customer's own, booked on a quote, forwarded or replying."""
    cust, rng = draw.customer, pick.rng
    sig = customer_signature(cust, contact, lex.lang)
    subject = st.subject_line(lex, pick, c.cref, route_cities(detail, draw, lex, rng))
    r = Rendered(subject, "", "", contact, cust.email_domain, desk_recipient(), [], "", cust.email_domain, None)
    if style == "warehouse":
        r.plain = plain_text(warehouse_lines(r, draw, c, detail, pick, contact, lex))
        return r
    if style == "quote_booking":
        lines, r.subject, r.in_reply_to = quote_thread(desk, draw, c, pick, contact, lex, sig, received, key)
    else:
        lines, r.html = st.body_lines(inner, c, lex, pick, sig, sf.when_phrase)
    if style == "forward":
        lines, r.subject, r.sender = forward(desk, cust, contact, lines, r.subject, received, pick)
        r.sender_domain, r.html = r.sender.email.split("@")[1], ""
    elif style == "quoted":
        lines = quoted_reply(r, stale, lines, pick, contact, lex, sig, key)
    elif rng.random() < 0.2 and len(cust.contacts) > 1:
        other = next(x for x in cust.contacts if x is not contact)
        r.cc = [address(other.name, other.email)]
    r.plain = plain_text(lines)
    return r


def warehouse_lines(r: Rendered, draw: OrderDraw, c: st.Content, detail: dict[str, Any], pick: Picker,
                    contact: Contact, lex: Lexicon) -> list[str]:
    """The warehouse writes for its principal, named or not, and may copy the principal in."""
    cust, site, rng = draw.customer, draw.lane.load, pick.rng
    principal = cust.name if rng.random() < 0.7 else cust.short
    if not detail["principal_named"]:
        principal = ""
    hours = None
    if site.load_hour:
        hours = (site.load_hour.strftime("%H:%M"), f"{rng.choice((15, 16, 17)):02d}:00")
    sig = warehouse_signature(site, contact, lex.lang)
    lines = st.warehouse_mail(c, lex, pick, sig, sf.when_phrase, principal, str(rng.randint(1, 24)), hours)
    r.identity, r.sender_domain = principal, site.operator.domain
    if principal and rng.random() < 0.3:
        r.cc = [address(cust.contacts[0].name, cust.contacts[0].email)]
    return lines


def stale_lines(old: OrderDraw, pick: Picker, lex: Lexicon, sig: st.Signature) -> list[str]:
    """The older order a reply quotes, as the customer wrote it then."""
    rng, k = pick.rng, old.keyed
    c = st.Content(cref=k["customer_reference"])
    c.load = st.Leg(site=sf.city_text(rng, lex, old.lane.load), when=sf.date_text(rng, lex, k["load_date"]),
                    when_kind="absolute")
    c.unload = st.Leg(site=sf.city_text(rng, lex, old.lane.unload))
    if rng.random() < 0.6:
        c.weight = sf.weight_text(rng, lex.lang, k["gross_weight_kg"])
    if rng.random() < 0.5:
        c.goods = pick(lex, f"goods/{old.family}")
    return st.short_note(c, lex, pick, sig, sf.when_phrase)


def quoted_reply(r: Rendered, stale: OrderDraw, lines: list[str], pick: Picker, contact: Contact, lex: Lexicon,
                 sig: st.Signature, key: str) -> list[str]:
    """A new order written above an older one of the customer's, which it quotes."""
    old_subject = st.subject_line(lex, pick, stale.keyed["customer_reference"], None)
    moment = datetime.combine(stale.day, datetime.min.time(), TZ) + timedelta(minutes=pick.rng.randint(420, 1080))
    header = {"from": f"{contact.name} <{contact.email}>", "date": stamp(lex, moment), "subject": old_subject}
    old = stale_lines(stale, pick, lex, sig)
    lines = st.reply_wrap(pick(lex, "quoted_intro"), lines, lex, pick, header, old)
    r.subject = f"{pick(lex, 're_prefix')} {old_subject}"
    r.in_reply_to, r.html, r.stale = message_id(key, DESK_DOMAIN, ".old"), "", stale
    return lines


def forward(desk: DeskIndex, cust: Customer, contact: Contact, lines: list[str], subject: str, received: datetime,
            pick: Picker) -> tuple[list[str], str, Contact]:
    """The mail as a colleague of the writer, or a desk colleague, passes it on."""
    rng = pick.rng
    colleague, outer_lang = forwarder(desk, cust, contact, rng)
    outer = desk.lex[outer_lang]
    header = {"from": f"{contact.name} <{contact.email}>", "to": f"{colleague.name} <{colleague.email}>",
              "subject": subject, "date": stamp(outer, received - timedelta(minutes=rng.randint(5, 600)))}
    lines = st.forward_wrap(lines, outer, pick, st.Signature(colleague.name, colleague.first), header)
    return lines, f"{pick(outer, 'fwd_prefix')} {subject}", colleague


def forwarder(desk: DeskIndex, cust: Customer, contact: Contact, rng: random.Random) -> tuple[Contact, str]:
    others = [x for x in cust.contacts if x is not contact]
    if others and rng.random() < 0.2:
        other = rng.choice(others)
        return other, other.lang
    colleague = rng.choice(desk.world.colleagues)
    return colleague, colleague.lang


def quote_thread(desk: DeskIndex, draw: OrderDraw, c: st.Content, pick: Picker, contact: Contact, lex: Lexicon,
                 sig: st.Signature, received: datetime, key: str) -> tuple[list[str], str, str]:
    """The booking on top of the desk's price and the request it answered: the booking's values are the order's."""
    rng = pick.rng
    cities = (sf.city_text(rng, lex, draw.lane.load), sf.city_text(rng, lex, draw.lane.unload))
    ask = st.Content(load=st.Leg(site=cities[0]), unload=st.Leg(site=cities[1]), goods=pick(lex, f"goods/{draw.family}"))
    if c.weight:
        ask.weight = ROUGH_WEIGHT[lex.lang].format(t=max(1, round(draw.actual.weight / 1000)))
    asked = received - timedelta(days=rng.randint(1, 6), minutes=rng.randint(0, 600))
    priced = asked + timedelta(minutes=rng.randint(40, 600))
    colleague = rng.choice(desk.world.colleagues)
    subject = pick(lex, "subject_quote").format(load=cities[0], unload=cities[1])
    request = st.quote_request(ask, lex, pick, sig, sf.when_phrase)
    price = st.rate_reply(lex, pick, str(rng.randrange(650, 2400, 10)), st.Signature(colleague.name, colleague.first),
                          DESK_NAME)
    answer = st.quoted_below(price, lex, pick, {"from": f"{contact.name} <{contact.email}>", "date": stamp(lex, asked),
                                                "subject": subject}, request)
    re_subject = f"{pick(lex, 're_prefix')} {subject}"
    lines = st.quoted_below(st.booking(c, lex, pick, sig), lex, pick, {"from": f"{colleague.name} <{colleague.email}>",
                                                                       "date": stamp(lex, priced), "subject": re_subject},
                            answer)
    return lines, re_subject, message_id(key, DESK_DOMAIN, ".quote")
