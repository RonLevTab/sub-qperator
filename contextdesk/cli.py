"""The command line, on the same services as the app: serve, extract, estimate, sync-tables, import-replays,
export-static, demo-check."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

from contextdesk.app.main import build_services, create_app
from contextdesk.app.replay import import_change_replays, import_replays
from contextdesk.app.services.export import export_static
from contextdesk.app.services.ingest import read_file
from contextdesk.app.shared import logging
from contextdesk.app.shared.config import ROOT, Config
from contextdesk.app.shared.errors import DomainError, Held
from contextdesk.demo_check import demo_check
from contextdesk.engine.client import load_env
from contextdesk.engine.triage import SnapClassifier
from contextdesk.fieldtypes import canonical
from contextdesk.profile import load_profile
from contextdesk.types import Profile, Reading


def serve(args: argparse.Namespace) -> None:
    import uvicorn

    uvicorn.run(create_app(args.data), host=args.host, port=args.port)


def extract(args: argparse.Namespace) -> None:
    services = build_services(Config.from_env(args.data))
    mail, blobs = read_file(args.file.read_bytes(), args.file.name)
    try:
        reading = services.reader.read_mail(mail, blobs, effort=args.effort)
    except Held as exc:
        sys.exit(exc.message)
    show(services.setup.profile().profile, reading)


def show(profile: Profile, reading: Reading) -> None:
    if reading.error:
        print(f"error: {reading.error}")
    print(reading.summary)
    for n, order in enumerate(reading.orders, 1):
        print(f"\n[{n}/{len(reading.orders)}] {order.summary}")
        for field in profile.fields:
            evidence = order.evidence.get(field.key)
            value = canonical(order.values.get(field.key)) or "-"
            source = evidence.source if evidence else "empty"
            basis = (f'"{evidence.quote}"' if evidence.quote else " ".join(evidence.past_orders[:3])) if evidence else ""
            print(f"{field.key:<20} {value:<24} {source:<9} {basis}")
            for flag in evidence.flags if evidence else []:
                print(f"{'':<20} {flag.level}: {flag.code}: {flag.message}")
    usage = reading.usage
    if usage is not None:
        cached = usage.cached_tokens / usage.prompt_tokens if usage.prompt_tokens else 0
        print(f"\n{usage.prompt_tokens:,} prompt tokens ({cached:.0%} cached), {usage.completion_tokens:,} out "
              f"({usage.reasoning_tokens:,} reasoning), {usage.latency_ms / 1000:.1f} s, ${usage.cost_usd} at list price")


def estimate(args: argparse.Namespace) -> None:
    services = build_services(Config.from_env(args.data))
    for table in services.tables.all():
        print(f"{table.name:<14} {table.role:<10} {table.rows:>8,} rows  ~{table.est_tokens:>10,} tokens  {table.file}")
    stats = services.health.desk_stats()
    print(f"One request carries ~{stats.est_tokens:,} tokens before the mail: {stats.rows:,} history rows, "
          f"{stats.recent} approved since the tables were loaded, {stats.corrections} corrections.")
    print(", ".join(f"{part} ~{tokens:,}" for part, tokens in stats.blocks.model_dump().items()))


def sync_tables(args: argparse.Namespace) -> None:
    services = build_services(Config.from_env(args.data))
    names = args.table or services.tables.synced()
    if not names:
        sys.exit("No table of the profile has a database source.")
    failed = False
    for name in names:
        try:
            result = services.tables.sync(name)
        except DomainError as exc:
            print(f"{name}: {exc.message}", file=sys.stderr)
            failed = True
            continue
        print(f"{name:<14} {result.table.rows:>8,} rows  ~{result.table.est_tokens:>10,} tokens  {result.table.file}")
        for problem in result.problems:
            print(f"  {problem}")
    if failed:
        sys.exit(1)


def replays(args: argparse.Namespace) -> None:
    out = args.out or Config.from_env().replays
    report = import_replays(args.run, args.mails, out, SnapClassifier() if args.triage else None)
    print(f"{report.written} readings recorded in {out}; {report.skipped} failed readings skipped, "
          f"{report.missing} mails without a reading, {report.triaged} triaged.")


def change_replays(args: argparse.Namespace) -> None:
    config = Config.from_env()
    profile = load_profile(args.profile or config.root / "profiles" / "road-freight.yaml")
    out = args.out or config.replays
    print(f"{import_change_replays(args.run, profile, out)} answers recorded in {out}.")


def export(args: argparse.Namespace) -> None:
    services = build_services(Config.from_env(args.data))
    index = export_static(services, args.out, process=args.process)
    print(f"Wrote {len(index)} files under {args.out}.")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="contextdesk", description="Order entry that reads the whole desk, on SubQ Savant.")
    sub = p.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("serve", help="run the app")
    cmd.add_argument("--host", default="127.0.0.1")
    cmd.add_argument("--port", type=int, default=8000)
    cmd.add_argument("--data", type=Path)
    cmd = sub.add_parser("extract", help="read one mail and print the order")
    cmd.add_argument("file", type=Path)
    cmd.add_argument("--data", type=Path)
    cmd.add_argument("--effort", choices=["low", "high", "max"])
    cmd = sub.add_parser("estimate", help="the desk's size in rows and tokens")
    cmd.add_argument("--data", type=Path)
    cmd = sub.add_parser("sync-tables", help="copy the tables that have a database source from the desk's database")
    cmd.add_argument("--table", action="append", help="one table by name (repeat for more); default every synced one")
    cmd.add_argument("--data", type=Path)
    cmd = sub.add_parser("import-replays", help="recorded readings from a benchmark run")
    cmd.add_argument("--run", type=Path, required=True)
    cmd.add_argument("--mails", type=Path, required=True)
    cmd.add_argument("--out", type=Path)
    cmd.add_argument("--triage", action="store_true", help="also record a triage per mail (calls SubQ Snap)")
    cmd = sub.add_parser("import-changes", help="recorded What changed answers from a benchmark run")
    cmd.add_argument("--run", type=Path, required=True)
    cmd.add_argument("--profile", type=Path)
    cmd.add_argument("--out", type=Path)
    cmd = sub.add_parser("export-static", help="the read-only demo's data as files")
    cmd.add_argument("--out", type=Path, default=Path("web/public/demo"))
    cmd.add_argument("--data", type=Path)
    cmd.add_argument("--process", action="store_true", help="first take every queued order through the worker")
    cmd = sub.add_parser("demo-check", help="replay the demo's recorded answers with no key: DEMO OK")
    cmd.add_argument("--replays", type=Path)
    cmd.add_argument("--mails", type=Path)
    return p


def check(args: argparse.Namespace) -> None:
    config = Config.from_env()
    if not demo_check(ROOT, args.replays or config.replays, args.mails or ROOT / "data" / "demo" / "mails"):
        sys.exit(1)


COMMANDS: dict[str, Callable[[argparse.Namespace], None]] = {
    "serve": serve, "extract": extract, "estimate": estimate, "sync-tables": sync_tables, "import-replays": replays,
    "import-changes": change_replays, "export-static": export, "demo-check": check,
}


def main(argv: list[str] | None = None) -> None:
    args = parser().parse_args(argv)
    load_env(Path.cwd() / ".env")
    load_env(ROOT / ".env")
    logging.setup()
    COMMANDS[args.command](args)


if __name__ == "__main__":
    main()
