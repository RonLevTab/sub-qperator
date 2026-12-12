"""Build the core desk, and the distractor desk that shares its names, domains and sites."""

from __future__ import annotations

import random

from bench.desk.catalog import CITY_BY_CODE
from bench.desk.config import DESK_DOMAIN, V1, Config
from bench.desk.customers import create_customers, equip, link_groups, mark_key_accounts, rename_stem, set_domain
from bench.desk.drift import plan_drift
from bench.desk.entities import World
from bench.desk.lanes import calibrate_crp, lane_alpha
from bench.desk.sites import add_directory_noise, build_consignees, build_operators
from bench.desk.text import fold, person, rng_for


def build_colleagues(world: World, rng: random.Random) -> None:
    for lang, city in (("nl", "ANR"), ("nl", "ANR"), ("en", "ANR"), ("nl", "GNK"), ("fr", "GNT"), ("nl", "GNT")):
        world.colleagues.append(person(rng, "fr" if lang == "fr" else "nl", DESK_DOMAIN, CITY_BY_CODE[city], lang))


def set_alphas(world: World) -> None:
    for c in world.ordering:
        c.alpha = lane_alpha(c.volume, world.crp_multiplier, world.config.crp_power)


def build_world(seed: int, config: Config = V1) -> World:
    world = World(seed=seed, stream="core", config=config)
    rng = rng_for(seed, "core", "world")
    taken: set[str] = set()
    codes: set[str] = set()
    build_colleagues(world, rng)
    build_operators(world, rng, taken, config.operators)
    build_consignees(world, rng, taken, config.consignees)
    create_customers(world, rng, taken, codes)
    for cust in rng.sample([c for c in world.ordering if c.tier == "tail" and c.group in ("RETAIL", "AUTOMOTIVE")], k=3):
        cust.ltl = True
    link_groups(world, rng, codes)
    warehouses = [s for s in world.sites if s.kind == "warehouse"]
    for cust in world.ordering:
        equip(world, cust, warehouses)
    mark_key_accounts(world, rng)
    plan_drift(world, rng_for(seed, "core", "drift"))
    add_directory_noise(world, rng_for(seed, "core", "noise"), prehistory=config.noise[0], spellings=config.noise[1])
    world.crp_multiplier = calibrate_crp(world, target=config.crp_target)
    set_alphas(world)
    return world


def borrow_from_core(world: World, core: World, rng: random.Random, codes: set[str]) -> None:
    """A fifth take a core customer's name stem, a tenth its mail domain, and four in ten may use its sites."""
    ordering, core_ordering = world.ordering, core.ordering
    shuffled = rng.sample(ordering, k=len(ordering))
    n = len(shuffled)
    for cust in shuffled[: n // 5]:
        donor = rng.choice(core_ordering)
        rename_stem(world, cust, donor.stem, codes, rng)
    for cust in shuffled[n // 5: n // 5 + n // 10]:
        set_domain(cust, rng.choice(core_ordering).email_domain)
    for cust in rng.sample(ordering, k=round(0.4 * n)):
        cust.uses_shared = True


def build_distractors(core: World) -> World:
    """200 more customers from their own seed stream; they share stems, domains and sites with the core."""
    world = World(seed=core.seed, stream="distractor", seq_start=501, uid_start=100_000)
    world.used_refs = set(core.used_refs)
    world.names = set(core.names)
    world.shared_sites = [s for s in core.sites if s.kind in ("warehouse", "consignee")]
    rng = rng_for(core.seed, "distractor", "world")
    taken = {fold(c.stem).lower() for c in core.customers}
    taken |= {fold(s.name.split()[0]).lower() for s in core.sites}
    codes = {c.code for c in core.customers}
    build_operators(world, rng, taken, 12)
    build_consignees(world, rng, taken, 0.8)
    create_customers(world, rng, taken, codes)
    borrow_from_core(world, core, rng, codes)
    own_wh = [s for s in world.sites if s.kind == "warehouse"]
    core_wh = [s for s in world.shared_sites if s.kind == "warehouse" and s.twin_of is None and s.active]
    for cust in world.ordering:
        cust.invoice_code = cust.code
        equip(world, cust, core_wh + own_wh if cust.uses_shared else own_wh)
    world.crp_multiplier = core.crp_multiplier
    set_alphas(world)
    return world
