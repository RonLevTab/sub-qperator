"""Do the code checks catch what Savant could get wrong? Plant one defect at a time into real answers and count.

Each defect goes into one field of one stored answer (a run's raw JSON), and the field is checked again with the
same checks the app runs (engine/checks.py through shape_field). A defect is caught when its check raises a flag
the untouched answer did not. The last kind, a wrong value the customer's own past orders carry, is one no code
can tell from the right one: that is what the person at review is for. No model call.

    uv run python -m bench.planted --run v2-full_focus-test-csv-low-r1-p6 --data data/desk-v2
"""

from __future__ import annotations

import argparse
import json
import random
from collections.abc import Callable, Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

from bench.run import ROOT, load_mails
from sub_qperator.desk import directory_keys, load_desk
from sub_qperator.engine.checks import Basis
from sub_qperator.engine.schema import answer_model
from sub_qperator.engine.shape import shape_field
from sub_qperator.fieldtypes import Unreadable, parse
from sub_qperator.profile import load_profile
from sub_qperator.types import Desk, FieldAnswer, FieldDef, Profile

FAKE_QUOTE = "please load on Thursday at 06:00 sharp, ref 7Q-PLANTED"
Planter = Callable[[FieldDef, FieldAnswer, "Context"], FieldAnswer | None]


class Context:
    """What a planter may draw on: the desk, its codes, and a seeded random source."""

    def __init__(self, profile: Profile, desk: Desk, seed: int = 7) -> None:
        self.profile, self.desk, self.rng = profile, desk, random.Random(seed)
        self.codes = directory_keys(profile, desk)
        table = profile.history
        self.orders = {str(r.get(table.key)): r for r in desk.history} if table else {}
        self.customer = table.customer if table else ""
        self.key = table.key if table else ""


def _typed(field: FieldDef, raw: str, basis: Basis) -> Any:
    try:
        return parse(field, raw, ref=basis.mail_date).value
    except Unreadable:
        return None


def fake_quote(f: FieldDef, a: FieldAnswer, ctx: Context) -> FieldAnswer | None:
    return a.model_copy(update={"quote": FAKE_QUOTE}) if a.source == "mail" and a.quote.strip() else None


def changed_value_same_quote(f: FieldDef, a: FieldAnswer, ctx: Context) -> FieldAnswer | None:
    if a.source != "mail" or not a.quote.strip() or f.type not in ("date", "integer", "weight", "decimal"):
        return None
    if f.type == "date":
        try:
            day = parse(f, a.value).value
        except Unreadable:
            return None
        return a.model_copy(update={"value": (day + timedelta(days=3)).isoformat()})
    try:
        number = float(a.value.replace(",", "."))
    except ValueError:
        return None
    bumped = round(number * 1.37 + 1) if f.type != "decimal" else round(number * 0.5, 1)
    return a.model_copy(update={"value": str(bumped)})


def unknown_code(f: FieldDef, a: FieldAnswer, ctx: Context) -> FieldAnswer | None:
    return a.model_copy(update={"value": "ZZPLANT999"}) if f.type == "code" and a.value.strip() else None


def code_from_another_directory(f: FieldDef, a: FieldAnswer, ctx: Context) -> FieldAnswer | None:
    if f.type != "code" or not a.value.strip():
        return None
    others = [c for name, keys in ctx.codes.items() if name != f.table for c in keys.values()
              if c.casefold() not in ctx.codes.get(f.table or "", {})]
    return a.model_copy(update={"value": ctx.rng.choice(others)}) if others else None


def uncited(f: FieldDef, a: FieldAnswer, ctx: Context) -> FieldAnswer | None:
    return a.model_copy(update={"past_orders": []}) if a.source == "history" and a.value.strip() else None


def invented_order(f: FieldDef, a: FieldAnswer, ctx: Context) -> FieldAnswer | None:
    if a.source != "history" or not a.value.strip():
        return None
    return a.model_copy(update={"past_orders": ["99999999"]})


def value_no_cited_order_carries(f: FieldDef, a: FieldAnswer, ctx: Context) -> FieldAnswer | None:
    if a.source != "history" or not a.value.strip() or f.type not in ("code", "enum", "text") or not a.past_orders:
        return None
    cited = {str(ctx.orders[o].get(f.key)).casefold() for o in a.past_orders if o in ctx.orders}
    pool = sorted({str(r.get(f.key)) for r in ctx.desk.history if r.get(f.key)} - {""})
    pool = [v for v in pool if v.casefold() not in cited and v.casefold() != a.value.casefold()]
    return a.model_copy(update={"value": ctx.rng.choice(pool)}) if pool else None


def date_from_history(f: FieldDef, a: FieldAnswer, ctx: Context) -> FieldAnswer | None:
    if f.type != "date" or not f.mail_only or not a.value.strip():
        return None
    some = ctx.rng.choice(list(ctx.orders))
    return a.model_copy(update={"source": "history", "quote": "", "past_orders": [some]})


def value_without_source(f: FieldDef, a: FieldAnswer, ctx: Context) -> FieldAnswer | None:
    return a.model_copy(update={"source": "empty"}) if a.value.strip() else None


def unreadable(f: FieldDef, a: FieldAnswer, ctx: Context) -> FieldAnswer | None:
    text = {"date": "sometime next week", "time": "early-ish", "enum": "WHATEVER FITS",
            "integer": "a few", "weight": "heavy", "decimal": "full truck"}.get(f.type)
    return a.model_copy(update={"value": text}) if text and a.value.strip() else None


def plausible_habit(f: FieldDef, a: FieldAnswer, ctx: Context) -> FieldAnswer | None:
    """Another value from the same customer's own past orders, citing an order that carries it."""
    if a.source != "history" or not a.value.strip() or f.type not in ("code", "enum", "text") or not a.past_orders:
        return None
    first = ctx.orders.get(a.past_orders[0])
    if first is None:
        return None
    mine = [r for r in ctx.desk.history if r.get(ctx.customer) == first.get(ctx.customer)
            and r.get(f.key) and str(r.get(f.key)).casefold() != a.value.casefold()]
    if not mine:
        return None
    row = ctx.rng.choice(mine)
    return a.model_copy(update={"value": str(row.get(f.key)), "past_orders": [str(row.get(ctx.key))]})


DEFECTS: dict[str, tuple[Planter, set[str]]] = {
    "a quote the mail does not hold": (fake_quote, {"quote_not_found"}),
    "a value changed, its quote kept": (changed_value_same_quote, {"quote_disagrees"}),
    "a code no directory holds": (unknown_code, {"unknown_code"}),
    "a code from another directory": (code_from_another_directory, {"unknown_code"}),
    "a habit with no past order cited": (uncited, {"no_evidence"}),
    "a past order that does not exist": (invented_order, {"unknown_order"}),
    "a value none of its cited orders carries": (value_no_cited_order_carries, {"orders_disagree"}),
    "a date taken from the history": (date_from_history, {"mail_only_from_history"}),
    "a value with no source": (value_without_source, {"no_source"}),
    "text that is not of the field's type": (unreadable, {"bad_format", "not_allowed"}),
    "a plausible habit of the same customer": (plausible_habit, set()),
}


def answers(run: str, data: Path, profile: Profile) -> Iterator[tuple[Any, Any]]:
    """Each stored answer's orders with the mail they were read from; PDF mails are left out (their quotes are in a file)."""
    split = "test" if "-test-" in run else "dev"
    mails = {m.id: m for m, _ in load_mails(data, split, None, None)}
    model = answer_model(profile)
    for path in sorted((ROOT / "runs" / run).glob("*.json")):
        raw = (json.loads(path.read_text(encoding="utf-8")).get("reading") or {}).get("raw")
        mail = mails.get(path.stem)
        if not raw or mail is None or any(a.to_model and not a.text for a in mail.attachments):
            continue
        try:
            answer = model.model_validate_json(raw)
        except ValueError:
            continue
        for order in answer.orders:
            yield mail, order


def plant(run: str, data: Path) -> dict[str, Any]:
    profile = load_profile(ROOT / "profiles" / "road-freight.yaml")
    desk = load_desk(profile, data / "tables")
    ctx = Context(profile, desk)
    tally = {name: {"planted": 0, "caught": 0, "flagged": 0, "expected": sorted(codes)} for name, (_, codes) in DEFECTS.items()}
    orders = 0
    for mail, order in answers(run, data, profile):
        orders += 1
        values = {f.key: getattr(order, f.key).value for f in profile.fields}
        basis = Basis(mail_text=mail.text(), mail_date=mail.received_at.date(), codes=ctx.codes, orders=ctx.orders,
                      own_ref_key=next((f.key for f in profile.fields if f.role == "customer_reference"), None),
                      order=values)
        for f in profile.fields:
            original = getattr(order, f.key)
            before = {fl.code for fl in shape_field(f, original, basis)[1].flags}
            for name, (planter, codes) in DEFECTS.items():
                planted = planter(f, original, ctx)
                if planted is None:
                    continue
                after = {fl.code for fl in shape_field(f, planted, basis)[1].flags} - before
                t = tally[name]
                t["planted"] += 1
                t["caught"] += bool(after & codes)
                t["flagged"] += bool(after)
    result = {"run": run, "orders": orders, "defects": tally}
    (ROOT / "results" / f"planted-{run}.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    for name, t in tally.items():
        print(f"{name}: planted {t['planted']}, caught {t['caught']}, any new flag {t['flagged']}")
    return result


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True)
    p.add_argument("--data", default="data/desk-v2")
    a = p.parse_args(argv)
    plant(a.run, ROOT / a.data)


if __name__ == "__main__":
    main()
