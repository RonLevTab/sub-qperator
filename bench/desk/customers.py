"""Customers: who they are, their group links, goods, sites, reference rules, markets and order dates."""

from __future__ import annotations

import random
from datetime import timedelta

from bench.desk.calendar import season, working_days
from bench.desk.catalog import (
    CITIES,
    COUNTRY_LANG,
    CREF_FORMATS,
    DELIVERY_FORMATS,
    DESCRIPTORS,
    GOODS,
    GROUP_ABBR,
    LEGAL_FORMS,
    LTL_TEMPLATES,
    PICKUP_FORMATS,
    PLANT_WORDS,
    RELEASE_FORMATS,
    WRITES,
)
from bench.desk.config import V1, Config
from bench.desk.entities import Customer, CustomerGoods, Site, World
from bench.desk.sites import new_site, pick_city
from bench.desk.text import (
    choose,
    coin_stem,
    fold,
    person,
    phone_number,
    rng_for,
    slug,
    street_address,
    street_lang,
    unique_code,
    vat_number,
)

VOLUMES = {"core": {"key": (380, 680), "regular": (75, 150), "tail": (5, 30)},
           "distractor": {"key": (350, 650), "regular": (80, 180), "tail": (5, 40)},
           "v2": {"giant": (1250, 1700), "key": (240, 440), "regular": (100, 250), "tail": (5, 50)}}
GROUP_WEIGHTS = {"CHEMICALS": 0.22, "FOOD": 0.2, "PAPER/PACK": 0.1, "STEEL": 0.1, "CONSTRUCT": 0.12, "RETAIL": 0.1,
                 "AGRI": 0.08, "AUTOMOTIVE": 0.08}
KEY_GROUPS = ("CHEMICALS", "FOOD", "STEEL", "CHEMICALS", "AUTOMOTIVE", "PAPER/PACK", "CONSTRUCT", "FOOD", "RETAIL",
              "AGRI")
FOREIGN_MARKETS = {"DE": 0.25, "FR": 0.24, "NL": 0.2, "IT": 0.12, "ES": 0.06, "PL": 0.06, "GB": 0.05, "LU": 0.02}


def tier_plan(stream: str, config: Config = V1) -> list[tuple[str, str, str]]:
    """(tier, country, home language) per customer, chosen so the mail languages land near the target mix."""
    giant: list[str] = []
    if config.name == "v2":
        giant = ["BE:nl", "DE", "BE:fr"]
        key = ["NL", "DE", "FR", "IT", "BE:nl", "GB", "DE"]
        regular = ["BE:nl"] * 6 + ["BE:fr"] * 3 + ["NL"] * 4 + ["DE"] * 6 + ["FR"] * 4 + ["IT"] * 4 + ["PL", "ES", "GB"]
        tail = (["BE:nl"] * 55 + ["BE:fr"] * 22 + ["NL"] * 38 + ["DE"] * 45 + ["FR"] * 34 + ["IT"] * 30 + ["PL"] * 14
                + ["ES"] * 12 + ["GB"] * 10)
    elif stream == "core":
        key = ["BE:nl", "BE:nl", "BE:fr", "DE", "DE", "DE", "NL", "FR", "IT", "GB"]
        regular = (["BE:nl"] * 7 + ["BE:fr"] * 4 + ["NL"] * 4 + ["DE"] * 9 + ["FR"] * 5 + ["IT"] * 6 + ["PL"] * 2
                   + ["ES"] * 2 + ["GB"])
        tail = (["BE:nl"] * 15 + ["BE:fr"] * 6 + ["NL"] * 10 + ["DE"] * 12 + ["FR"] * 9 + ["IT"] * 8 + ["PL"] * 4
                + ["ES"] * 3 + ["GB"] * 3)
    else:
        key = ["BE:nl", "BE:nl", "BE:fr", "DE", "DE", "NL", "NL", "FR", "IT", "IT"]
        regular = (["BE:nl"] * 12 + ["BE:fr"] * 6 + ["NL"] * 9 + ["DE"] * 12 + ["FR"] * 8 + ["IT"] * 7 + ["PL"] * 2
                   + ["ES"] * 2 + ["GB"] * 2)
        tail = (["BE:nl"] * 28 + ["BE:fr"] * 12 + ["NL"] * 20 + ["DE"] * 25 + ["FR"] * 18 + ["IT"] * 15 + ["PL"] * 5
                + ["ES"] * 4 + ["GB"] * 3)
    out = []
    for tier, items in (("giant", giant), ("key", key), ("regular", regular), ("tail", tail)):
        for item in items:
            country, _, lang = item.partition(":")
            out.append((tier, country, lang or COUNTRY_LANG[country]))
    return out


def make_customer(world: World, rng: random.Random, taken: set[str], codes: set[str], tier: str, country: str,
                  home: str, group: str) -> Customer:
    pool = [c for c in CITIES if c.country == country and (country != "BE" or c.lang == home)]
    city = choose(rng, pool, [c.weight for c in pool])
    stem = coin_stem(rng, home, taken)
    descriptor = rng.choice(DESCRIPTORS[group][home if home in DESCRIPTORS[group] else "en"])
    short = f"{stem} {descriptor}"
    writes = "en" if WRITES[home] == "en" or rng.random() < 0.25 else WRITES[home]
    domain = f"{slug(stem)}.example" if rng.random() < 0.4 else f"{slug(stem)}-{slug(descriptor)}.example"
    cust = Customer(code=unique_code(fold(stem).upper()[:5] + GROUP_ABBR[group] + city.code, codes),
                    name=f"{short} {rng.choice(LEGAL_FORMS[country])}", short=short, stem=stem,
                    abbr=fold(stem).upper()[:3], country=country, city=city,
                    street=street_address(rng, street_lang(city)), postcode=rng.choice(city.postcodes), lang=writes,
                    email_domain=domain, tier=tier, group=group, office=city.office, start=world.config.start)
    world.names.add(cust.name)
    cust.vat, cust.phone = vat_number(rng, country), phone_number(rng, city)
    n_contacts = rng.randint(5, 8) if tier == "giant" else {"key": rng.randint(3, 5), "regular": rng.randint(2, 3),
                                                              "tail": rng.randint(1, 2)}[tier]
    while len(cust.contacts) < n_contacts:
        contact = person(rng, home, domain, city, writes)
        if contact.email not in {c.email for c in cust.contacts}:
            cust.contacts.append(contact)
    return cust


def create_customers(world: World, rng: random.Random, taken: set[str], codes: set[str]) -> None:
    key_groups = list(KEY_GROUPS)
    rng.shuffle(key_groups)
    for i, (tier, country, home) in enumerate(tier_plan(world.stream, world.config)):
        group = key_groups[i % len(key_groups)] if tier in ("key", "giant") else choose(
            rng, list(GROUP_WEIGHTS), list(GROUP_WEIGHTS.values()))
        world.customers.append(make_customer(world, rng, taken, codes, tier, country, home, group))


def set_domain(cust: Customer, domain: str) -> None:
    cust.email_domain, cust.shared_domain = domain, True
    for contact in cust.contacts:
        contact.email = f"{contact.email.split('@')[0]}@{domain}"


def rename_stem(world: World, cust: Customer, stem: str, codes: set[str], rng: random.Random) -> bool:
    """Give a customer another company's name stem, keeping names unique."""
    legal = cust.name[len(cust.short) + 1:]
    options = [d for d in DESCRIPTORS[cust.group]["en"] + DESCRIPTORS[cust.group]["nl"] + DESCRIPTORS[cust.group]["de"]
               if f"{stem} {d} {legal}" not in world.names]
    if not options:
        return False
    descriptor = rng.choice(sorted(set(options)))
    world.names.discard(cust.name)
    codes.discard(cust.code)
    cust.stem, cust.short = stem, f"{stem} {descriptor}"
    cust.name, cust.abbr = f"{cust.short} {legal}", fold(stem).upper()[:3]
    world.names.add(cust.name)
    cust.code = unique_code(fold(stem).upper()[:5] + GROUP_ABBR[cust.group] + cust.city.code, codes)
    cust.email_domain = f"{slug(stem)}-{slug(descriptor)}.example"
    for contact in cust.contacts:
        contact.email = f"{contact.email.split('@')[0]}@{cust.email_domain}"
    return True


def make_head_office(world: World, rng: random.Random, codes: set[str], members: list[Customer]) -> Customer:
    country = members[0].country
    city = pick_city(rng, country)
    lang = street_lang(city)
    stem = members[0].stem
    word = {"BE": "Group", "NL": "Holding", "DE": "Holding", "FR": "Groupe", "IT": "Holding"}.get(country, "Group")
    short = f"{stem} {word}"
    head = Customer(code=unique_code(fold(stem).upper()[:5] + "HQ" + city.code, codes),
                    name=f"{short} {rng.choice(LEGAL_FORMS[country])}", short=short, stem=stem,
                    abbr=fold(stem).upper()[:3], country=country, city=city, street=street_address(rng, lang),
                    postcode=rng.choice(city.postcodes), lang=WRITES[lang], email_domain=f"{slug(stem)}-hq.example",
                    tier="head", group=members[0].group, office=city.office, start=world.config.start)
    head.invoice_code, head.vat = head.code, vat_number(rng, country)
    world.names.add(head.name)
    world.customers.append(head)
    for m in members:
        m.invoice_code = head.code
    return head


def link_groups(world: World, rng: random.Random, codes: set[str]) -> None:
    """Six pairs of group companies write from one domain; twelve customers are invoiced to a head office."""
    for c in world.ordering:
        c.invoice_code = c.code
    free = [c for c in world.ordering if c.tier in ("regular", "tail") and not c.ltl]
    rng.shuffle(free)
    pairs: list[tuple[Customer, Customer]] = []
    while len(pairs) < world.config.pairs:
        a = free.pop()
        b = next((x for x in free if x.group == a.group and x.country == a.country), None) or free[-1]
        free.remove(b)
        if not rename_stem(world, b, a.stem, codes, rng):
            continue
        if world.config.name != "v1":  # v1 is frozen with the old code here
            b.invoice_code = b.code
        domain = f"{slug(a.stem)}-group.example"
        set_domain(a, domain)
        set_domain(b, domain)
        pairs.append((a, b))
    for a, b in pairs[:3]:
        make_head_office(world, rng, codes, [a, b])
    german = [c for c in free if c.country == "DE"][:2]
    if len(german) == 2:
        make_head_office(world, rng, codes, german)
        free = [c for c in free if c not in german]
    for head in [c for c in world.ordering if c.tier == "key"][:2]:
        subs = [c for c in free if c.group == head.group][:2] or free[:2]
        for c in subs:
            c.invoice_code = head.code
            free.remove(c)


def give_goods(cust: Customer, rng: random.Random) -> None:
    n = rng.randint(4, 6) if cust.tier == "giant" else {"key": rng.randint(2, 3), "regular": rng.randint(1, 3),
                                                         "tail": rng.randint(1, 2)}[cust.tier]
    specs = rng.sample(GOODS[cust.group], k=min(n, len(GOODS[cust.group])))
    for spec in specs:
        templates = LTL_TEMPLATES if cust.ltl else spec.templates
        template = 0 if rng.random() < 0.6 else rng.randrange(len(templates))
        cust.goods.append(CustomerGoods(spec, templates, template))
    raw = [1.0] + [rng.uniform(0.15, 0.5) for _ in specs[1:]]
    cust.goods_weights = [w / sum(raw) for w in raw]


def give_sites(world: World, cust: Customer, rng: random.Random, warehouses: list[Site]) -> None:
    n_plants = rng.randint(4, 7) if cust.tier == "giant" else {"key": rng.randint(2, 4), "regular": rng.randint(1, 2),
                                                                "tail": 1 + (rng.random() < 0.2)}[cust.tier]
    lang = street_lang(cust.city)
    cities = [cust.city] + [cust.city if rng.random() < 0.25 else pick_city(rng, cust.country)
                            for _ in range(n_plants - 1)]
    for i, city in enumerate(cities):
        label = ""
        if i > 0 or cities.count(city) > 1 or rng.random() < 0.3:
            label = rng.choice(PLANT_WORDS[lang]).format(n=i + 1, city=city.name)
            if any(p.name == f"{cust.short} {label}" for p in cust.plants):
                label = f"{label} {i + 1}"
        site = new_site(world, city, f"{cust.short} {label}".strip(), "plant", rng,
                        street=cust.street if i == 0 else None, postcode=cust.postcode if i == 0 else None)
        site.owner, site.alias, site.vat = cust.code, label or None, cust.vat
        cust.plants.append(site)
    pool_be = [w for w in warehouses if w.country == "BE"]
    pool_home = [w for w in warehouses if w.country == cust.country] or pool_be
    n_warehouses = rng.randint(3, 6) if cust.tier == "giant" else {"key": rng.randint(2, 3), "regular": rng.randint(0, 2),
                                                                    "tail": rng.randint(0, 1)}[cust.tier]
    for _ in range(n_warehouses):
        pool = pool_be if cust.country != "BE" and rng.random() < 0.6 else pool_home
        site = choose(rng, pool, [s.popularity + 0.3 for s in pool])
        if site not in cust.warehouses:
            cust.warehouses.append(site)


def give_rules(cust: Customer, rng: random.Random) -> None:
    formats = rng.sample(CREF_FORMATS, k=2)
    cust.ref_formats = formats if rng.random() < 0.3 else formats[:1]
    cust.load_rule = choose(rng, ["same", "pickup", "prefixed", "empty", "release"], [0.40, 0.25, 0.15, 0.10, 0.10])
    cust.unload_rule = choose(rng, ["empty", "delivery", "same"], [0.5, 0.3, 0.2])
    cust.pickup_format = rng.choice(PICKUP_FORMATS)
    cust.release_format = rng.choice(RELEASE_FORMATS)
    cust.delivery_format = rng.choice(DELIVERY_FORMATS)


def give_markets(cust: Customer, rng: random.Random) -> None:
    markets = {k: v * rng.uniform(0.4, 1.6) for k, v in FOREIGN_MARKETS.items() if k != cust.country}
    if cust.country != "BE":
        markets["BE"] = 1.2 * rng.uniform(0.8, 1.2)
    total = sum(markets.values())
    cust.markets = {k: v / total for k, v in markets.items()}
    base = {"EXP": 0.55, "DOM": 0.2, "IMP": 0.2, "XTR": 0.05} if cust.country == "BE" else \
        {"IMP": 0.5, "XTR": 0.35, "EXP": 0.12, "DOM": 0.03}
    raw = {k: v * rng.uniform(0.5, 1.5) for k, v in base.items()}
    cust.directions = {k: v / sum(raw.values()) for k, v in raw.items()}


def give_volume(cust: Customer, rng: random.Random, stream: str, config: Config = V1) -> None:
    lo, hi = VOLUMES[stream][cust.tier]
    cust.volume = rng.randint(lo, hi)
    r = rng.random()
    a, b, c, d, e, f = config.late
    if cust.tier == "regular" and r < 0.15:
        cust.start = config.start + timedelta(days=rng.randint(a, b))
    elif cust.tier == "tail" and r < 0.25:
        cust.start = config.start + timedelta(days=rng.randint(c, d))
    elif cust.tier == "tail" and r < 0.45:
        cust.end = config.start + timedelta(days=rng.randint(e, f))
    days = working_days(cust.start, cust.end)
    cust.order_dates = sorted(rng.choices(days, weights=[season(d) for d in days], k=cust.volume))


def equip(world: World, cust: Customer, warehouses: list[Site]) -> None:
    rng = rng_for(world.seed, world.stream, "customer", cust.code)
    give_goods(cust, rng)
    give_sites(world, cust, rng, warehouses)
    give_rules(cust, rng)
    give_markets(cust, rng)
    give_volume(cust, rng, world.stream if world.config.name == "v1" else world.config.name, world.config)


def mark_key_accounts(world: World, rng: random.Random) -> None:
    keys = [c for c in world.ordering if c.tier == "key"]
    regulars = [c for c in world.ordering if c.tier == "regular"]
    for c in rng.sample(keys, k=5) + rng.sample(regulars, k=7):
        c.key_account = True
