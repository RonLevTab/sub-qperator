"""Generate a synthetic desk benchmark: uv run python -m bench.generate --config v1|v2 [--verify]."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path
from typing import Any

from bench.desk.config import HISTORY_END, V1
from bench.desk.entities import World
from bench.desk.history import simulate_history
from bench.desk.orders import OrderDraw
from bench.desk.world import build_distractors, build_world
from bench.gen.candidate import Candidate
from bench.gen.index import index_desk
from bench.gen.latent import latent_habits, latent_modes
from bench.gen.setups import SETUPS, Setup
from bench.gen.splits import make_split, write_split
from bench.gen.tables import BIG_TOKENS, customer_tokens, write_directory, write_tables
from bench.mailgen.lexicon import load_lexicons
from sub_qperator.engine.limits import CHARS_PER_TOKEN
from sub_qperator.profile import load_profile

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "profiles" / "road-freight.yaml"
CORE_FIRST, DISTRACTOR_FIRST = 400001, 700001
FROZEN = ("tables", "mails/dev", "truth/dev")  # committed and read by running benchmarks: compared, never rewritten
REPLACED = ("mails/test", "truth/test", "latent", "distractors")


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=False) + "\n", encoding="utf-8",
                    newline="\n")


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
             start: date) -> dict[str, Any]:
    files = file_entries(folder)

    def tokens(prefix: str) -> int:
        return sum(v["est_tokens"] for k, v in files.items() if k.startswith(prefix))

    return {"name": name, "seed": seed, "profile": "road-freight",
            "history": {"start": start.isoformat(), "end": HISTORY_END.isoformat()},
            "chars_per_token": CHARS_PER_TOKEN, "crp_multiplier": multiplier, "counts": counts,
            "tokens": {"core_history": files.get("tables/orders.csv", {}).get("est_tokens", 0),
                       "core_tables": tokens("tables/"), "distractors": tokens("distractors/")},
            "files": files}


def history_counts(world: World, history: list[OrderDraw]) -> dict[str, Any]:
    return {"customers": len(world.customers), "ordering_customers": len(world.ordering), "sites": len(world.sites),
            "orders": len(history), "drift_events": len(world.drift), "typos": len(world.typos)}


def write_distractors(stage: Path, keys: list[str], world: World) -> dict[str, int]:
    """The distractor desk, built after the mails so its references never repeat theirs."""
    distract = build_distractors(world)
    d_history = simulate_history(distract, DISTRACTOR_FIRST)
    write_directory(stage / "distractors", keys, distract, d_history)
    return {"distractor_customers": len(distract.customers), "distractor_orders": len(d_history),
            "distractor_sites": len(distract.sites)}


def build(stage: Path, seed: int, name: str, setup: Setup = SETUPS["v1"]) -> dict[str, Any]:
    """Write the whole benchmark into an empty folder."""
    keys = load_profile(PROFILE).keys
    single = setup.config is V1
    world = build_world(seed, setup.config)
    history = simulate_history(world, CORE_FIRST)
    write_tables(stage, keys, world, history)
    desk = index_desk(world, history, load_lexicons())
    if not single:
        desk.big = {code for code, n in customer_tokens(history, keys).items() if n > BIG_TOKENS}
    splits: dict[str, list[Candidate]] = {}
    for plan in setup.splits:
        splits[plan.name] = make_split(desk, plan, keys)
        write_split(stage, plan.name, splits[plan.name], single)
    write_json(stage / "latent" / "test_modes.json", latent_modes(splits, single))
    write_json(stage / "latent" / "habits.json", latent_habits(world, splits))
    counts = history_counts(world, history)
    if setup.distractors:
        counts |= {f"{split}_mails": len(chosen) for split, chosen in splits.items()}
        counts |= write_distractors(stage, keys, world)
    else:
        counts["big_customers"] = len(desk.big)
        for split, chosen in splits.items():
            counts |= {f"{split}_mails": len(chosen), f"{split}_orders": sum(len(c.parts) for c in chosen)}
    write_json(stage / "manifest.json", manifest(stage, name, seed, counts, world.crp_multiplier, setup.config.start))
    return counts


def replaced(setup: Setup) -> tuple[str, ...]:
    return REPLACED if setup.distractors else tuple(p for p in REPLACED if p != "distractors")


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
