"""A fingerprint of what the engine sends and how it shapes answers, so a refactor can prove it changed neither.

    uv run python -m scripts.fingerprint --out var/before.json
    uv run python -m scripts.fingerprint --out var/after.json --against var/before.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

from bench.arms import CANDIDATES
from bench.truth import load_truth
from contextdesk.desk import load_desk
from contextdesk.engine.client import RawAnswer
from contextdesk.engine.focus import Retriever, focus_rows, sender
from contextdesk.engine.prompt import Request, build_messages, stable_block
from contextdesk.engine.shape import shape
from contextdesk.mail import parse_mime
from contextdesk.profile import load_profile
from contextdesk.types import Desk, Profile

ROOT = Path(__file__).resolve().parents[1]
DESKS = ("desk-v1", "desk-v2")
USAGE = ("prompt_tokens", "cached_tokens", "completion_tokens", "reasoning_tokens")


def digest(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()[:16]


def expected(truth: Any, key: str) -> Any:
    f = truth.fields[key]
    return f["expected"] if isinstance(f, dict) else f.expected


def prompts(profile: Profile, folder: Path, desk: Desk) -> dict[str, str]:
    """Every arm's request (or row choice) for every dev mail."""
    retriever, stable, bare = Retriever(profile, desk), stable_block(profile, desk), replace(desk, history=[])
    out = {}
    for path in sorted((folder / "mails" / "dev").glob("*.eml")):
        mail, blobs = parse_mime(path.read_bytes())
        key, text, domain = f"{folder.name}/{path.stem}", mail.text(), mail.sender_domain
        pointed = replace(desk, focus=focus_rows(retriever, text, domain), sender=sender(retriever, domain))
        truth = load_truth(folder / "truth" / "dev" / f"{path.stem}.json")[0]
        keyed = retriever.keyed(truth.customer_code, expected(truth, "load_site_code"), expected(truth, "unload_site_code"), text, CANDIDATES)
        out[f"{key}/mail"] = digest(build_messages(profile, bare, mail, blobs=blobs).messages)
        out[f"{key}/full"] = digest(build_messages(profile, desk, mail, blobs=blobs, stable=stable).messages)
        out[f"{key}/full_focus"] = digest(build_messages(profile, pointed, mail, blobs=blobs, stable=stable).messages)
        out[f"{key}/bm25"] = digest([r.get("order_no") for r in retriever.bm25(text, domain, CANDIDATES)])
        out[f"{key}/keyed"] = digest([r.get("order_no") for r in keyed])
    return out


def shaped(profile: Profile, folder: Path, desk: Desk) -> dict[str, str]:
    """Every stored answer of a several-orders run on this desk, shaped again."""
    prefix = "" if folder.name == "desk-v1" else f"{folder.name.removeprefix('desk-')}-"
    out = {}
    for run in sorted((ROOT / "runs").glob(f"{prefix}*-dev-*")):
        if not run.is_dir() or (prefix == "" and run.name.startswith("v")) or run.name.endswith("-p1"):
            continue
        for path in sorted(run.glob("dev-*.json")):
            rec = json.loads(path.read_text(encoding="utf-8"))
            r, u = rec["reading"], rec["reading"].get("usage") or {}
            if not r.get("raw"):
                continue
            mail, _ = parse_mime((folder / "mails" / "dev" / f"{rec['mail_id']}.eml").read_bytes())
            q = r["request"]
            raw = RawAnswer(content=r["raw"], reasoning=None, finish_reason=u.get("finish_reason"),
                            usage={k: u.get(k) or 0 for k in USAGE}, latency_ms=u.get("latency_ms", 0),
                            attempts=u.get("attempts", 1), model=q.get("model", ""))
            req = Request(messages=[], cache_key=q["cache_key"], prompt_version=q["prompt_version"],
                          history_format=q["history_format"], block_chars=q["block_chars"], history_rows=q["history_rows"])
            out[f"{run.name}/{path.stem}"] = digest(shape(profile, desk, mail, raw, req, effort=rec.get("effort", "low")).model_dump(mode="json"))
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--against")
    args = parser.parse_args()
    profile = load_profile(ROOT / "profiles" / "road-freight.yaml")
    found: dict[str, dict[str, str]] = {"prompts": {}, "shaped": {}}
    for name in DESKS:
        folder = ROOT / "data" / name
        desk = load_desk(profile, folder / "tables")
        found["prompts"] |= prompts(profile, folder, desk)
        found["shaped"] |= shaped(profile, folder, desk)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(found, indent=1, sort_keys=True), encoding="utf-8")
    print(f"{len(found['prompts'])} requests, {len(found['shaped'])} shaped answers")
    if args.against:
        before = json.loads(Path(args.against).read_text(encoding="utf-8"))
        changed = [f"{part}/{k}" for part in found for k in found[part].keys() & before[part].keys() if found[part][k] != before[part][k]]
        print(f"{len(changed)} differ" + (": " + ", ".join(changed[:12]) if changed else ""))
        raise SystemExit(1 if changed else 0)


if __name__ == "__main__":
    main()
