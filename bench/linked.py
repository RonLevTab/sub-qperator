"""Desk v2x: desk v2r with notices that need two mails weeks apart.

Each chain is an early mail that changes nothing on its own (a site's nickname, a building's opening day, a customer's
new name, a project's customer list, a letter later withdrawn by its date) and a later mail that names a change only
through the first: "Halle Nord", "once the new building is open", "Arvenne Steel", "the Kestrel customers", "our letter
of 14 October". A reader that sees one part of the mailbox at a time has half of it.

    python -m bench.linked
"""

from __future__ import annotations

import csv
import json
import random
import shutil
from datetime import date
from pathlib import Path
from typing import Any

from bench.notices import OPS, address, customer_sender, dress, mail, site_sender

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "desk-v2r"
DST = ROOT / "data" / "desk-v2x"
SEED = 29


def rows(name: str) -> dict[str, dict[str, str]]:
    with (SRC / "tables" / f"{name}.csv").open(encoding="utf-8", newline="") as f:
        return {r["code"]: r for r in csv.DictReader(f)}


def rule(chain: str, name: str, kind: str, since: str, new: str, *, site: str = "", customers: tuple[str, ...] = (),
         old: str = "", in_force: bool = True) -> dict[str, Any]:
    return {"name": name, "kind": kind, "since": since, "in_force": in_force, "site": site, "countries": [],
            "customers": list(customers), "old": old, "new": new, "mails": [], "group": "linked", "chain": chain}


def chains(sites: dict[str, dict[str, str]], cust: dict[str, dict[str, str]],
           rng: random.Random) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The mails and the notices they make together."""
    s, c, out = sites, cust, []

    def add(day: date, sender: str, subject: str, text: str, chain: str) -> None:
        m = mail(day, sender, subject, text, rng)
        dress(m, rng, [])  # a signature and a footer, never the other mail of its chain quoted
        m["chain"] = chain
        out.append(m)

    # S1: a site's nickname, given once
    add(date(2026, 9, 14), site_sender(s["DEHAM010"], "Julia Fischer"), "Our second warehouse", f"""
Dear partners,

Since this month we also load and unload at our second warehouse, {address(s['DEHAM010'])}.
On site, in our planning and in our mails it is called Halle Nord. Opening hours are the same as in Dortmund.

Kind regards,
Julia Fischer""", "s1")
    add(date(2026, 11, 23), site_sender(s["DEHAM010"], "Julia Fischer"), "Halle Nord", """
Sehr geehrte Damen und Herren,

ab dem 7. Dezember 2026 kann die Halle Nord nur noch Megatrailer abfertigen.
Bitte disponieren Sie entsprechend.

Mit freundlichen Grüßen
Julia Fischer""", "s1")

    # S2
    add(date(2026, 9, 22), site_sender(s["DEDUI003"], "Ruben Smet"), "New location open for loading", f"""
Hello,

Our third location, {address(s['DEDUI003'])}, is now open for loading. Our drivers and planners call it the
Rheinhafen warehouse, so you will see that name on our loading lists.

Best regards,
Ruben Smet""", "s2")
    add(date(2026, 11, 25), site_sender(s["DEDUI003"], "Ruben Smet"), "Rheinhafen warehouse: equipment", """
Hello,

From 14 December 2026 the Rheinhafen warehouse can only handle box trailers at its docks.

Best regards,
Ruben Smet""", "s2")

    # S3
    add(date(2026, 9, 18), site_sender(s["NLEIN002"], "Koen Maes"), "Nieuw magazijn", f"""
Beste relatie,

Sinds deze maand werken wij ook vanuit ons nieuwe magazijn aan de {address(s['NLEIN002'])}.
Intern noemen we het Hal Oost; die naam staat ook op onze laadlijsten.

Met vriendelijke groet,
Koen Maes""", "s3")
    add(date(2026, 11, 30), site_sender(s["NLEIN002"], "Koen Maes"), "Hal Oost", """
Beste relatie,

Vanaf 11 december 2026 kan Hal Oost alleen nog mega-trailers laden en lossen.

Met vriendelijke groet,
Koen Maes""", "s3")

    # E1: the day comes from an earlier mail
    add(date(2026, 10, 2), site_sender(s["DEMUC005"], "Paolo Greco"), "Neubau Lagerweg", f"""
Guten Tag,

unser Neubau, {address(s['DEMUC005'])}, wird am 30. November 2026 in Betrieb genommen.
Bis dahin läuft alles wie bisher über die Hafenstraße.

Freundliche Grüße
Paolo Greco""", "e1")
    add(date(2026, 11, 4), site_sender(s["DEMUC005"], "Paolo Greco"), "Neubau: Fahrzeuge", """
Guten Tag,

sobald der Neubau in Betrieb ist, können dort nur noch Kofferauflieger beladen und entladen werden.

Freundliche Grüße
Paolo Greco""", "e1")

    # E2
    add(date(2026, 9, 25), site_sender(s["FRVAL002"], "Marc Dupont"), "Nouvel entrepôt frigorifique", f"""
Bonjour,

Notre nouvel entrepôt frigorifique, {address(s['FRVAL002'])}, ouvrira le 9 décembre 2026.

Cordialement,
Marc Dupont""", "e2")
    add(date(2026, 10, 29), site_sender(s["FRVAL002"], "Marc Dupont"), "Entrepôt frigorifique : véhicules", """
Bonjour,

Dès l'ouverture de l'entrepôt frigorifique, seules les remorques frigorifiques pourront y être chargées.

Cordialement,
Marc Dupont""", "e2")

    # W: a withdrawal that names the letter only by its date
    add(date(2026, 10, 14), site_sender(s["DELEV011"], "Anna Smit"), "Equipment from 1 December", f"""
Dear partners,

From 1 December 2026 our site at {address(s['DELEV011'])} can only handle mega trailers.

Kind regards,
Anna Smit""", "w")
    add(date(2026, 10, 20), site_sender(s["DELEV012"], "Anna Smit"), "Equipment from 1 December", f"""
Dear partners,

From 1 December 2026 our site at {address(s['DELEV012'])} can only handle box trailers.

Kind regards,
Anna Smit""", "w")
    add(date(2026, 11, 24), site_sender(s["DELEV011"], "Anna Smit"), "Our letter of 14 October", """
Dear partners,

The change announced in our letter of 14 October is withdrawn: all equipment stays welcome at that site.
Our letter of 20 October stands.

Kind regards,
Anna Smit""", "w")

    # R1: a customer under a new name
    add(date(2026, 9, 17), customer_sender(c["BRAVESTELEU01"], "Sophie Laurent"), "Our new name", """
Dear partner,

As of today Braveld Steel NV operates under the name Arvenne Steel NV. Our address, VAT number and bank details
do not change, and neither does our customer number with you. From now on we write from arvenne-steel.example.

Kind regards,
Sophie Laurent""", "r1")
    add(date(2026, 11, 26), "Sophie Laurent <sophie.laurent@arvenne-steel.example>", "Invoicing from December", f"""
Dear partner,

From 1 December 2026 please invoice all transports for Arvenne Steel to our parent company,
{c['BELVISTELEH01']['name']}, {c['BELVISTELEH01']['street']}, {c['BELVISTELEH01']['postcode']} {c['BELVISTELEH01']['city']}.

Kind regards,
Sophie Laurent
Arvenne Steel NV""", "r1")

    # R2
    add(date(2026, 9, 29), customer_sender(c["CASELFOOBLQ01"], "Paolo Greco"), "Cambio di denominazione", """
Gentili partner,

da oggi Casello Alimentari S.p.A. cambia denominazione in Valcasa Alimentari S.p.A. Sede, partita IVA e
coordinate bancarie restano invariate, così come il nostro codice cliente presso di voi.

Cordiali saluti,
Paolo Greco""", "r2")
    add(date(2026, 12, 1), "Paolo Greco <paolo.greco@valcasa.example>", "Fatturazione dal 2027", f"""
Gentili partner,

dal 1 gennaio 2027 vi preghiamo di intestare tutte le fatture di trasporto di Valcasa Alimentari alla
capogruppo {c['BERINFOOMIL01']['name']}, {c['BERINFOOMIL01']['street']}, {c['BERINFOOMIL01']['postcode']} {c['BERINFOOMIL01']['city']}.

Cordiali saluti,
Paolo Greco
Valcasa Alimentari S.p.A.""", "r2")

    # P1: a project's customer list, its start day later
    add(date(2026, 9, 8), OPS, "Project Kestrel: customer list", f"""
Hi all,

For Project Kestrel: once it goes live, these customers move to the Genk team and are keyed to the Genk office:
- {c['BIALMPAPWRO01']['name']} ({c['BIALMPAPWRO01']['city']})
- {c['BERONFOOSAS01']['name']} ({c['BERONFOOSAS01']['city']})
The go-live date follows.

Operations""", "p1")
    add(date(2026, 11, 20), OPS, "Project Kestrel go-live", """
Hi all,

Project Kestrel goes live on Monday 14 December 2026. From that day the Kestrel customers' orders are keyed to the
Genk office.

Operations""", "p1")

    # P2
    add(date(2026, 9, 30), OPS, "Delta-klanten", f"""
Dag iedereen,

Na de herschikking in Gent gaan de volgende klanten naar het team in Antwerpen (kantoor Antwerpen):
- {c['BEAUOAUTSXB01']['name']} ({c['BEAUOAUTSXB01']['city']})
- {c['ARDOVPAPDKK01']['name']} ({c['ARDOVPAPDKK01']['city']})
We noemen ze de Delta-klanten. De datum volgt.

Operations""", "p2")
    add(date(2026, 11, 27), OPS, "Delta: datum", """
Dag iedereen,

De Delta-klanten gaan op maandag 4 januari 2027 over naar kantoor Antwerpen.

Operations""", "p2")

    rules = [
        rule("s1", "linked_halle_nord", "dock", "2026-12-07", "13.6 MEGA", site="DEHAM010"),
        rule("s2", "linked_rheinhafen", "dock", "2026-12-14", "45FT BOX", site="DEDUI003"),
        rule("s3", "linked_hal_oost", "dock", "2026-12-11", "13.6 MEGA", site="NLEIN002"),
        rule("e1", "linked_neubau", "dock", "2026-11-30", "45FT BOX", site="DEMUC005"),
        rule("e2", "linked_cold_store", "dock", "2026-12-09", "13.6 REEFER", site="FRVAL002"),
        rule("w", "linked_withdrawn", "dock", "2026-12-01", "13.6 MEGA", site="DELEV011", in_force=False),
        rule("w", "linked_letter_stands", "dock", "2026-12-01", "45FT BOX", site="DELEV012"),
        rule("r1", "linked_arvenne", "invoice", "2026-12-01", "BELVISTELEH01", customers=("BRAVESTELEU01",)),
        rule("r2", "linked_valcasa", "invoice", "2027-01-01", "BERINFOOMIL01", customers=("CASELFOOBLQ01",)),
        rule("p1", "linked_kestrel_bialmax", "office", "2026-12-14", "GNK", customers=("BIALMPAPWRO01",), old="ANR"),
        rule("p1", "linked_kestrel_berone", "office", "2026-12-14", "GNK", customers=("BERONFOOSAS01",), old="ANR"),
        rule("p2", "linked_delta_beauois", "office", "2027-01-04", "ANR", customers=("BEAUOAUTSXB01",), old="GNT"),
        rule("p2", "linked_delta_ardoville", "office", "2027-01-04", "ANR", customers=("ARDOVPAPDKK01",), old="GNT"),
    ]
    return out, rules


def build() -> None:
    if DST.exists():
        shutil.rmtree(DST)
    shutil.copytree(SRC, DST, ignore=shutil.ignore_patterns("mailbox", "mails", "truth"))
    old = [json.loads(line) for line in (SRC / "mailbox" / "mailbox.jsonl").read_text(encoding="utf-8").splitlines()]
    new, rules = chains(rows("sites"), rows("customers"), random.Random(SEED))
    box = sorted(old + new, key=lambda m: m["date"])
    ids = {m["id"]: f"r{i:05d}" for i, m in enumerate(box, 1) if "id" in m}
    for i, m in enumerate(box, 1):
        m["id"] = f"r{i:05d}"
    latent = json.loads((SRC / "latent" / "notices.json").read_text(encoding="utf-8"))
    for r in latent["rules"]:
        r["mails"], r["group"] = [ids.get(m, m) for m in r["mails"]], "single"
    for r in rules:
        chain = r.pop("chain")
        r["mails"] = [m["id"] for m in new if m["chain"] == chain]
    for m in new:
        del m["chain"]
    latent["rules"] += rules
    manifest = json.loads((SRC / "manifest.json").read_text(encoding="utf-8"))
    manifest.update(name=DST.name, built_from=SRC.name, linked={"mails": len(new), "notices": len(rules), "seed": SEED})
    manifest["counts"]["mailbox"] = len(box)
    (DST / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    (DST / "latent" / "notices.json").write_text(json.dumps(latent, ensure_ascii=False, indent=1), encoding="utf-8")
    (DST / "mailbox").mkdir(exist_ok=True)
    (DST / "mailbox" / "mailbox.jsonl").write_text("".join(json.dumps(m, ensure_ascii=False) + "\n" for m in box),
                                                   encoding="utf-8")
    chars = sum(len(m["subject"]) + len(m["text"]) for m in box)
    print(f"{DST.name}: {len(box)} mails ({len(new)} linked), {chars:,} characters, {len(latent['rules'])} notices")


if __name__ == "__main__":
    build()
