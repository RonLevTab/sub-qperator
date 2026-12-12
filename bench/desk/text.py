"""Seeded randomness and the desk's words: names, people, phones, VAT numbers, addresses, references."""

from __future__ import annotations

import hashlib
import random
import re
import unicodedata
from collections.abc import Sequence
from datetime import date

from bench.desk.catalog import BLOCKLIST, PEOPLE, STREETS, SYLLABLES
from bench.desk.entities import City, Contact


def rng_for(seed: int, *parts: object) -> random.Random:
    text = "|".join(str(p) for p in (seed, *parts))
    return random.Random(hashlib.sha256(text.encode("utf-8")).hexdigest())


def choose[T](rng: random.Random, items: Sequence[T], weights: Sequence[float]) -> T:
    return rng.choices(items, weights=weights, k=1)[0]


def fold(text: str) -> str:
    text = text.replace("ß", "ss").replace("ł", "l").replace("Ł", "L").replace("ø", "o")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", fold(text).lower()).strip("-")


_LEGAL_TOKENS = {"nv", "bv", "gmbh", "sas", "spa", "ltd", "sl", "sp", "s", "p", "a", "z", "o", "srl", "ag", "sa"}
_SAINT = {"sint", "saint", "st", "ste", "sainte", "sankt"}
_AND = {"and", "en", "und", "et", "&"}


def name_key(name: str) -> str:
    """A name folded so its spelling variants meet: case, accents, punctuation, Sint/St., and/&, legal form."""
    s = fold(name).lower().replace("ue", "u").replace("oe", "o").replace("ae", "a")
    out: list[str] = []
    for tok in re.sub(r"[^a-z0-9&]+", " ", s).split():
        if tok in _LEGAL_TOKENS:
            continue
        out.append("st" if tok in _SAINT else "&" if tok in _AND else tok)
    return " ".join(out)


def site_abbrev(name: str) -> str:
    """How people shorten a site name: initials for three words or more, else the first word."""
    tokens = [t for t in name_key(name).split() if t != "&" and not t.isdigit()]
    if len(tokens) >= 3:
        return "".join(t[0] for t in tokens[:3]).upper()
    return name.split()[0]


def blocked(text: str) -> str | None:
    for word in BLOCKLIST:
        if re.search(rf"(?<![A-Za-z]){re.escape(word)}(?![A-Za-z])", text, re.IGNORECASE):
            return word
    return None


def coin_stem(rng: random.Random, lang: str, taken: set[str]) -> str:
    first, last = SYLLABLES[lang if lang in SYLLABLES else "en"]
    for _ in range(500):
        stem = rng.choice(first) + rng.choice(last)
        stem = stem[0].upper() + stem[1:]
        folded = fold(stem)
        if len(folded) >= 5 and folded.isalpha() and folded.lower() not in taken and not blocked(stem):
            taken.add(folded.lower())
            return stem
    raise RuntimeError(f"no stem left for {lang}")


def person(rng: random.Random, lang: str, domain: str, city: City, writes: str) -> Contact:
    firsts, lasts = PEOPLE[lang if lang in PEOPLE else "en"]
    first, last = rng.choice(firsts), rng.choice(lasts)
    local = f"{slug(first)}.{slug(last).replace('-', '')}"
    return Contact(f"{first} {last}", first, f"{local}@{domain}", phone_number(rng, city), writes)


def phone_number(rng: random.Random, city: City) -> str:
    cc = city.country
    if cc == "GB":
        return f"{city.phone} 496 0{rng.randint(0, 999):03d}"
    if cc == "NL":
        return f"{city.phone} {rng.randint(200, 899)} {rng.randint(1000, 9999)}"
    if cc == "DE":
        return f"{city.phone} {rng.randint(10000, 99999)}-{rng.randint(0, 99)}"
    if cc == "IT":
        return f"{city.phone} {rng.randint(1000000, 9999999)}"
    if cc == "FR":
        return f"{city.phone} {rng.randint(10, 99)} {rng.randint(10, 99)}"
    return f"{city.phone} {rng.randint(200, 899)} {rng.randint(10, 99)} {rng.randint(10, 99)}"


def vat_number(rng: random.Random, country: str) -> str:
    if country == "BE":
        first8 = f"0{rng.randint(1000000, 9999999)}"
        check = (97 - int(first8) % 97 + 1 + rng.randrange(90)) % 97  # never the valid check digits
        digits = f"{first8}{check:02d}"
        return f"BE {digits[0:4]}.{digits[4:7]}.{digits[7:10]}"
    forms = {
        "NL": lambda: f"NL{rng.randint(10**8, 10**9 - 1)}B01",
        "FR": lambda: f"FR{rng.randint(10, 99)} {rng.randint(10**8, 10**9 - 1)}",
        "IT": lambda: f"IT{rng.randint(10**10, 10**11 - 1)}",
        "PL": lambda: f"PL{rng.randint(10**9, 10**10 - 1)}",
        "ES": lambda: f"ESB{rng.randint(10**7, 10**8 - 1)}",
        "GB": lambda: f"GB {rng.randint(100, 999)} {rng.randint(1000, 9999)} {rng.randint(10, 99)}",
        "LU": lambda: f"LU{rng.randint(10**7, 10**8 - 1)}",
    }
    return forms.get(country, lambda: f"DE{rng.randint(10**8, 10**9 - 1)}")()


def street_lang(city: City) -> str:
    return city.lang if city.lang in STREETS else "en"


def street_address(rng: random.Random, lang: str) -> str:
    name, number = rng.choice(STREETS[lang]), rng.randint(1, 240)
    return f"{number} {name}" if lang in ("fr", "en") else f"{name} {number}"


def make_ref(pattern: str, rng: random.Random, day: date) -> str:
    s = pattern.replace("{YYYY}", f"{day.year}").replace("{YY}", f"{day.year % 100:02d}")
    return "".join(str(rng.randint(0, 9)) if c == "#" else c for c in s)


def ref_regex(pattern: str) -> str:
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("{YYYY}", i):
            out.append(r"\d{4}")
            i += 6
        elif pattern.startswith("{YY}", i):
            out.append(r"\d{2}")
            i += 4
        else:
            out.append(r"\d" if pattern[i] == "#" else re.escape(pattern[i]))
            i += 1
    return "".join(out)


def unique_code(prefix: str, codes: set[str]) -> str:
    for n in range(1, 100):
        if f"{prefix}{n:02d}" not in codes:
            codes.add(f"{prefix}{n:02d}")
            return f"{prefix}{n:02d}"
    raise RuntimeError(prefix)
