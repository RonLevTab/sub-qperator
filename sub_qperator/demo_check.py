"""The judge's check: the demo's recorded Savant answers, read again through today's engine with no key and no network.

Each demo mail goes through the recorded triage and, when it is an order, through the same build, checks and
shaping as a live reading, with the recorded answer in place of the call. A recording whose cache key equals
today's request was made on this very desk and prompt. Ends with DEMO OK, or DEMO FAILED and a non-zero exit.
"""

from __future__ import annotations

import os
from pathlib import Path

from sub_qperator.app.replay import ReplayClassifier, ReplayClient
from sub_qperator.desk import load_desk
from sub_qperator.engine import read
from sub_qperator.engine.changes import question
from sub_qperator.engine.prompt import stable_block
from sub_qperator.mail import parse_mime
from sub_qperator.profile import load_profile


def demo_check(root: Path, replays: Path, mails: Path, desk_name: str = "desk-v2") -> bool:
    os.environ.pop("SUBQ_API_KEY", None)  # nothing here may reach SubQ
    profile = load_profile(root / "profiles" / "road-freight.yaml")
    desk = load_desk(profile, root / "data" / desk_name / "tables")
    client, triage = ReplayClient(replays), ReplayClassifier(replays / "triage")
    stable = stable_block(profile, desk)
    ok, read_mails, orders, set_aside = True, 0, 0, 0
    print(f"Desk: {len(desk.history):,} past orders. Recorded answers in {replays}.\n")
    for eml in sorted(mails.glob("*.eml")):
        mail, blobs = parse_mime(eml.read_bytes())
        sorted_out = triage.classify(mail)
        if sorted_out.decision == "not_order":
            set_aside += 1
            print(f"{eml.stem}: set aside by Snap as {sorted_out.category.replace('_', ' ')}")
            continue
        record = client.record_for(mail.text())
        if record is None:
            ok = False
            print(f"{eml.stem}: no recorded reading")
            continue
        reading, _, request = read(profile, desk, mail, client, effort="low", blobs=blobs, stable=stable)
        if reading.error:
            ok = False
            print(f"{eml.stem}: {reading.error}")
            continue
        read_mails += 1
        orders += len(reading.orders)
        evidence = [e for o in reading.orders for e in o.evidence.values()]
        quoted = [e for e in evidence if e.source == "mail" and e.quote.strip()]
        found = sum(1 for e in quoted if e.quote_span is not None)
        in_file = sum(1 for e in quoted if any(f.code == "quote_in_file" for f in e.flags))
        warned = sum(1 for e in evidence for f in e.flags if f.level == "warn")
        u = reading.usage
        cached = u.cached_tokens / u.prompt_tokens if u and u.prompt_tokens else 0
        same = (record.cache_key == request.cache_key) if record.cache_key else None
        made = {True: "on this desk and prompt", False: f"with prompt version {record.prompt_version}",
                None: "before cache keys were kept"}[same]
        quotes = f"{found} of {len(quoted)} quotes found in the mail" + (f", {in_file} in a file Savant read" if in_file else "")
        print(f"{eml.stem}: {len(reading.orders)} order(s), {quotes}, {warned} flags for review; one request of "
              f"{u.prompt_tokens if u else 0:,} tokens, {cached:.0%} cached; recorded {made}")
    changes = sum(1 for k in profile.watch if client.record_for(question(profile, k)) is not None)
    print(f"\nWhat changed: recorded answers for {changes} of {len(profile.watch)} watched fields.")
    print(f"{read_mails} mails read from recordings into {orders} orders, {set_aside} set aside. No API key, no network.")
    print("DEMO OK" if ok and read_mails else "DEMO FAILED")
    return ok and read_mails > 0
