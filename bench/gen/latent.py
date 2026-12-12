"""The latent record: each customer's habits, the drift, the sites, the lanes the mails open, the Bayes modes."""

from __future__ import annotations

from datetime import date
from typing import Any

from bench.desk.config import HISTORY_END
from bench.desk.entities import Component, Customer, CustomerGoods, Lane, Site, World
from bench.gen.candidate import Candidate


def component_record(c: Component) -> dict[str, Any]:
    return {"goods": c.goods, "template": c.template, "variant": c.variant, "ratio": c.ratio, "delta": c.delta}


def lane_record(cust: Customer, lane: Lane, day: date) -> dict[str, Any]:
    load, unload = lane.codes_at(day)
    out = {"customer": cust.code, "load": load, "unload": unload, "created": lane.created.isoformat(),
           "count": lane.count, "last": lane.last.isoformat() if lane.last else "", "kind": lane.habit.kind,
           "components": [component_record(c) for c in lane.habit.components],
           "weights": [round(w, 4) for w in lane.habit.weights]}
    if lane.load_rule:
        out |= {"load_rule": lane.load_rule, "unload_rule": lane.unload_rule}
    return out


def goods_record(g: CustomerGoods) -> dict[str, Any]:
    return {"name": g.spec.name, "group": g.spec.group, "family": g.spec.family, "template": g.template,
            "templates": [t._asdict() for t in g.templates],
            "rename": [g.rename[0].isoformat(), g.rename[1]] if g.rename else [],
            "switch": [g.switch[0].isoformat(), g.switch[1], g.switch[2]] if g.switch else [],
            "reweigh": [g.reweigh[0].isoformat(), g.reweigh[1]] if g.reweigh else []}


def customer_record(c: Customer) -> dict[str, Any]:
    return {
        "tier": c.tier, "volume": c.volume, "start": c.start.isoformat(), "end": c.end.isoformat(),
        "country": c.country, "lang": c.lang, "office": c.office, "invoice": c.invoice_code,
        "key_account": c.key_account, "key_account_from": c.ka_from.isoformat() if c.ka_from else "",
        "ref_formats": c.ref_formats,
        "ref_switch": [c.ref_switch[0].isoformat(), c.ref_switch[1]] if c.ref_switch else [],
        "load_rule": c.load_rule, "unload_rule": c.unload_rule, "abbr": c.abbr, "pickup_format": c.pickup_format,
        "release_format": c.release_format, "delivery_format": c.delivery_format, "ltl": c.ltl,
        "alpha": round(c.alpha, 4),
        "goods": [goods_record(g) for g in c.goods],
        "goods_weights": [round(w, 4) for w in c.goods_weights],
        "lanes": [lane_record(c, lane, HISTORY_END) | {"index": lane.index, "load_first_code": lane.load.code,
                                                       "unload_first_code": lane.unload.code}
                  for lane in c.lanes],
    }


def site_record(s: Site) -> dict[str, Any]:
    return {"kind": s.kind, "owner": s.owner or "", "load_hour": s.load_hour.strftime("%H:%M") if s.load_hour else "",
            "unload_hour": s.unload_hour.strftime("%H:%M") if s.unload_hour else "",
            "successor": s.successor.code if s.successor else "",
            "migrated_on": s.migrated_on.isoformat() if s.migrated_on else "", "twin_of": s.twin_of or "",
            "alias": s.alias or ""}


def latent_habits(world: World, splits: dict[str, list[Candidate]]) -> dict[str, Any]:
    drift = [{"customer": e.customer, "kind": e.kind, "field": e.field, "day": e.day.isoformat(), "old": e.old,
              "new": e.new, "goods": e.goods} for e in world.drift]
    new_lanes = {(c.mail_id if len(c.parts) == 1 else f"{c.mail_id}#{i}"): p.new_lane for split in splits.values()
                 for c in split for i, p in enumerate(c.parts) if p.new_lane}
    return {"seed": world.seed, "crp_multiplier": world.crp_multiplier,
            "customers": {c.code: customer_record(c) for c in world.ordering}, "drift": drift,
            "sites": {s.code: site_record(s) for s in sorted(world.sites, key=lambda s: s.code)},
            "typos": world.typos, "new_lanes": new_lanes}


def latent_modes(splits: dict[str, list[Candidate]], single: bool) -> dict[str, Any]:
    """Each mail's Bayes modes; desk v1, frozen with one order per mail, keeps its flat shape."""
    if single:
        return {c.mail_id: {"split": c.split, "customer": c.parts[0].customer, "fields": c.parts[0].modes}
                for split in splits.values() for c in split}
    return {c.mail_id: {"split": c.split, "orders": [{"customer": p.customer, "fields": p.modes} for p in c.parts]}
            for split in splits.values() for c in split}
