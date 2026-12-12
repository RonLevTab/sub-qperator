"""The site directory: warehouse operators, consignees, site migrations and near-duplicate rows."""

from __future__ import annotations

import random
import re
from datetime import date, time

from bench.desk.catalog import BUSINESS, CITIES, LEGAL_FORMS, OPERATOR_WORDS, WRITES
from bench.desk.entities import City, Operator, Site, World
from bench.desk.text import choose, coin_stem, person, phone_number, slug, street_address, street_lang, vat_number

WAREHOUSE_COUNTRIES = {"BE": 0.42, "NL": 0.18, "DE": 0.16, "FR": 0.1, "IT": 0.08, "ES": 0.02, "PL": 0.02, "GB": 0.02}
CONSIGNEE_COUNTRIES = {"BE": 90, "NL": 45, "DE": 70, "FR": 60, "IT": 40, "ES": 15, "PL": 12, "GB": 12, "LU": 6}
WAREHOUSE_LABELS = (" Warehouse {n}", " Hal {n}", " DC {city}", " Terminal {n}", " Lager {n}")


def new_site(world: World, city: City, name: str, kind: str, rng: random.Random, *, street: str | None = None,
             postcode: str | None = None) -> Site:
    seq = world.site_seq.get(city.code, world.seq_start)
    world.site_seq[city.code] = seq + 1
    site = Site(uid=world.uid_start + len(world.sites), code=f"{city.country}{city.code}{seq:03d}", name=name,
                street=street or street_address(rng, street_lang(city)),
                postcode=postcode or rng.choice(city.postcodes), city=city, kind=kind)
    if rng.random() < 0.55:
        site.load_hour = rng.choice((time(6), time(7), time(7, 30), time(8), time(8), time(9), time(10), time(13)))
    if rng.random() < 0.6:
        site.unload_hour = rng.choice((time(6), time(7), time(8), time(8), time(9), time(10)))
    site.phone = phone_number(rng, city)
    site.popularity = 0.05 + rng.random() ** 3
    world.sites.append(site)
    return site


def pick_city(rng: random.Random, country: str) -> City:
    pool = [c for c in CITIES if c.country == country]
    return choose(rng, pool, [c.weight for c in pool])


def build_operators(world: World, rng: random.Random, taken: set[str], count: int) -> None:
    for i in range(count):
        country = choose(rng, list(WAREHOUSE_COUNTRIES), list(WAREHOUSE_COUNTRIES.values()))
        city = pick_city(rng, country)
        lang = street_lang(city)
        stem = coin_stem(rng, lang, taken)
        word = rng.choice(OPERATOR_WORDS[lang])
        op = Operator(f"{world.stream}{i:03d}", f"{stem} {word}", f"{slug(stem)}-{slug(word.split()[0])}.example",
                      WRITES[lang])
        op.contacts = [person(rng, lang, op.domain, city, op.lang) for _ in range(rng.randint(2, 3))]
        world.operators.append(op)
        cities = [city]
        for _ in range(choose(rng, [0, 1, 2, 3], [0.45, 0.3, 0.17, 0.08])):
            r = rng.random()
            cities.append(city if r < 0.35 else pick_city(rng, country if r < 0.8 else choose(
                rng, list(WAREHOUSE_COUNTRIES), list(WAREHOUSE_COUNTRIES.values()))))
        for j, c in enumerate(cities):
            twin = j > 0 and c is city and rng.random() < 0.7
            label = "" if twin or rng.random() < 0.55 else rng.choice(WAREHOUSE_LABELS)
            site = new_site(world, c, op.name + label.format(n=rng.randint(1, 9), city=c.name), "warehouse", rng)
            site.operator, site.vat = op, vat_number(rng, c.country)


def build_consignees(world: World, rng: random.Random, taken: set[str], scale: float) -> None:
    for country, n in CONSIGNEE_COUNTRIES.items():
        made, target = 0, max(2, round(n * scale))
        while made < target:
            city = pick_city(rng, country)
            lang = street_lang(city)
            name = f"{coin_stem(rng, lang, taken)} {rng.choice(BUSINESS[lang])}"
            if rng.random() < 0.25:
                name += f" {rng.choice(LEGAL_FORMS[country])}"
            new_site(world, city, name, "consignee", rng).vat = vat_number(rng, country)
            made += 1
            r = rng.random()
            if r < 0.035 and made < target:  # one company, two addresses in one city
                new_site(world, city, name, "consignee", rng)
                made += 1
            elif r < 0.07 and made < target:  # one name in two cities
                other = pick_city(rng, country)
                if other is not city:
                    new_site(world, other, name, "consignee", rng)
                    made += 1


def migrate(world: World, site: Site, day: date, rng: random.Random, old_active: bool) -> Site:
    successor = new_site(world, site.city, site.name, site.kind, rng, street=site.street, postcode=site.postcode)
    successor.owner, successor.operator, successor.alias = site.owner, site.operator, site.alias
    successor.load_hour, successor.unload_hour, successor.vat = site.load_hour, site.unload_hour, site.vat
    site.successor, site.migrated_on, site.active = successor, day, old_active
    return successor


def spelling_variant(name: str) -> str:
    for pattern, repl in ((r"\bSint-", "St. "), (r"\bSaint-", "St-"), ("ü", "ue"), ("ö", "oe"), ("ä", "ae"),
                          (" & ", " en "), ("é", "e"), ("-", " ")):
        if re.search(pattern, name):
            return re.sub(pattern, repl, name, count=1)
    first, _, rest = name.partition(" ")
    return f"{first.upper()} {rest}" if rest else name.upper()


def add_directory_noise(world: World, rng: random.Random, prehistory: int, spellings: int) -> None:
    """Near-duplicate rows only the history sorts out: a code retired before the history, a second spelling."""
    pool = [s for s in world.sites if s.kind in ("warehouse", "consignee")]
    rng.shuffle(pool)
    for i, site in enumerate(pool[:prehistory]):
        old = new_site(world, site.city, site.name, site.kind, rng, street=site.street, postcode=site.postcode)
        old.active, old.twin_of, old.operator = i % 2 == 1, site.code, site.operator
    for site in pool[prehistory:prehistory + spellings]:
        twin = new_site(world, site.city, spelling_variant(site.name), site.kind, rng, street=site.street,
                        postcode=site.postcode)
        twin.twin_of, twin.operator = site.code, site.operator
