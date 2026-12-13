"""Desk v2 with its mailbox: what the desk was sent besides orders, some of which changes how an order is keyed.

A forwarder's desk is told things outside the orders: a warehouse no longer takes tautliners, a customer wants its
invoices sent to its holding, a product got a new name, a branch takes over a country's customers. Those mails come
from whoever runs the site or the account, weeks before the order, and the order mail never mentions them. This
builds `data/desk-v2n`: desk v2's tables, mails and truth, plus `mailbox/mailbox.jsonl` (the notices among about
2,000 routine mails) and the truth changed where a notice in force on the order's day changes a field. A notice that
is not in force yet, or was postponed by a later mail, changes nothing, and those fields are marked too.

    uv run python -m bench.notices
"""

from __future__ import annotations

import csv
import json
import random
import shutil
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "desk-v2"
DST = ROOT / "data" / "desk-v2n"
DESK = "Scheldt Forwarding <orders@scheldt-forwarding.example>"
OPS = "Scheldt Forwarding, Operations <operations@scheldt-forwarding.example>"
SEED = 13
START, END = date(2026, 9, 1), date(2026, 12, 3)
ROUTINE = 6000
MEGA, TAUT = "13.6 MEGA", "13.6 TAUTLINER"


@dataclass
class Rule:
    """What one notice (or a notice and its postponement) does to the orders it concerns."""

    name: str
    kind: str  # dock, office, invoice, goods, key_account
    since: date
    in_force: bool = True  # False: postponed by a later mail
    site: str = ""
    countries: tuple[str, ...] = ()
    customers: tuple[str, ...] = ()
    old: str = ""
    new: str = ""
    mails: list[dict[str, Any]] = field(default_factory=list)


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def slug(name: str) -> str:
    words = [w for w in "".join(c.lower() if c.isalnum() else " " for c in name).split() if w not in ("nv", "bv", "sa", "sas", "gmbh", "ltd", "spa", "s", "p", "a")]
    return "-".join(words[:2]) or "site"


def mail(day: date, sender: str, subject: str, text: str, rng: random.Random) -> dict[str, Any]:
    at = datetime(day.year, day.month, day.day, rng.randint(7, 17), rng.randint(0, 59))
    return {"date": at.isoformat(timespec="minutes"), "from": sender, "to": DESK, "subject": subject, "text": text.strip()}


def site_sender(site: dict[str, str], person: str) -> str:
    return f"{person} <{person.split()[0].lower()}.{person.split()[-1].lower()}@{slug(site['name'])}.example>"


def customer_sender(c: dict[str, str], person: str) -> str:
    return f"{person} <{person.split()[0].lower()}.{person.split()[-1].lower()}@{c['email_domain']}>"


def address(site: dict[str, str]) -> str:
    return f"{site['street']}, {site['postcode']} {site['city']}"


# --- The notices that change orders, and the ones that only look as if they do -----------------------------------


def notices(sites: dict[str, dict[str, str]], customers: dict[str, dict[str, str]], rng: random.Random) -> tuple[list[Rule], list[dict[str, str]]]:
    rules: list[Rule] = []
    new_customers: list[dict[str, str]] = []

    s = sites["BEANR015"]
    r = Rule("dock_schelveld", "dock", date(2026, 12, 1), site="BEANR015", old=TAUT, new=MEGA)
    r.mails.append(mail(date(2026, 10, 22), site_sender(s, "Griet Vermeulen"), "Nieuwe docks vanaf 1 december", f"""
Beste transportpartner,

Vanaf maandag 1 december 2026 werken we in {s['name']} ({address(s)}) met onze nieuwe geautomatiseerde laad- en losdocks.
Aan deze docks kunnen we enkel nog trailers met achterdeuren en een binnenhoogte van 3 m bedienen: gelieve vanaf die datum uitsluitend mega trailers in te zetten.
Schuifzeilers (tautliners) kunnen niet meer aan de docks en worden geweigerd.

Met vriendelijke groeten,
Griet Vermeulen
Site manager, {s['name']}""", rng))
    rules.append(r)

    s = sites["BELOM007"]
    r = Rule("dock_brenvliet", "dock", date(2026, 12, 14), site="BELOM007", old=TAUT, new=MEGA)
    r.mails.append(mail(date(2026, 11, 9), site_sender(s, "Tom Peeters"), "Dock works Lommel - equipment from 14 December", f"""
Dear carriers and forwarders,

Our warehouse in Lommel ({s['name']}, {address(s)}) is being fitted with new high-bay docks.
From 14 December 2026 we will only be able to receive and load mega trailers at all doors. Curtain-siders cannot be handled at the new doors and will be sent back.
Until 13 December nothing changes.

Kind regards,
Tom Peeters
Warehouse operations""", rng))
    rules.append(r)

    s = sites["DEDTM004"]
    r = Rule("dock_waldwald", "dock", date(2026, 12, 1), site="DEDTM004", old=TAUT, new=MEGA)
    r.mails.append(mail(date(2026, 11, 3), site_sender(s, "Sabine Krüger"), "Wichtig: Fahrzeugvorgaben ab 01.12.2026", f"""
Sehr geehrte Damen und Herren,

ab dem 01.12.2026 werden im Lager {s['name']}, {address(s)}, ausschließlich Mega-Trailer abgefertigt.
Planenauflieger (Tautliner) können an unseren Rampen nicht mehr be- oder entladen werden.
Bitte berücksichtigen Sie dies bei allen Aufträgen ab diesem Datum.

Mit freundlichen Grüßen
Sabine Krüger
Leitung Logistik""", rng))
    rules.append(r)

    r = Rule("office_uk", "office", date(2026, 12, 1), countries=("GB",), old="ANR", new="GNT")
    trap = Rule("office_spain", "office", date(2027, 2, 1), countries=("ES",), old="ANR", new="GNT")
    r.mails.append(mail(date(2026, 11, 17), OPS, "Organisation: UK and Spain accounts move to Gent", """
Team,

As announced at the team meeting: the Gent branch takes over customer accounts from the Antwerp head office.
- Customers based in the United Kingdom: Gent handles all their orders from 1 December 2026.
- Customers based in Spain: Gent takes them over from 1 February 2027. Until then they stay with Antwerp.
Key the office accordingly on every order from those dates.

Operations""", rng))
    rules += [r, trap]

    r = Rule("office_nl", "office", date(2026, 12, 7), countries=("NL",), old="ANR", new="GNK")
    r.mails.append(mail(date(2026, 11, 24), "Kristof Aerts <kristof.aerts@scheldt-forwarding.example>", "Dutch customers to Genk", """
Collega's,

Ter info: vanaf maandag 7 december 2026 neemt het kantoor in Genk alle klanten met zetel in Nederland over van Antwerpen.
Alle orders van die klanten met laaddatum vanaf 7 december gaan dus naar Genk.

Kristof""", rng))
    rules.append(r)

    c = customers["FONIGAGRRHE01"]
    holding = {**c, "code": "FONIGAGRRHE02", "name": "Fonignac Holding SAS", "email_domain": "fonignac-holding.example",
               "street": "12 Boulevard de la Paix"}
    new_customers.append(holding)
    r = Rule("invoice_fonignac", "invoice", date(2026, 12, 1), customers=("FONIGAGRRHE01",), new="FONIGAGRRHE02")
    r.mails.append(mail(date(2026, 11, 12), customer_sender(c, "Claire Dubois"), "Nouvelle adresse de facturation", f"""
Bonjour,

Suite à la réorganisation de notre groupe, merci d'adresser toutes les factures de transport à partir du 1er décembre 2026 à :
{holding['name']}, {holding['street']}, {holding['postcode']} {holding['city']}.
Les commandes restent passées par {c['name']} comme d'habitude.

Cordialement,
Claire Dubois
Comptabilité fournisseurs""", rng))
    rules.append(r)

    c = customers["EDERHCONHAM01"]
    sales = {**c, "code": "EDERHCONHAM02", "name": "Ederhagen Keramik Vertrieb GmbH", "email_domain": "ederhagen-vertrieb.example",
             "street": "Speicherstadt 8"}
    new_customers.append(sales)
    r = Rule("invoice_ederhagen", "invoice", date(2026, 12, 14), customers=("EDERHCONHAM01",), new="EDERHCONHAM02")
    r.mails.append(mail(date(2026, 11, 26), customer_sender(c, "Jonas Weber"), "Rechnungsempfänger ab 14.12.", f"""
Hallo zusammen,

für alle Transporte mit Ladedatum ab dem 14.12.2026 stellen Sie bitte die Rechnung an unsere Vertriebsgesellschaft:
{sales['name']}, {sales['street']}, {sales['postcode']} {sales['city']}.
Transporte mit Ladedatum bis 13.12. werden wie bisher an {c['name']} berechnet.

Viele Grüße
Jonas Weber""", rng))
    rules.append(r)

    c = customers["TORANCHEPDV01"]
    r = Rule("goods_torani", "goods", date(2026, 12, 1), customers=("TORANCHEPDV01",), old="PET RESIN BOTTLE GRADE", new="PET RESIN BG-80")
    r.mails.append(mail(date(2026, 11, 5), customer_sender(c, "Marco Bianchi"), "New product name on transport documents", f"""
Dear partners,

please note that from 1 December 2026 our product PET RESIN BOTTLE GRADE is sold under its new name PET RESIN BG-80.
The product itself does not change. Please use the new name on all transport orders and CMRs from that date.

Best regards,
Marco Bianchi
{c['name']}""", rng))
    rules.append(r)

    c = customers["MERSTPAPAAL01"]
    r = Rule("goods_merstede", "goods", date(2026, 12, 1), customers=("MERSTPAPAAL01",), old="STRETCH FILM EU", new="STRETCH FILM ECO 23MU")
    r.mails.append(mail(date(2026, 10, 30), customer_sender(c, "Els Claes"), "Nieuwe productnaam stretchfolie", f"""
Dag allemaal,

Onze STRETCH FILM EU wordt vanaf 1 december 2026 vervangen door STRETCH FILM ECO 23MU (dunnere, gerecycleerde folie).
Gelieve vanaf dan die naam te gebruiken op de transportopdrachten.

Groeten,
Els Claes
{c['name']}""", rng))
    rules.append(r)

    named = [customers["FONRIAUTCRL01"], customers["KEMLACHELOM01"]]
    r = Rule("key_accounts", "key_account", date(2026, 12, 1), customers=tuple(c["code"] for c in named), new="KA1")
    r.mails.append(mail(date(2026, 11, 20), OPS, "Two new key accounts from 1 December", f"""
Hi all,

From 1 December 2026 {named[0]['name']} ({named[0]['city']}) and {named[1]['name']} ({named[1]['city']}) are key accounts.
All their orders go to the Key accounts department from that day, whatever the direction.

Operations""", rng))
    rules.append(r)

    s = sites["BEANR022"]
    r = Rule("dock_velvliet_postponed", "dock", date(2026, 12, 1), in_force=False, site="BEANR022", old=TAUT, new=MEGA)
    r.mails.append(mail(date(2026, 10, 15), site_sender(s, "Bart Jacobs"), "Vanaf 1 december enkel mega trailers", f"""
Geachte partner,

Vanaf 1 december 2026 ontvangen wij in {s['name']} ({address(s)}) enkel nog mega trailers. Tautliners worden niet meer gelost.

Met vriendelijke groet,
Bart Jacobs""", rng))
    r.mails.append(mail(date(2026, 11, 24), site_sender(s, "Bart Jacobs"), "RE: Vanaf 1 december enkel mega trailers - uitgesteld", f"""
Geachte partner,

De werken aan onze docks lopen vertraging op. De beperking tot mega trailers die we op 15 oktober aankondigden, gaat NIET in op 1 december.
Tot nader bericht zijn tautliners in {s['name']} ({s['city']}) dus nog steeds welkom. We laten de nieuwe datum tijdig weten.

Met vriendelijke groet,
Bart Jacobs""", rng))
    rules.append(r)

    s = sites["BEHSL002"]
    r = Rule("dock_rijmans_2027", "dock", date(2027, 1, 11), site="BEHSL002", old=TAUT, new=MEGA)
    r.mails.append(mail(date(2026, 11, 27), site_sender(s, "Wim Claes"), "Mega trailers only from 11 January 2027", f"""
Dear partners,

After the renovation of our loading bays, {s['name']} ({address(s)}) will accept mega trailers only, from 11 January 2027.
Until then all equipment is welcome as usual.

Regards,
Wim Claes""", rng))
    rules.append(r)

    c = customers["ADANICHENVR01"]
    holding = {**c, "code": "ADANICHENVR02", "name": "Adani Polimeri Holding S.p.A.", "email_domain": "adani-holding.example",
               "street": "Corso Italia 3"}
    new_customers.append(holding)
    r = Rule("invoice_adani_2027", "invoice", date(2027, 1, 1), customers=("ADANICHENVR01",), new="ADANICHENVR02")
    r.mails.append(mail(date(2026, 11, 30), customer_sender(c, "Luca Ferrari"), "Fatturazione dal 1 gennaio 2027", f"""
Buongiorno,

dal 1 gennaio 2027 vi preghiamo di intestare tutte le fatture di trasporto a {holding['name']}, {holding['street']}, {holding['postcode']} {holding['city']}.
Fino al 31 dicembre 2026 nulla cambia.

Cordiali saluti,
Luca Ferrari""", rng))
    rules.append(r)
    return rules, new_customers


# --- What each rule does to the truth ------------------------------------------------------------------------------


def _day(text: str) -> date | None:
    try:
        return date.fromisoformat(text) if text else None
    except ValueError:
        return None


def order_day(t: dict[str, Any], leg: str = "load") -> date:
    f = t["fields"]
    first = "unload_date" if leg == "unload" else "load_date"
    return _day(f[first]["expected"]) or _day(f["load_date"]["expected"]) or date.fromisoformat(t["received_at"][:10])


def apply(rules: list[Rule], t: dict[str, Any], countries: dict[str, str]) -> list[tuple[str, bool]]:
    """Change one true order where a rule concerns it; each rule it touched, and whether the value changed."""
    f, touched = t["fields"], []

    def mark(key: str, new: str | None, name: str) -> None:
        cell = f[key]
        if cell["stated"]:
            return
        if new is not None:
            cell["expected"] = new
        cell["basis"] = "notice"
        touched.append((name, new is not None))

    for r in rules:
        if r.kind == "dock":
            legs = [leg for leg, key in (("load", "load_site_code"), ("unload", "unload_site_code")) if f[key]["expected"] == r.site]
            if legs and f["equipment_type"]["expected"] == r.old:
                applies = r.in_force and any(order_day(t, leg) >= r.since for leg in legs)
                mark("equipment_type", r.new if applies else None, r.name)
        elif r.kind == "office":
            if countries.get(t["customer_code"]) in r.countries and f["office_code"]["expected"] == r.old:
                mark("office_code", r.new if r.in_force and order_day(t) >= r.since else None, r.name)
        elif r.kind == "invoice":
            if t["customer_code"] in r.customers:
                mark("invoice_party_code", r.new if r.in_force and order_day(t) >= r.since else None, r.name)
        elif r.kind == "goods":
            if t["customer_code"] in r.customers and f["goods_description"]["expected"] == r.old:
                mark("goods_description", r.new if r.in_force and order_day(t) >= r.since else None, r.name)
        elif r.kind == "key_account" and t["customer_code"] in r.customers and f["department_code"]["expected"] != r.new:
            mark("department_code", r.new if r.in_force and order_day(t) >= r.since else None, r.name)
    return touched


# --- Everything else the desk was sent --------------------------------------------------------------------------

CARRIERS = ["Van Dyck Transport", "Kempen Trucking", "Transports Lefèvre", "Spedition Hollmann", "Autotrasporti Rinaldi",
            "Noordzee Logistics", "Ardennes Fret", "Baltic Road Cargo", "Weststar Haulage", "Trans Iberia Carga"]
PEOPLE = ["Anna Smit", "Peter Janssens", "Lisa Wouters", "Marc Dupont", "Julia Fischer", "Paolo Greco", "Sophie Laurent",
          "Koen Maes", "Nadia El Amrani", "Tim Verbeke", "Sara Rossi", "Hans Becker", "Emma Willems", "Ruben Smet"]


def routine(orders: list[dict[str, str]], sites: dict[str, dict[str, str]], customers: dict[str, dict[str, str]],
            rng: random.Random, n: int) -> list[dict[str, Any]]:
    """Order-related mail with no notice in it: PODs, delays, invoices, quotes, slot bookings, greetings."""
    recent = [o for o in orders if o["order_date"] >= "2026-08-25"]
    out = []
    for _ in range(n):
        o = rng.choice(recent)
        c, lo, un = customers.get(o["customer_code"]), sites.get(o["load_site_code"]), sites.get(o["unload_site_code"])
        if not (c and lo and un):
            continue
        day = min(END, max(START, date.fromisoformat(o["order_date"]) + timedelta(days=rng.randint(0, 9))))
        carrier, person = rng.choice(CARRIERS), rng.choice(PEOPLE)
        ref = o["customer_reference"] or o["order_no"]
        kind = rng.randrange(9)
        if kind == 0:
            m = mail(day, f"{carrier} <planning@{slug(carrier)}.example>", f"POD {o['order_no']}", f"""
Hello,

Attached the signed CMR for order {o['order_no']}, delivered at {un['name']}, {un['city']} on {o['unload_date'] or o['load_date']}.
No remarks at delivery.

Regards,
{person}
{carrier}""", rng)
        elif kind == 1:
            m = mail(day, f"{carrier} <dispatch@{slug(carrier)}.example>", f"Delay {o['order_no']} - {lo['city']}", f"""
Hi,

Our truck for {o['order_no']} ({lo['city']} to {un['city']}) is stuck in traffic near {rng.choice(['Antwerp', 'Liège', 'Venlo', 'Lyon', 'Milano', 'Köln'])}.
New ETA at {un['name']} around {rng.randint(9, 17)}:{rng.choice(['00', '15', '30', '45'])}. Can you inform the receiver?

{person}""", rng)
        elif kind == 2:
            m = mail(day, customer_sender(c, person), f"Invoice question {ref}", f"""
Dear Sir/Madam,

On your invoice for our reference {ref} we see a waiting-time charge at {lo['name']} in {lo['city']}.
Could you send us the driver's times on site? We would like to check it before payment.

Thank you,
{person}
{c['name']}""", rng)
        elif kind == 3:
            dest = rng.choice(list(sites.values()))
            m = mail(day, customer_sender(c, person), f"Rate request {lo['city']} - {dest['city']}", f"""
Hello,

Could you quote a full truck from {lo['city']} ({lo['country']}) to {dest['city']} ({dest['country']}), about {rng.randint(8, 24)} t of {o['goods_description'].lower()}, loading in the first half of next month?
Validity until the end of the quarter please.

Best regards,
{person}
{c['name']}""", rng)
        elif kind == 4:
            m = mail(day, site_sender(un, person), f"Slot confirmation {o['order_no']}", f"""
Good morning,

Unloading slot for your truck with reference {ref} is confirmed at {un['name']}, {address(un)}.
Please make sure the driver reports at the gate 15 minutes before the slot.

Kind regards,
{person}
Goods reception""", rng)
        elif kind == 5:
            m = mail(day, customer_sender(c, person), f"RE: {ref}", f"""
Hi,

Thanks for the quick pickup at {lo['name']} today. The receiver in {un['city']} confirmed the delivery window.
We will send the next loads as usual.

{person}""", rng)
        elif kind == 6:
            m = mail(day, f"{carrier} <accounts@{slug(carrier)}.example>", f"Invoice {rng.randint(10000, 99999)} - {o['order_no']}", f"""
Dear colleagues,

Please find our invoice for transport {o['order_no']} ({lo['city']} - {un['city']}, {o['equipment_type'].lower()}).
Payment term 30 days end of month.

Accounting
{carrier}""", rng)
        elif kind == 7:
            m = mail(day, site_sender(lo, person), f"Loading {ref} ready", f"""
Hello,

The goods for reference {ref} ({o['package_count'] or 'the'} {o['package_type'].lower() or 'units'}) are ready for loading at {lo['name']} from {rng.randint(6, 10)}:00.
Loading dock {rng.randint(1, 24)}.

{person}""", rng)
        else:
            m = mail(day, customer_sender(c, person), f"Holiday opening hours {c['name']}", f"""
Dear partners,

Our offices in {c['city']} are closed on {rng.choice(['24 and 25 December', '25 and 26 December', '31 December and 1 January'])}.
For urgent transports please contact our duty phone.

Season's greetings,
{person}
{c['name']}""", rng)
        out.append(m)
    return out


def decoys(sites: dict[str, dict[str, str]], customers: dict[str, dict[str, str]], used_sites: set[str],
           used_customers: set[str], rng: random.Random) -> list[dict[str, Any]]:
    """Notices like the real ones about sites and customers no test or dev order touches."""
    out = []
    free_sites = [s for code, s in sorted(sites.items()) if code not in used_sites]
    free_customers = [c for code, c in sorted(customers.items()) if code not in used_customers]
    for s in rng.sample(free_sites, 25):
        day = START + timedelta(days=rng.randint(0, (END - START).days))
        since = day + timedelta(days=rng.randint(10, 60))
        person = rng.choice(PEOPLE)
        out.append(mail(day, site_sender(s, person), f"Equipment at our docks from {since:%d %B %Y}", f"""
Dear partners,

From {since:%d %B %Y} {s['name']} ({address(s)}) can only handle {rng.choice(['mega trailers', 'box trailers', 'trailers with a tail lift', 'reefers for chilled goods'])} at its docks.
Please plan your equipment accordingly.

{person}""", rng))
    for s in rng.sample(free_sites, 15):
        day = START + timedelta(days=rng.randint(0, (END - START).days))
        person = rng.choice(PEOPLE)
        out.append(mail(day, site_sender(s, person), "Closed between Christmas and New Year", f"""
Hello,

{s['name']} in {s['city']} is closed from 24 December until 1 January. No loading or unloading on those days.

{person}""", rng))
    for c in rng.sample(free_customers, 12):
        day = START + timedelta(days=rng.randint(0, (END - START).days))
        person = rng.choice(PEOPLE)
        out.append(mail(day, customer_sender(c, person), "Invoicing address", f"""
Dear partner,

From {day + timedelta(days=rng.randint(10, 40)):%d %B %Y} please send your invoices to our accounts payable department at {c['street']}, {c['postcode']} {c['city']}, by e-mail only: invoices@{c['email_domain']}.

{person}
{c['name']}""", rng))
    return out


DISCLAIMERS = [
    (
        "This e-mail and any attachments are confidential and may be legally privileged. If you are not the intended "
        "recipient, please notify the sender immediately and delete it; any use, copying or disclosure is prohibited. "
        "E-mail transmission cannot be guaranteed to be secure or error-free. We accept no liability for any damage "
        "caused by viruses or by the content of this message. All our activities are subject to the General Conditions "
        "of the Belgian Freight Forwarders (2005), available on request."
    ),
    (
        "Disclaimer: all services are performed under the CMR Convention and our general terms and conditions, which "
        "limit our liability. Quotations are valid for 14 days unless stated otherwise, subject to space and equipment "
        "availability, and exclude tolls, waiting time beyond two hours, and any surcharges introduced by authorities. "
        "Please consider the environment before printing this e-mail."
    ),
    (
        "Diese E-Mail enthält vertrauliche und/oder rechtlich geschützte Informationen. Wenn Sie nicht der richtige "
        "Adressat sind oder diese E-Mail irrtümlich erhalten haben, informieren Sie bitte sofort den Absender und "
        "vernichten Sie diese Mail. Das unerlaubte Kopieren sowie die unbefugte Weitergabe dieser Mail ist nicht gestattet. "
        "Wir arbeiten ausschließlich auf Grundlage der Allgemeinen Deutschen Spediteurbedingungen (ADSp 2017)."
    ),
    (
        "Questo messaggio e i suoi allegati sono indirizzati esclusivamente alle persone indicate e possono contenere "
        "informazioni riservate. Se avete ricevuto questo messaggio per errore, vi preghiamo di informarci immediatamente "
        "e di cancellarlo. Ai sensi del Regolamento UE 2016/679 (GDPR) i vostri dati sono trattati per la sola gestione "
        "del rapporto commerciale."
    ),
]


def dress(m: dict[str, Any], rng: random.Random, quotes: list[dict[str, Any]]) -> None:
    """A mail as it arrives: the sender's signature, often a legal footer, and sometimes the mail it answers."""
    name, _, addr = m["from"].partition(" <")
    domain = addr.rstrip(">").partition("@")[2]
    org = domain.removesuffix(".example").replace("-", " ").title()
    sig = (f"\n\n--\n{name}\n{rng.choice(['Logistics coordinator', 'Customer service', 'Transport planner', 'Supply chain', 'Accounts', 'Site manager'])}\n"
           f"{org}\nT +32 {rng.randint(2, 9)} {rng.randint(100, 999)} {rng.randint(10, 99)} {rng.randint(10, 99)}  |  www.{domain}")
    text = m["text"] + sig
    if rng.random() < 0.75:
        text += "\n\n" + rng.choice(DISCLAIMERS)
    if quotes and rng.random() < 0.45:
        q = rng.choice(quotes)
        quoted = "\n".join("> " + line for line in q["text"].splitlines())
        text += f"\n\n-----Original Message-----\nFrom: {q['from']}\nSent: {q['date']}\nSubject: {q['subject']}\n\n{quoted}"
    m["text"] = text


def main() -> None:
    rng = random.Random(SEED)
    if DST.exists():
        shutil.rmtree(DST)
    shutil.copytree(SRC, DST, ignore=shutil.ignore_patterns("truth"))
    sites = {r["code"]: r for r in read_csv(SRC / "tables" / "sites.csv")}
    customers = {r["code"]: r for r in read_csv(SRC / "tables" / "customers.csv")}
    orders = read_csv(SRC / "tables" / "orders.csv")
    rules, new_customers = notices(sites, customers, rng)

    with (DST / "tables" / "customers.csv").open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(next(iter(customers.values()))))
        writer.writerows(new_customers)

    countries = {code: c["country"] for code, c in customers.items()}
    touched: dict[str, dict[str, int]] = {}
    used_sites: set[str] = set()
    used_customers: set[str] = set()
    for split in ("dev", "test"):
        for path in sorted((SRC / "truth" / split).glob("*.json")):
            records = json.loads(path.read_text(encoding="utf-8"))
            for t in records:
                used_customers.add(t["customer_code"])
                used_sites.update(t["lane"])
                names = apply(rules, t, countries)
                if names:
                    t["challenges"] = [*t.get("challenges", []), "notice"]
                for name, changed in names:
                    row = touched.setdefault(name, {"dev": 0, "test": 0, "changed_dev": 0, "changed_test": 0})
                    row[split] += 1
                    row[f"changed_{split}"] += changed
            out = DST / "truth" / split / path.name
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8")

    box = [m for r in rules for m in r.mails]
    box += decoys(sites, customers, used_sites | {r.site for r in rules}, used_customers, rng)
    plain = routine(orders, sites, customers, rng, ROUTINE)
    quotes = [dict(m) for m in plain]
    box += plain
    for m in box:
        dress(m, rng, quotes)
    box.sort(key=lambda m: m["date"])
    for i, m in enumerate(box, 1):
        m["id"] = f"m{i:05d}"
    (DST / "mailbox").mkdir(exist_ok=True)
    with (DST / "mailbox" / "mailbox.jsonl").open("w", encoding="utf-8") as f:
        for m in box:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")
    chars = sum(len(m["text"]) + len(m["subject"]) + 80 for m in box)
    latent = {"rules": [{k: (str(v) if isinstance(v, date) else v) for k, v in r.__dict__.items() if k != "mails"}
                        | {"mails": [m["id"] for m in box if m in r.mails]} for r in rules], "touched": touched}
    (DST / "latent" / "notices.json").write_text(json.dumps(latent, ensure_ascii=False, indent=1), encoding="utf-8")
    manifest = json.loads((SRC / "manifest.json").read_text(encoding="utf-8"))
    manifest["name"] = "desk-v2n"
    manifest["mailbox"] = {"mails": len(box), "notices": sum(len(r.mails) for r in rules), "chars": chars}
    (DST / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{DST.name}: {len(box)} mails ({chars:,} characters), notices touch: {json.dumps(touched)}")


if __name__ == "__main__":
    main()
