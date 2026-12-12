"""The rest of a desk's inbox, for the triage eval: mails that are not orders, plus changes and bookings that are.

    uv run python -m bench.nonorders        # writes data/triage/mails/*.eml and data/triage/labels.json
"""

from __future__ import annotations

import json
import random
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "triage"

COMPANIES = [
    ("Velden Plastics BV", "veldenplastics.example", "Anke Velden"),
    ("Brugmann Metall GmbH", "brugmann-metall.example", "Jonas Brugmann"),
    ("Ceramiche Arnaldi SpA", "arnaldi-ceramiche.example", "Giulia Arnaldi"),
    ("Lacroix Emballages SA", "lacroix-emb.example", "Claire Lacroix"),
    ("Nordhaven Foods NV", "nordhaven.example", "Pieter Claes"),
    ("Kessel Chemie AG", "kessel-chemie.example", "Mara Kessel"),
]
CITIES = ["Genk", "Antwerpen", "Venlo", "Novara", "Lyon", "Krefeld", "Gent", "Verona", "Rotterdam", "Duisburg", "Lille", "Milano"]

# (want, label, subject, body, attachment names); fields in braces are filled per mail.
TEMPLATES: list[tuple[str, str, str, str, list[str]]] = [
    ("not_order", "quote_request", "Price request {city1} - {city2}",
     "Hello,\n\nCould you send us your best rate for a full truck from {city1} to {city2}? We expect about one load a week from January, {weight} kg on {pallets} pallets.\n\nKind regards,\n{person}\n{company}", []),
    ("not_order", "quote_request", "Quotation needed: {pallets} pallets {city1} to {city2} on {date}",
     "Hi team,\n\nBefore we book: what would you charge for the following?\nLoading: {city1}, {date} from 08:00\nUnloading: {city2}\nGoods: {pallets} pallets, {weight} kg\n\nPlease send your offer today, we confirm the booking after.\n\nThanks,\n{person}", []),
    ("not_order", "quote_request", "Prijsaanvraag {city1} - {city2}",
     "Goedemiddag,\n\nKunnen jullie een prijs geven voor een complete vracht van {city1} naar {city2}, {weight} kg? Graag jullie beste tarief.\n\nMet vriendelijke groet,\n{person}", []),
    ("not_order", "quote_request", "Anfrage Frachtpreis {city1} nach {city2}",
     "Guten Tag,\n\nbitte senden Sie uns ein Angebot für {pallets} Paletten ({weight} kg) von {city1} nach {city2}, Ladetermin {date}. Wir entscheiden morgen.\n\nMit freundlichen Grüßen\n{person}", []),
    ("not_order", "quote_request", "Richiesta quotazione {city1} - {city2}",
     "Buongiorno,\n\nci potete mandare una quotazione per un camion completo da {city1} a {city2}, carico il {date}, {weight} kg?\n\nCordiali saluti,\n{person}", []),
    ("not_order", "quote_request", "Demande de prix {city1} - {city2}",
     "Bonjour,\n\npourriez-vous nous faire une offre pour un camion complet de {city1} à {city2}, {pallets} palettes, {weight} kg ? Merci de répondre avant vendredi.\n\nCordialement,\n{person}", []),
    ("not_order", "invoice_or_payment", "Invoice {inv}",
     "Dear customer,\n\nPlease find attached invoice {inv} for transport services in November, amount EUR {amount}, due in 30 days.\n\nAccounts receivable\n{company}", ["{inv}.pdf"]),
    ("not_order", "invoice_or_payment", "Payment advice",
     "Hello,\n\nWe paid the following invoices today: {inv}, {inv2}. Total EUR {amount}.\n\nRegards,\n{person}, Accounts payable", []),
    ("not_order", "invoice_or_payment", "Herinnering openstaande factuur {inv}",
     "Beste,\n\nVolgens onze administratie is factuur {inv} van EUR {amount} nog niet betaald. Graag binnen 8 dagen te voldoen.\n\nMet vriendelijke groet,\n{person}", []),
    ("not_order", "invoice_or_payment", "Gutschrift {inv}",
     "Sehr geehrte Damen und Herren,\n\nanbei erhalten Sie die Gutschrift {inv} für den Auftrag {ref} (Wartezeit in {city1}).\n\nMit freundlichen Grüßen\n{person}", ["Gutschrift_{inv}.pdf"]),
    ("not_order", "invoice_or_payment", "Invoice question order {ref}",
     "Hi,\n\nYour invoice {inv} for our order {ref} ({city1} to {city2} on {date}) shows a waiting time surcharge. Can you explain it?\n\nThanks,\n{person}", []),
    ("not_order", "status_question", "Where is our truck?",
     "Hello,\n\nOur load from yesterday has not arrived in {city2} yet. Can you tell us where the truck is?\n\nThanks,\n{person}", []),
    ("not_order", "status_question", "ETA order {ref}",
     "Hi,\n\nCould you give us the ETA for order {ref}, loaded in {city1} on {date}? The warehouse in {city2} closes at 16:00.\n\nBest regards,\n{person}", []),
    ("not_order", "status_question", "Status zending {ref}",
     "Hallo,\n\nWanneer wordt zending {ref} geleverd in {city2}? De klant belt ons al de hele ochtend.\n\nGroeten,\n{person}", []),
    ("not_order", "status_question", "Lieferstatus Auftrag {ref}",
     "Hallo,\n\nkönnen Sie mir bitte den aktuellen Status zu Auftrag {ref} mitteilen? Ladung am {date} in {city1}.\n\nDanke und Gruß\n{person}", []),
    ("not_order", "status_question", "Stato spedizione {ref}",
     "Buongiorno,\n\nmi sapete dire a che punto è la spedizione {ref} partita da {city1}?\n\nGrazie,\n{person}", []),
    ("not_order", "status_question", "Retard livraison {ref}",
     "Bonjour,\n\nla livraison {ref} prévue le {date} à {city2} n'est pas arrivée. Merci de nous informer.\n\nCordialement,\n{person}", []),
    ("not_order", "newsletter_or_marketing", "Logistics insights - December edition",
     "Discover our new warehouse solutions! Join our webinar on {date}.\n\nRead more on our website.\n\nYou receive this mail because you subscribed. Unsubscribe here.", []),
    ("not_order", "newsletter_or_marketing", "Invitation: Transport and Logistics Fair 2027",
     "Dear partner,\n\nWe are pleased to invite you to our booth at the fair in {city1}, hall 4. Register now.\n\nThe {company} team", []),
    ("not_order", "newsletter_or_marketing", "Winter tyres for your fleet",
     "Save up to 30% on winter tyres this month. Order online before {date}.\n\nUnsubscribe", []),
    ("not_order", "newsletter_or_marketing", "Nieuwsbrief december",
     "In deze nieuwsbrief: nieuwe tolheffing in Duitsland, rijverboden tijdens de feestdagen en ons nieuwe kantoor in {city1}.\n\nAfmelden", []),
    ("not_order", "other", "Automatic reply: order {ref}",
     "I am out of the office until 4 January with limited access to email. For urgent matters please contact {email}.", []),
    ("not_order", "other", "Afwezig: transportopdracht {ref}",
     "Ik ben afwezig tot en met maandag. Voor dringende zaken kunt u terecht bij {email}.", []),
    ("not_order", "other", "Signed CMR order {ref}",
     "Hello,\n\nPlease find attached the signed CMR for order {ref}, delivered {date} in {city2}.\n\nRegards,\n{person}", ["CMR_{ref}.pdf"]),
    ("not_order", "other", "POD {ref}", "Proof of delivery attached.\n\n{person}", ["POD_{ref}.jpg"]),
    ("not_order", "other", "RE: order {ref}", "Thanks, well received.\n\n{person}", []),
    ("not_order", "other", "Closing days end of year",
     "Dear partners,\n\nPlease note that our warehouse in {city1} is closed from 24 to 27 December and on 1 January. No loadings or deliveries on those days.\n\nKind regards,\n{person}\n{company}", []),
    ("not_order", "other", "New contact person",
     "Hello,\n\nFrom 1 January {person} takes over the transport planning at {company}. Please send all confirmations to {email}.\n\nBest regards", []),
    ("not_order", "other", "Your mailbox is almost full",
     "Your mailbox has exceeded its storage limit. Click here to verify your account within 24 hours or your messages will be deleted.", []),
    ("not_order", "other", "Rate increase 2027",
     "Dear customer,\n\nDue to higher toll and wage costs our rates increase by 4.5% from 1 January 2027.\n\nKind regards,\n{company}", []),
    ("order", "order_change", "Cancel truck {date}",
     "Hello,\n\nplease cancel the truck for {date}, order {ref}. The goods are not ready.\n\nSorry,\n{person}", []),
    ("order", "order_change", "Change order {ref}",
     "Hi,\n\nsmall change for order {ref}: loading moves to {date} 10:00, same place. Thanks!\n\n{person}", []),
    ("order", "order_change", "Wijziging order {ref}",
     "Hallo,\n\nvoor order {ref}: graag 2 paletten extra meenemen, totaal {pallets} paletten. Laaddatum blijft {date}.\n\nGroeten,\n{person}", []),
    ("order", "order_change", "Storno Auftrag {ref}",
     "Guten Tag,\n\nbitte stornieren Sie den Auftrag {ref} vom {date}.\n\nMit freundlichen Grüßen\n{person}", []),
    ("order", "transport_order", "RE: Quotation needed: {pallets} pallets {city1} to {city2}",
     "OK for your price, please book it for {date}. Same details as below.\n\n{person}\n\n> Loading: {city1}, {date} from 08:00\n> Unloading: {city2}\n> Goods: {pallets} pallets, {weight} kg", []),
    ("order", "transport_order", "Conferma ordine",
     "Buongiorno,\n\nconfermiamo il trasporto da {city1} a {city2} per il {date}, {pallets} bancali, {weight} kg. Riferimento {ref}.\n\nSaluti,\n{person}", []),
    ("order", "transport_order", "Please see attached", "Hello,\n\nplease see attached.\n\nRegards,\n{person}", ["Transport order {ref}.pdf"]),
    ("order", "transport_order", "Commande transport {ref}",
     "Bonjour,\n\nmerci d'organiser l'enlèvement à {city1} le {date}, {pallets} palettes pour {city2}.\n\nCordialement,\n{person}", []),
]


def fill(rng: random.Random) -> dict[str, str]:
    company, domain, person = rng.choice(COMPANIES)
    city1, city2 = rng.sample(CITIES, 2)
    day = datetime(2026, 12, 1) + timedelta(days=rng.randint(3, 30))
    return {
        "company": company, "domain": domain, "person": person, "city1": city1, "city2": city2,
        "date": day.strftime(rng.choice(["%d.%m.%Y", "%d/%m/%Y", "%Y-%m-%d"])),
        "weight": str(rng.choice([8400, 12500, 18450, 22000, 24000])), "pallets": str(rng.randint(10, 33)),
        "ref": f"{rng.choice(['PO', 'TO', 'ORD', ''])}{rng.randint(4500000, 4599999)}",
        "inv": f"INV-2026-{rng.randint(1000, 9999)}", "inv2": f"INV-2026-{rng.randint(1000, 9999)}",
        "amount": f"{rng.randint(400, 9000)},{rng.randint(0, 99):02d}", "email": f"planning@{domain}",
    }


def build(rng: random.Random, index: int, template: tuple[str, str, str, str, list[str]]) -> bytes:
    _, _, subject, body, files = template
    values = fill(rng)
    m = EmailMessage()
    m["From"] = f"{values['person']} <{values['person'].split()[0].lower()}@{values['domain']}>"
    m["To"] = "orders@desk.example"
    m["Subject"] = subject.format(**values)
    m["Date"] = format_datetime(datetime(2026, 12, 1, 7, tzinfo=UTC) + timedelta(hours=rng.randint(0, 260), minutes=rng.randint(0, 59)))
    m["Message-ID"] = make_msgid(idstring=f"triage{index}", domain=values["domain"])
    m.set_content(body.format(**values))
    for name in files:
        m.add_attachment(b"%PDF-1.4\n%placeholder\n", maintype="application", subtype="octet-stream", filename=name.format(**values))
    return bytes(m)


def main() -> None:
    rng = random.Random(23)
    (OUT / "mails").mkdir(parents=True, exist_ok=True)
    labels = {}
    index = 0
    for template in TEMPLATES:
        for _ in range(2):
            name = f"t{index:03d}.eml"
            (OUT / "mails" / name).write_bytes(build(rng, index, template))
            labels[name] = {"want": template[0], "label": template[1]}
            index += 1
    (OUT / "labels.json").write_text(json.dumps(labels, indent=1), encoding="utf-8")
    wants = [v["want"] for v in labels.values()]
    print(f"wrote {len(labels)} mails: {wants.count('not_order')} not orders, {wants.count('order')} orders")


if __name__ == "__main__":
    main()
