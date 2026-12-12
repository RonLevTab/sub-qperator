"""How a mail writes a value: dates, times, weights, counts, loading metres and places, per language."""

from __future__ import annotations

import random
from datetime import date, time
from decimal import Decimal

from bench.deskmodel import COUNTRY_NAMES, Site, choose, site_abbrev
from bench.mailgen.lexicon import Lexicon, Picker

NNBSP = " "
DATE_FORMATS: dict[str, tuple[tuple[str, float], ...]] = {
    "en": (("{dd}.{mm}.{yyyy}", 2), ("{d}/{m}", 2), ("{wds} {d} {mons}", 3), ("{dd}-{mm}-{yy}", 1.5),
           ("{d} {mon} {yyyy}", 1.5)),
    "de": (("{dd}.{mm}.{yyyy}", 5), ("{d}.{m}.", 1.5), ("{wd}, den {d}. {mon}", 2), ("{dd}.{mm}.{yy}", 1.5)),
    "nl": (("{dd}-{mm}-{yyyy}", 3.5), ("{d}/{m}", 2), ("{wd} {d} {mon}", 2.5), ("{dd}-{mm}-{yy}", 2)),
    "fr": (("{dd}/{mm}/{yyyy}", 4.5), ("{d}/{m}", 2), ("{wd} {d} {mon}", 3.5)),
    "it": (("{dd}/{mm}/{yyyy}", 4.5), ("{d}/{m}", 2), ("{wd} {d} {mon}", 3.5)),
}
TIME_FORMATS: dict[str, tuple[str, ...]] = {
    "en": ("{HH}:{MM}", "{H}:{MM}"),
    "de": ("{HH}:{MM} Uhr", "{H}:{MM} Uhr", "{H} Uhr"),
    "nl": ("{HH}:{MM}", "{H}u{MM}", "{H} uur"),
    "fr": ("{H}h{MM}", "{HH}h{MM}", "{H}h"),
    "it": ("{HH}:{MM}", "{H}.{MM}"),
}
TONNES: dict[str, tuple[str, ...]] = {
    "en": ("{t} t", "{t} tons"), "de": ("{t} t", "{t}to", "{t} Tonnen"), "nl": ("{t} ton", "{t} t"),
    "fr": ("{t} t", "{t} tonnes"), "it": ("{t} t", "{t} tonnellate"),
}
APPROX = {"en": "approx. {t}.{r} t", "de": "ca. {t},{r} t", "nl": "ca. {t},{r} t", "fr": "env. {t},{r} t",
          "it": "circa {t},{r} t"}
KG_SEPARATORS = {"en": (",", "."), "de": (".",), "nl": (".",), "fr": (NNBSP, " "), "it": (".",)}
LDM_UNITS = ("ldm", "LDM", "lm")


def date_text(rng: random.Random, lex: Lexicon, day: date) -> str:
    return format_date(date_form(rng, lex), lex, day)


def date_form(rng: random.Random, lex: Lexicon) -> str:
    formats = DATE_FORMATS[lex.lang]
    return choose(rng, [f for f, _ in formats], [w for _, w in formats])


def format_date(form: str, lex: Lexicon, day: date) -> str:
    cal = lex.calendar
    return form.format(dd=f"{day.day:02d}", d=day.day, mm=f"{day.month:02d}", m=day.month, yyyy=day.year,
                       yy=f"{day.year % 100:02d}", wd=cal["weekdays"][day.weekday()],
                       wds=cal["weekdays_short"][day.weekday()], mon=cal["months"][day.month - 1],
                       mons=cal["months_short"][day.month - 1])


def relative_text(rng: random.Random, lex: Lexicon, day: date, mail_day: date) -> str | None:
    delta = (day - mail_day).days
    if delta == 1 and rng.random() < 0.4:
        return lex.calendar["tomorrow"]
    if 2 <= delta <= 6 and rng.random() < 0.25:
        return lex.calendar["on_weekday"].format(day=lex.calendar["weekdays"][day.weekday()])
    return None


def when_phrase(lex: Lexicon, text: str, kind: str) -> str:
    """The date as it sits in a sentence: ' on 08.12.2026', ' tomorrow', ' in week 51'."""
    if kind != "absolute":
        return f" {text}"
    starts_with_day = any(text.startswith(w) for w in lex.calendar["weekdays"] + lex.calendar["weekdays_short"])
    prep = lex.calendar["date_prep_weekday"] if starts_with_day else lex.calendar["date_prep"]
    return f" {prep}{text}"


def time_text(rng: random.Random, lex: Lexicon, t: time) -> str:
    forms = [f for f in TIME_FORMATS[lex.lang] if t.minute == 0 or "{MM}" in f]
    return rng.choice(forms).format(HH=f"{t.hour:02d}", H=t.hour, MM=f"{t.minute:02d}")


def time_form(rng: random.Random, lex: Lexicon) -> str:
    return rng.choice([f for f in TIME_FORMATS[lex.lang] if "{MM}" in f])


def format_time(form: str, t: time) -> str:
    return form.format(HH=f"{t.hour:02d}", H=t.hour, MM=f"{t.minute:02d}")


def kg_text(sep: str, kg: int) -> str:
    t, rest = divmod(kg, 1000)
    return f"{t}{sep}{rest:03d} kg" if kg >= 1000 else f"{kg} kg"


def time_phrase(lex: Lexicon, text: str) -> str:
    return f" {lex.calendar['time_prep']}{text}"


def weight_text(rng: random.Random, lang: str, kg: int) -> str:
    t, rest = divmod(kg, 1000)
    forms: list[str] = []
    if kg >= 1000:
        forms += [f"{t}{sep}{rest:03d} kg" for sep in KG_SEPARATORS[lang]]
    else:
        forms.append(f"{kg} kg")
    if kg >= 1000 and rest == 0:
        forms += [f.format(t=t) for f in TONNES[lang]] * 2
    elif kg >= 1000 and rest % 100 == 0:
        forms.append(APPROX[lang].format(t=t, r=rest // 100))
    return rng.choice(forms)


def count_text(pick: Picker, lex: Lexicon, package: str, count: int, entry: str = "") -> tuple[str, str]:
    one, _, many = (entry or pick(lex, f"package/{package}")).partition("|")
    word = one if count == 1 else (many or one)
    return f"{count} {word}", word


def ldm_text(rng: random.Random, lex: Lexicon, ldm: Decimal) -> str:
    return format_ldm(rng.choice(LDM_UNITS), lex, ldm)


def format_ldm(unit: str, lex: Lexicon, ldm: Decimal) -> str:
    return f"{format(ldm.normalize(), 'f').replace('.', lex.calendar['decimal'])} {unit}"


SITE_KINDS = {"full": 0.30, "name_city": 0.25, "city": 0.15, "address": 0.10, "abbrev": 0.10, "alias": 0.05}


def city_text(rng: random.Random, lex: Lexicon, site: Site) -> str:
    return site.city.called(lex.lang) if rng.random() < 0.6 else site.city.name


def site_text(pick: Picker, lex: Lexicon, site: Site, kind: str) -> str:
    rng = pick.rng
    city = city_text(rng, lex, site)
    if kind == "full":
        text = f"{site.name}, {site.street}, {site.postcode} {city}"
        if site.country != "BE" and rng.random() < 0.4:
            text += f", {COUNTRY_NAMES[site.country][lex.lang]}"
        return text
    if kind == "name_city":
        return f"{site.name} ({city})" if rng.random() < 0.5 else f"{site.name}, {city}"
    if kind == "city":
        return city
    if kind == "address":
        return f"{site.street}, {site.postcode} {city}"
    if kind == "abbrev":
        return site_abbrev(site.name)
    if site.alias and not site.alias[-1].isdigit() and "{" not in site.alias and rng.random() < 0.5:
        return site.alias
    return pick(lex, "alias_plant").format(city=city)
