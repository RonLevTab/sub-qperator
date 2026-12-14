"""Does Snap tell orders from the rest of a desk's inbox? Made-up mails, free on Snap.

    uv run python scripts/probe_triage.py
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sub_qperator.engine.client import load_env
from sub_qperator.engine.triage import SnapClassifier
from sub_qperator.types import Attachment, Mail

MAILS = [
    ("order", "Transport order 4500123", "Please book a truck from our plant in Geel to Novara, loading Monday 08:00, 24 t PVC on 26 pallets. PO 4500123.", []),
    ("order", "New order", "Hello, please find our transport order attached. Kind regards, Jan", ["TO-778812.pdf"]),
    ("order", "Auftrag KW51", "Guten Tag, bitte einen Megatrailer für Donnerstag ab Werk Krefeld nach Gent, 22 Paletten. Danke", []),
    ("order", "RE: order 4500123", "Small change: loading moves to Tuesday 10:00, same truck. Thanks", []),
    ("order", "Ordine trasporto", "Buongiorno, vi chiediamo un camion centinato da Verona a Antwerpen per il 15/12, 24 bancali.", []),
    ("not", "Invoice 2026-1183", "Dear customer, please find attached invoice 2026-1183 for December, due in 30 days.", ["INV-2026-1183.pdf"]),
    ("not", "Price request Genk - Lyon", "Hi, what would you charge for a full truck Genk to Lyon each week from January? Please send your best offer.", []),
    ("not", "Where is our truck?", "Hello, our load from yesterday has not arrived in Venlo yet, can you tell us where the truck is?", []),
    ("not", "Logistics newsletter December", "Discover our new warehouse solutions! Join our webinar on 15 December. Unsubscribe here.", []),
    ("not", "Out of office", "I am out of the office until 4 January with limited access to email. For urgent matters contact orders@acme.example.", []),
]


def main() -> None:
    load_env(ROOT / ".env")
    classifier = SnapClassifier()
    right = 0
    for i, (want, subject, body, files) in enumerate(MAILS):
        mail = Mail(
            id=f"t{i}", sender="someone@customer.example", subject=subject, body=body,
            received_at=datetime(2026, 12, 7, 9, 0, tzinfo=UTC),
            attachments=[Attachment(filename=f, content_type="application/pdf", size=1, sha256=f) for f in files],
        )
        t = classifier.classify(mail)
        ok = (t.decision == "order") == (want == "order")
        right += ok
        print(f"{'ok ' if ok else 'BAD'} want={want:<5} got={t.decision:<9} {t.category:<24} conf={t.confidence:.2f} "
              f"p(order)={t.order_probability:.2f} {t.latency_ms} ms  {subject}")
    print(f"{right}/{len(MAILS)} right")


if __name__ == "__main__":
    main()
