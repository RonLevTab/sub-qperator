"""Desk v2xx: desk v2x with twice the mail.

Desk v2x's 3,825 mails stay as they are, with the same 27 notices, look-alikes, tables and truth. A second batch of
routine mail, written the way desk v2r's was (`bench.realmail`: the same writer, situations drawn from the desk's
own orders, 40% of them near the sites and customers the notices are about), but with another seed, is merged in by
date. The notices are the same; there is twice as much mail around them.

    uv run python -m bench.doubled            # writes the mail (SubQ calls), then builds data/desk-v2xx
    DOUBLED_BUILD_ONLY=1 uv run python -m bench.doubled
    DOUBLED_BUILD_ONLY=1 DOUBLED_UPTO=130 DOUBLED_DST=desk-v2xx-130 uv run python -m bench.doubled   # the first 130 batches
"""

from __future__ import annotations

import json
import os
import random
import shutil
from pathlib import Path

from bench import realmail
from sub_qperator.engine.client import load_env

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "desk-v2x"
DST = ROOT / "data" / "desk-v2xx"
CACHE = ROOT / "runs" / "realmail-2"
SEED = 43
BATCHES = 385


def write_mail(workers: int) -> None:
    realmail.SRC, realmail.CACHE, realmail.SEED, realmail.BATCHES = SRC, CACHE, SEED, BATCHES
    realmail.write_mail(workers)


def build(dst: Path = DST, upto: int | None = None) -> None:
    """Desk v2x plus the written batches, all of them or the first `upto` by number."""
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(SRC, dst, ignore=shutil.ignore_patterns("mailbox"))
    old = [json.loads(line) for line in (SRC / "mailbox" / "mailbox.jsonl").read_text(encoding="utf-8").splitlines()]
    files = sorted(CACHE.glob("*.json"))
    if upto is not None:
        files = [p for p in files if int(p.stem) < upto]
    written = [m for p in files for m in json.loads(p.read_text(encoding="utf-8"))]
    rng, quotes = random.Random(SEED + 1), [dict(m) for m in written]
    for m in written:
        realmail.wrap(m, rng, quotes)
    box = sorted(old + written, key=lambda m: m["date"])
    ids = {m["id"]: f"r{i:05d}" for i, m in enumerate(box, 1) if "id" in m}
    for i, m in enumerate(box, 1):
        m["id"] = f"r{i:05d}"
    (dst / "mailbox").mkdir(exist_ok=True)
    (dst / "mailbox" / "mailbox.jsonl").write_text("".join(json.dumps(m, ensure_ascii=False) + "\n" for m in box),
                                                   encoding="utf-8")
    latent = json.loads((dst / "latent" / "notices.json").read_text(encoding="utf-8"))
    for r in latent["rules"]:
        r["mails"] = [ids[m] for m in r["mails"]]
    (dst / "latent" / "notices.json").write_text(json.dumps(latent, ensure_ascii=False, indent=1), encoding="utf-8")
    chars = sum(len(m["subject"]) + len(m["text"]) for m in box)
    manifest = json.loads((dst / "manifest.json").read_text(encoding="utf-8"))
    manifest.update(name=dst.name, built_from=SRC.name, doubled={"written": len(written), "batches": len(files), "seed": SEED, "chars": chars})
    manifest["counts"]["mailbox"] = len(box)
    (dst / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{dst.name}: {len(box)} mails ({len(written)} written), {chars:,} characters, {len(latent['rules'])} notices")


def main() -> None:
    load_env(ROOT / ".env")
    if os.environ.get("DOUBLED_BUILD_ONLY") != "1":
        write_mail(int(os.environ.get("DOUBLED_WORKERS", "6")))
    upto = os.environ.get("DOUBLED_UPTO")
    build(ROOT / "data" / os.environ.get("DOUBLED_DST", DST.name), int(upto) if upto else None)


if __name__ == "__main__":
    main()
