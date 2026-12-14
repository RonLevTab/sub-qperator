"""Each order's truth: the value of every field and where it comes from, the surfaces it shows, what it must not leak."""

from __future__ import annotations

import re
from typing import Any

from bench.desk.lanes import rules
from bench.desk.orders import OrderDraw
from bench.gen.bayes import bayes_modes
from bench.gen.candidate import Part, with_tags
from bench.gen.index import DeskIndex
from bench.gen.latent import lane_record
from bench.gen.render import Rendered
from bench.gen.tags import challenge_tags
from bench.mailgen import surfaces as sf
from bench.mailgen.lexicon import Picker
from bench.truth import FieldTruth
from sub_qperator.fieldtypes import canonical


def ref_basis(rule: str, stated: bool, value: str | None) -> str:
    if rule in ("pickup", "release", "delivery"):
        return "mail" if stated else "none"
    if rule == "empty":
        return "rule"
    return "rule" if value else "none"


def truth_fields(draw: OrderDraw, surf: dict[str, str], identity: str, keys: list[str]) -> dict[str, FieldTruth]:
    k, plan, cust = draw.keyed, draw.plan, draw.customer
    out: dict[str, FieldTruth] = {}

    def put(key: str, value: Any, basis: str, stated: bool) -> None:
        out[key] = FieldTruth(expected=canonical(value), basis=basis, stated=stated,  # type: ignore[arg-type]
                              surface=surf.get(key, "") if key != "customer_code" else identity)

    put("customer_code", cust.code, "directory" if identity else "habit", bool(identity))
    put("invoice_party_code", k["invoice_party_code"], "rule", False)
    put("customer_reference", k["customer_reference"], "mail" if plan.customer_reference else "none",
        plan.customer_reference)
    put("office_code", k["office_code"], "habit", False)
    put("department_code", k["department_code"], "rule", False)
    for key, flag in (("load_indicator", plan.load_indicator), ("equipment_type", plan.equipment),
                      ("package_type", plan.package), ("package_count", plan.package),
                      ("gross_weight_kg", plan.weight), ("loading_meters", plan.loading_meters)):
        put(key, k[key], "mail" if flag else "habit", flag)
    for key, flag in (("load_site_code", plan.load_site), ("unload_site_code", plan.unload_site)):
        put(key, k[key], "directory" if flag else "habit", flag)
    for key, flag in (("load_date", plan.load_date), ("unload_date", plan.unload_date)):
        put(key, k[key] if flag else None, "mail" if flag else "none", flag)
    for key, flag in (("load_time", plan.load_time), ("unload_time", plan.unload_time)):
        put(key, k[key], "mail" if flag else "habit" if k[key] is not None else "none", flag)
    load_rule, unload_rule = rules(cust, draw.lane)
    put("load_reference", k["load_reference"], ref_basis(load_rule, plan.load_reference, k["load_reference"]),
        plan.load_reference)
    put("unload_reference", k["unload_reference"],
        ref_basis(unload_rule, plan.unload_reference, k["unload_reference"]), plan.unload_reference)
    put("goods_description", k["goods_description"], "mail" if plan.goods == "exact" else "habit", plan.goods == "exact")
    put("product_group", k["product_group"], "habit", False)
    return {key: out[key] for key in keys}


def check_surfaces(fields: dict[str, FieldTruth], text: str, where: str) -> None:
    """Every stated value must appear in the mail exactly as its surface says."""
    for key, ft in fields.items():
        if ft.stated and ft.surface not in text:
            raise AssertionError(f"{where}: {key} surface {ft.surface!r} is not in the mail")


def leaks(fields: dict[str, FieldTruth], text: str, modes: dict[str, Any]) -> list[str]:
    """Unstated distinctive values the mail must not print: a derived reference, a non-standard weight."""
    found = []
    stated_ref = fields["customer_reference"].expected if fields["customer_reference"].stated else None
    for key in ("load_reference", "unload_reference"):
        value = fields[key].expected
        if value and not fields[key].stated and value != stated_ref and value in text:
            found.append(key)
    w = fields["gross_weight_kg"]
    if not w.stated and w.expected != modes["gross_weight_kg"]["habit_mode"]:
        kg = int(w.expected)
        forms = {str(kg), f"{kg:,}", f"{kg:,}".replace(",", "."), f"{kg:,}".replace(",", " "),
                 f"{kg:,}".replace(",", sf.NNBSP)}
        if any(re.search(rf"(?<![\d.,]){re.escape(f)}(?![\d])", text) for f in forms if kg >= 1000):
            found.append("gross_weight_kg")
    return found


def make_part(desk: DeskIndex, draw: OrderDraw, fields: dict[str, FieldTruth], text: str, r: Rendered,
              is_new: bool, detail: dict[str, Any], decoys: list[str], pick: Picker, extra: set[str]) -> Part | None:
    """The order's record: its Bayes modes and challenge tags; None when the mail leaks an unstated value."""
    modes = bayes_modes(desk, draw, fields)
    if leaks(fields, text, modes):
        return None
    tags = challenge_tags(desk, draw, fields, text, r, is_new, detail, decoys, pick, modes)
    big = {"big_customer"} if draw.customer.code in desk.big else set()
    new = lane_record(draw.customer, draw.lane, draw.day) if is_new else None
    return Part(draw.customer.code, draw.lane.codes_at(draw.day), fields, with_tags(tags, extra | big), detail, modes,
                new)
