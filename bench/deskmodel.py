"""The synthetic desk: customers, sites, lanes, habits, drift, and the one function that draws an order."""

from __future__ import annotations

import hashlib
import math
import random
import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, time, timedelta
from decimal import Decimal
from typing import Any, NamedTuple

from contextdesk.fieldtypes import canonical

HISTORY_START = date(2025, 6, 1)
HISTORY_END = date(2026, 11, 30)
DRIFT_FROM = date(2026, 4, 30)  # 7 months before the history ends
DRIFT_TO = date(2026, 9, 30)  # 2 months before
LAST_SIX_MONTHS = date(2026, 6, 1)


@dataclass(frozen=True)
class Config:
    """What sets one desk apart; the defaults are desk v1."""

    name: str = "v1"
    start: date = HISTORY_START
    drift_by: date = date(2025, 7, 15)  # a customer drifts only if its history starts by then
    late: tuple[int, ...] = (60, 270, 90, 450, 180, 450)  # late starts and early ends, in days after the start
    operators: int = 48
    consignees: float = 1.0
    noise: tuple[int, int] = (4, 6)
    pairs: int = 6
    crp_power: float = 0.5
    crp_target: float = 0.872
    styles: tuple[tuple[str, float], ...] = ()
    lane_rules: bool = False

    def style_rates(self) -> dict[str, float]:
        return dict(self.styles) if self.styles else STYLE_RATES


V1 = Config()
V2 = Config(name="v2", start=date(2025, 12, 1), drift_by=date(2026, 1, 15), late=(30, 150, 30, 240, 150, 300),
            operators=110, consignees=2.4, noise=(10, 15), pairs=10, crp_power=0.0, crp_target=0.86,
            styles=(("short", 0.17), ("formal", 0.12), ("form", 0.09), ("table", 0.06), ("forward", 0.09),
                    ("warehouse", 0.08), ("quoted", 0.06), ("quote_booking", 0.05), ("list", 0.28)),
            lane_rules=True)
DESK_DOMAIN = "scheldt-forwarding.example"
DESK_NAME = "Scheldt Forwarding NV"
ORDER_MAILBOX = f"orders@{DESK_DOMAIN}"

EQUIPMENT = ("13.6 TAUTLINER", "13.6 MEGA", "13.6 REEFER", "45FT BOX", "COIL TRAILER", "WALKING FLOOR",
             "BULK TIPPER", "7.7 BOX")
PRODUCT_GROUPS = ("FOOD", "CHEMICALS", "PAPER/PACK", "STEEL", "CONSTRUCT", "RETAIL", "AGRI", "AUTOMOTIVE")
PACKAGES = ("PLT", "LOAD", "BAG", "BIGBAG", "IBC", "DRUM", "COIL", "ROLL", "CRATE", "PCS")
GROUP_ABBR = {"FOOD": "FOO", "CHEMICALS": "CHE", "PAPER/PACK": "PAP", "STEEL": "STE", "CONSTRUCT": "CON",
              "RETAIL": "RET", "AGRI": "AGR", "AUTOMOTIVE": "AUT"}
PROFILE_FIELDS = ("goods_description", "product_group", "equipment_type", "load_indicator", "package_type",
                  "package_count", "gross_weight_kg", "loading_meters")

# Real company names that must never appear in the synthetic desk.
BLOCKLIST = ("DHL", "Maersk", "BASF", "Nestle", "Nestlé", "Kuehne", "Kühne", "Unilever", "Dow",
             "Solvay", "Evonik", "Covestro", "Ineos", "ArcelorMittal", "Umicore", "Bekaert", "Sabic", "Ferrero",
             "Barilla", "Danone", "Siemens", "Bosch", "Volkswagen", "Michelin", "Lafarge", "Holcim", "Heineken",
             "Carrefour", "Ikea", "Schenker", "Geodis", "Rhenus", "Dachser", "Stora Enso", "Smurfit")


# --- randomness and text ----------------------------------------------------------------------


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


def mode_of(values: Sequence[str]) -> tuple[str, int]:
    """The most frequent value and its count; a tie goes to the smallest value."""
    if not values:
        return "", 0
    counts = Counter(values)
    best = min(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return best


# --- geography ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class City:
    code: str
    country: str
    name: str
    lang: str
    office: str
    postcodes: tuple[str, ...]
    phone: str
    variants: tuple[tuple[str, str], ...] = ()
    weight: float = 1.0

    def called(self, lang: str) -> str:
        for lg, n in self.variants:
            if lg == lang:
                return n
        return self.name

    @property
    def names(self) -> tuple[str, ...]:
        return (self.name, *sorted({n for _, n in self.variants} - {self.name}))


CITIES: tuple[City, ...] = (
    City("ANR", "BE", "Antwerpen", "nl", "ANR", ("2030", "2040", "2000", "2018", "2060"), "+32 3",
         (("fr", "Anvers"), ("en", "Antwerp"), ("it", "Anversa")), 5.0),
    City("KAL", "BE", "Kallo", "nl", "ANR", ("9120",), "+32 3", (), 1.5),
    City("ZWD", "BE", "Zwijndrecht", "nl", "ANR", ("2070",), "+32 3", (), 1.0),
    City("GNT", "BE", "Gent", "nl", "GNT", ("9000", "9041", "9042"), "+32 9",
         (("fr", "Gand"), ("en", "Ghent"), ("it", "Gand")), 3.0),
    City("GNK", "BE", "Genk", "nl", "GNK", ("3600",), "+32 89", (), 2.0),
    City("HSL", "BE", "Hasselt", "nl", "GNK", ("3500",), "+32 11", (), 1.0),
    City("LGG", "BE", "Liège", "fr", "GNK", ("4000", "4020", "4040"), "+32 4",
         (("nl", "Luik"), ("de", "Lüttich"), ("it", "Liegi")), 2.0),
    City("BRU", "BE", "Brussel", "nl", "ANR", ("1000", "1070", "1130"), "+32 2",
         (("fr", "Bruxelles"), ("en", "Brussels"), ("de", "Brüssel"), ("it", "Bruxelles")), 1.5),
    City("MEC", "BE", "Mechelen", "nl", "ANR", ("2800",), "+32 15", (("fr", "Malines"),), 1.0),
    City("LEU", "BE", "Leuven", "nl", "ANR", ("3000", "3001"), "+32 16", (("fr", "Louvain"),), 0.8),
    City("KRT", "BE", "Kortrijk", "nl", "GNT", ("8500",), "+32 56", (("fr", "Courtrai"),), 1.0),
    City("BRG", "BE", "Brugge", "nl", "GNT", ("8000",), "+32 50", (("fr", "Bruges"), ("en", "Bruges")), 0.8),
    City("ZEE", "BE", "Zeebrugge", "nl", "GNT", ("8380",), "+32 50", (("fr", "Zeebruges"),), 1.5),
    City("CRL", "BE", "Charleroi", "fr", "GNT", ("6000", "6041"), "+32 71", (), 1.0),
    City("NAM", "BE", "Namur", "fr", "GNK", ("5000",), "+32 81", (("nl", "Namen"),), 0.6),
    City("MON", "BE", "Mons", "fr", "GNT", ("7000",), "+32 65", (("nl", "Bergen"),), 0.6),
    City("TOU", "BE", "Tournai", "fr", "GNT", ("7500",), "+32 69", (("nl", "Doornik"),), 0.6),
    City("GEE", "BE", "Geel", "nl", "ANR", ("2440",), "+32 14", (), 1.0),
    City("WIL", "BE", "Willebroek", "nl", "ANR", ("2830",), "+32 3", (), 1.0),
    City("PUU", "BE", "Puurs", "nl", "ANR", ("2870",), "+32 3", (), 0.7),
    City("TES", "BE", "Tessenderlo", "nl", "GNK", ("3980",), "+32 13", (), 0.8),
    City("LOM", "BE", "Lommel", "nl", "GNK", ("3920",), "+32 11", (), 0.8),
    City("BER", "BE", "Beringen", "nl", "GNK", ("3580",), "+32 11", (), 0.6),
    City("AAL", "BE", "Aalst", "nl", "GNT", ("9300",), "+32 53", (("fr", "Alost"),), 0.6),
    City("RTM", "NL", "Rotterdam", "nl", "ANR", ("3089 KM", "3197 KK", "3199 LN"), "+31 10", (), 3.0),
    City("VEN", "NL", "Venlo", "nl", "GNK", ("5928 PH", "5928 RC"), "+31 77", (), 1.5),
    City("TIL", "NL", "Tilburg", "nl", "ANR", ("5047 TK", "5048 AB"), "+31 13", (), 1.0),
    City("MOE", "NL", "Moerdijk", "nl", "ANR", ("4782 PM", "4782 SB"), "+31 168", (), 1.0),
    City("EIN", "NL", "Eindhoven", "nl", "GNK", ("5651 GH",), "+31 40", (), 0.8),
    City("HAG", "NL", "Den Haag", "nl", "ANR", ("2491 AH",), "+31 70",
         (("fr", "La Haye"), ("en", "The Hague"), ("it", "L'Aia")), 0.5),
    City("AMS", "NL", "Amsterdam", "nl", "ANR", ("1047 HJ", "1041 AT"), "+31 20", (), 1.0),
    City("BRE", "NL", "Breda", "nl", "ANR", ("4814 RM",), "+31 76", (), 0.6),
    City("ROO", "NL", "Roosendaal", "nl", "ANR", ("4704 RK",), "+31 165", (), 0.6),
    City("NIJ", "NL", "Nijmegen", "nl", "GNK", ("6541 CV",), "+31 24", (("fr", "Nimègue"),), 0.5),
    City("MST", "NL", "Maastricht", "nl", "GNK", ("6222 NJ",), "+31 43", (), 0.6),
    City("UTR", "NL", "Utrecht", "nl", "ANR", ("3542 DE",), "+31 30", (), 0.6),
    City("WAA", "NL", "Waalwijk", "nl", "ANR", ("5145 PZ",), "+31 416", (), 0.7),
    City("KOE", "DE", "Köln", "de", "GNK", ("50829", "51149"), "+49 221",
         (("en", "Cologne"), ("fr", "Cologne"), ("nl", "Keulen"), ("it", "Colonia")), 2.0),
    City("DUI", "DE", "Duisburg", "de", "GNK", ("47059", "47138"), "+49 203", (), 2.0),
    City("DUS", "DE", "Düsseldorf", "de", "GNK", ("40221",), "+49 211", (), 1.0),
    City("KRE", "DE", "Krefeld", "de", "GNK", ("47809", "47829"), "+49 2151", (), 1.0),
    City("DTM", "DE", "Dortmund", "de", "GNK", ("44147",), "+49 231", (), 0.8),
    City("HAM", "DE", "Hamburg", "de", "GNK", ("21129", "20457"), "+49 40",
         (("fr", "Hambourg"), ("it", "Amburgo")), 1.2),
    City("MUC", "DE", "München", "de", "GNK", ("80939",), "+49 89",
         (("en", "Munich"), ("fr", "Munich"), ("it", "Monaco di Baviera")), 0.8),
    City("FRA", "DE", "Frankfurt am Main", "de", "GNK", ("60314",), "+49 69",
         (("fr", "Francfort"), ("it", "Francoforte"), ("en", "Frankfurt")), 0.8),
    City("MHG", "DE", "Mannheim", "de", "GNK", ("68159",), "+49 621", (), 0.8),
    City("LUD", "DE", "Ludwigshafen", "de", "GNK", ("67063",), "+49 621", (), 0.8),
    City("AAH", "DE", "Aachen", "de", "GNK", ("52068",), "+49 241",
         (("fr", "Aix-la-Chapelle"), ("nl", "Aken"), ("it", "Aquisgrana")), 0.6),
    City("NUE", "DE", "Nürnberg", "de", "GNK", ("90451",), "+49 911",
         (("en", "Nuremberg"), ("fr", "Nuremberg"), ("it", "Norimberga")), 0.6),
    City("STR", "DE", "Stuttgart", "de", "GNK", ("70327",), "+49 711", (("it", "Stoccarda"),), 0.6),
    City("NSS", "DE", "Neuss", "de", "GNK", ("41460",), "+49 2131", (), 0.8),
    City("LEV", "DE", "Leverkusen", "de", "GNK", ("51373",), "+49 214", (), 0.7),
    City("BRM", "DE", "Bremen", "de", "GNK", ("28197",), "+49 421", (("fr", "Brême"), ("it", "Brema")), 0.6),
    City("HAJ", "DE", "Hannover", "de", "GNK", ("30179",), "+49 511", (("en", "Hanover"), ("fr", "Hanovre")), 0.5),
    City("LIL", "FR", "Lille", "fr", "GNT", ("59000", "59160"), "+33 3 20", (("nl", "Rijsel"),), 1.5),
    City("DKK", "FR", "Dunkerque", "fr", "GNT", ("59140", "59640"), "+33 3 28",
         (("nl", "Duinkerke"), ("en", "Dunkirk"), ("de", "Dünkirchen")), 1.0),
    City("LYS", "FR", "Lyon", "fr", "GNT", ("69007", "69120"), "+33 4 72", (("it", "Lione"),), 1.2),
    City("GNV", "FR", "Gennevilliers", "fr", "GNT", ("92230",), "+33 1 41", (), 0.8),
    City("SXB", "FR", "Strasbourg", "fr", "GNT", ("67100",), "+33 3 88",
         (("de", "Straßburg"), ("nl", "Straatsburg"), ("it", "Strasburgo")), 0.7),
    City("ETZ", "FR", "Metz", "fr", "GNT", ("57050",), "+33 3 87", (), 0.5),
    City("RHE", "FR", "Reims", "fr", "GNT", ("51100",), "+33 3 26", (), 0.5),
    City("URO", "FR", "Rouen", "fr", "GNT", ("76100",), "+33 2 35", (), 0.5),
    City("LEH", "FR", "Le Havre", "fr", "GNT", ("76600",), "+33 2 35", (), 0.7),
    City("VAL", "FR", "Valenciennes", "fr", "GNT", ("59300",), "+33 3 27", (), 0.5),
    City("ORL", "FR", "Orléans", "fr", "GNT", ("45000",), "+33 2 38", (), 0.5),
    City("MRS", "FR", "Marseille", "fr", "GNT", ("13015",), "+33 4 91", (("it", "Marsiglia"),), 0.5),
    City("RBX", "FR", "Roubaix", "fr", "GNT", ("59100",), "+33 3 20", (), 0.5),
    City("MIL", "IT", "Milano", "it", "ANR", ("20151", "20138"), "+39 02",
         (("de", "Mailand"), ("en", "Milan"), ("fr", "Milan"), ("nl", "Milaan")), 1.5),
    City("TRN", "IT", "Torino", "it", "ANR", ("10156",), "+39 011", (("en", "Turin"), ("fr", "Turin"), ("de", "Turin")), 0.8),
    City("GOA", "IT", "Genova", "it", "ANR", ("16149",), "+39 010",
         (("en", "Genoa"), ("fr", "Gênes"), ("de", "Genua"), ("nl", "Genua")), 0.8),
    City("VRN", "IT", "Verona", "it", "ANR", ("37135",), "+39 045", (("fr", "Vérone"),), 1.0),
    City("BLQ", "IT", "Bologna", "it", "ANR", ("40138",), "+39 051", (("fr", "Bologne"),), 0.7),
    City("NVR", "IT", "Novara", "it", "ANR", ("28100",), "+39 0321", (), 0.6),
    City("BRS", "IT", "Brescia", "it", "ANR", ("25125",), "+39 030", (), 0.7),
    City("BGY", "IT", "Bergamo", "it", "ANR", ("24126",), "+39 035", (("fr", "Bergame"),), 0.6),
    City("VCE", "IT", "Venezia", "it", "ANR", ("30175",), "+39 041",
         (("en", "Venice"), ("de", "Venedig"), ("fr", "Venise"), ("nl", "Venetië")), 0.5),
    City("PDV", "IT", "Padova", "it", "ANR", ("35127",), "+39 049", (("en", "Padua"), ("fr", "Padoue")), 0.5),
    City("MOD", "IT", "Modena", "it", "ANR", ("41122",), "+39 059", (("fr", "Modène"),), 0.6),
    City("PCZ", "IT", "Piacenza", "it", "ANR", ("29122",), "+39 0523", (("fr", "Plaisance"),), 0.6),
    City("SAS", "IT", "Sassuolo", "it", "ANR", ("41049",), "+39 0536", (), 0.6),
    City("POZ", "PL", "Poznań", "pl", "ANR", ("61-016", "62-080"), "+48 61", (("de", "Posen"), ("en", "Poznan")), 0.6),
    City("WRO", "PL", "Wrocław", "pl", "ANR", ("54-614",), "+48 71", (("de", "Breslau"), ("en", "Wroclaw")), 0.5),
    City("WAW", "PL", "Warszawa", "pl", "ANR", ("02-285",), "+48 22",
         (("en", "Warsaw"), ("fr", "Varsovie"), ("de", "Warschau"), ("nl", "Warschau"), ("it", "Varsavia")), 0.5),
    City("LCJ", "PL", "Łódź", "pl", "ANR", ("92-506",), "+48 42", (("en", "Lodz"),), 0.4),
    City("BCN", "ES", "Barcelona", "es", "ANR", ("08040",), "+34 93", (("fr", "Barcelone"),), 0.5),
    City("ZAZ", "ES", "Zaragoza", "es", "ANR", ("50197",), "+34 976", (("en", "Saragossa"), ("fr", "Saragosse")), 0.4),
    City("VLC", "ES", "Valencia", "es", "ANR", ("46024",), "+34 96", (("fr", "Valence"),), 0.4),
    City("MAD", "ES", "Madrid", "es", "ANR", ("28021",), "+34 91", (), 0.4),
    City("BHX", "GB", "Birmingham", "en", "ANR", ("B6 7JU",), "+44 121", (), 0.5),
    City("MAN", "GB", "Manchester", "en", "ANR", ("M17 1DP",), "+44 161", (), 0.4),
    City("FXT", "GB", "Felixstowe", "en", "ANR", ("IP11 3SY",), "+44 1632", (), 0.4),
    City("LBA", "GB", "Leeds", "en", "ANR", ("LS9 0PS",), "+44 113", (), 0.3),
    City("LUX", "LU", "Luxembourg", "fr", "GNK", ("1273",), "+352",
         (("de", "Luxemburg"), ("nl", "Luxemburg"), ("it", "Lussemburgo")), 0.3),
    City("BET", "LU", "Bettembourg", "fr", "GNK", ("3225",), "+352", (("de", "Bettemburg"),), 0.4),
)
CITY_BY_CODE = {c.code: c for c in CITIES}
CITY_BY_NAME: dict[str, str] = {fold(n).lower(): c.code for c in CITIES for n in c.names}
COUNTRIES = ("BE", "NL", "DE", "FR", "IT", "PL", "ES", "GB", "LU")

COUNTRY_NAMES: dict[str, dict[str, str]] = {
    "BE": {"en": "Belgium", "nl": "België", "fr": "Belgique", "de": "Belgien", "it": "Belgio"},
    "NL": {"en": "Netherlands", "nl": "Nederland", "fr": "Pays-Bas", "de": "Niederlande", "it": "Paesi Bassi"},
    "DE": {"en": "Germany", "nl": "Duitsland", "fr": "Allemagne", "de": "Deutschland", "it": "Germania"},
    "FR": {"en": "France", "nl": "Frankrijk", "fr": "France", "de": "Frankreich", "it": "Francia"},
    "IT": {"en": "Italy", "nl": "Italië", "fr": "Italie", "de": "Italien", "it": "Italia"},
    "PL": {"en": "Poland", "nl": "Polen", "fr": "Pologne", "de": "Polen", "it": "Polonia"},
    "ES": {"en": "Spain", "nl": "Spanje", "fr": "Espagne", "de": "Spanien", "it": "Spagna"},
    "GB": {"en": "United Kingdom", "nl": "Verenigd Koninkrijk", "fr": "Royaume-Uni", "de": "Großbritannien",
           "it": "Regno Unito"},
    "LU": {"en": "Luxembourg", "nl": "Luxemburg", "fr": "Luxembourg", "de": "Luxemburg", "it": "Lussemburgo"},
}

OFFICES = (
    ("ANR", "Antwerp", ("Head office in the port of Antwerp. Customers in Antwerp, Brussels and Mechelen, "
                        "western Netherlands, Italy, Spain, Poland and the United Kingdom.")),
    ("GNK", "Genk", ("Branch in Genk. Customers in Limburg and Liège, Dutch Limburg and Brabant east, "
                     "Germany and Luxembourg.")),
    ("GNT", "Gent", "Branch in the port of Gent. Customers in East and West Flanders, Hainaut and France."),
)
DEPARTMENTS = (
    ("EXP", "Export", "Loading in Belgium, unloading abroad."),
    ("IMP", "Import", "Loading abroad, unloading in Belgium."),
    ("DOM", "Domestic", "Loading and unloading in Belgium."),
    ("XTR", "Cross-trade", "Neither loading nor unloading in Belgium."),
    ("KA1", "Key accounts", "Every order of a key-account customer, whatever the direction."),
)

STREETS: dict[str, tuple[str, ...]] = {
    "nl": ("Industrieweg", "Havenstraat", "Kanaaldijk", "Nijverheidsstraat", "Europalaan", "Ambachtsweg",
           "Transportweg", "Logistiekweg", "Energieweg", "Oostkaai", "Westkaai", "Noorderlaan", "Spoorweglaan",
           "Fabrieksstraat", "Molenweg", "Kanaalstraat", "Dokweg", "Zuidkaai", "Distributieweg", "Handelsweg"),
    "fr": ("Rue de l'Industrie", "Avenue du Port", "Rue des Entrepôts", "Chemin de Halage", "Boulevard de l'Europe",
           "Rue du Canal", "Allée des Transporteurs", "Rue de la Gare", "Rue des Usines",
           "Avenue de la Logistique", "Rue du Commerce", "Quai des Usines", "Rue de l'Artisanat"),
    "de": ("Industriestraße", "Hafenstraße", "Gewerbering", "Am Kanal", "Lagerweg", "Logistikring", "Werkstraße",
           "Bahnhofstraße", "Rheinuferstraße", "Hansestraße", "Speditionsstraße", "Zum Güterbahnhof"),
    "it": ("Via dell'Industria", "Via del Porto", "Via dei Trasporti", "Via della Logistica", "Via Europa",
           "Via dell'Artigianato", "Via del Lavoro", "Viale delle Industrie", "Via Stazione", "Via del Commercio"),
    "en": ("Harbour Road", "Canal Street", "Station Road", "Enterprise Way", "Distribution Park", "Dock Road",
           "Commerce Way", "Mill Lane", "Trade Street"),
    "pl": ("ul. Przemysłowa", "ul. Magazynowa", "ul. Portowa", "ul. Logistyczna", "ul. Kolejowa", "ul. Fabryczna"),
    "es": ("Calle de la Industria", "Avenida del Puerto", "Calle Logística", "Calle del Comercio",
           "Avenida de Europa"),
}

PEOPLE: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "nl": (("Jan", "Peter", "Kris", "Tom", "Bart", "Wim", "Koen", "Dirk", "Els", "An", "Sofie", "Lies", "Katrien",
            "Inge", "Hilde", "Stijn", "Pieter", "Nele", "Griet", "Joris"),
           ("Peeters", "Janssens", "Maes", "Jacobs", "Mertens", "Willems", "Claes", "Goossens", "Wouters", "De Smet",
            "Van Damme", "Hermans", "Verstraeten", "Aerts", "Lambrechts", "Smets", "Verhoeven", "De Vos", "Bogaert",
            "De Jong", "Jansen", "Bakker", "Visser", "Mulder")),
    "fr": (("Pierre", "Jean", "Marc", "Philippe", "Nicolas", "Julien", "Sophie", "Isabelle", "Nathalie", "Céline",
            "Camille", "Thomas", "Antoine", "Claire", "Élodie", "Laurent"),
           ("Dubois", "Lambert", "Martin", "Dupont", "Leroy", "Moreau", "Simon", "Michel", "Lefèvre", "Fontaine",
            "Rousseau", "Girard", "Mercier", "Bernard", "Renard", "Masson")),
    "de": (("Thomas", "Michael", "Andreas", "Stefan", "Markus", "Jörg", "Frank", "Sabine", "Petra", "Claudia",
            "Katrin", "Anja", "Jens", "Uwe", "Monika", "Tobias"),
           ("Müller", "Schmidt", "Schneider", "Fischer", "Weber", "Meyer", "Wagner", "Becker", "Schulz", "Hoffmann",
            "Koch", "Richter", "Klein", "Wolf", "Schröder", "Neumann")),
    "it": (("Marco", "Luca", "Andrea", "Giuseppe", "Francesca", "Giulia", "Chiara", "Alessandro", "Paolo", "Roberto",
            "Simona", "Elena", "Matteo", "Davide", "Silvia", "Federica"),
           ("Rossi", "Russo", "Ferrari", "Esposito", "Bianchi", "Romano", "Colombo", "Ricci", "Marino", "Greco",
            "Bruno", "Gallo", "Conti", "De Luca", "Costa", "Fontana")),
    "en": (("James", "David", "Sarah", "Emma", "Paul", "Mark", "Laura", "Helen", "Chris", "Rachel", "Daniel", "Kate"),
           ("Smith", "Jones", "Taylor", "Brown", "Wilson", "Evans", "Roberts", "Walker", "Wright", "Hughes", "Green",
            "Hall")),
    "pl": (("Piotr", "Krzysztof", "Anna", "Katarzyna", "Tomasz", "Marek", "Agnieszka", "Magdalena"),
           ("Nowak", "Kowalski", "Wiśniewski", "Wójcik", "Kamiński", "Lewandowski", "Zieliński", "Szymański")),
    "es": (("Javier", "Carlos", "María", "Laura", "Pablo", "Lucía", "Sergio", "Marta"),
           ("García", "Fernández", "López", "Martínez", "Sánchez", "Pérez", "Gómez", "Ruiz")),
}

SYLLABLES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "nl": (("Vel", "Kor", "Bren", "Lin", "Oos", "Wal", "Dek", "Heir", "Mer", "Ver", "Hol", "Kem", "Bra", "Dor",
            "Har", "Lom", "Rij", "Schel", "Wes", "Noor", "Duin", "Leie", "Nete", "Rupel", "Demer", "Zwal", "Ber"),
           ("thove", "mans", "vaart", "mere", "baut", "vliet", "kamp", "dael", "berg", "veld", "laar", "hout",
            "stede", "brug", "hoeve", "wijk", "dijk", "broek", "donk", "rode")),
    "de": (("Rhein", "Hall", "Wend", "Ost", "Brenn", "Alt", "Feld", "Stein", "Wald", "Kron", "Linden", "Hoch",
            "Ems", "Ruhr", "Lipp", "Sieg", "Nidd", "Wupp", "Tann", "Eder", "Lahn", "Werra"),
           ("kamp", "busch", "inger", "feld", "mann", "hof", "bach", "stedt", "au", "werth", "wald", "heim", "rode",
            "brink", "horst", "hagen", "beck", "furt", "tal", "loh")),
    "fr": (("Bel", "Mar", "Val", "Mont", "Ros", "Lav", "Cor", "Ser", "Dom", "Ver", "Beau", "Clair", "Fon", "Gar",
            "Lor", "Saul", "Vign", "Brie", "Somm", "Ardo"),
           ("ville", "court", "lac", "mont", "fort", "val", "rive", "champ", "lieu", "nay", "ac", "ière", "ois",
            "ange", "elle", "oux", "ard", "eau", "ery", "ignac")),
    "it": (("Val", "Mon", "Ros", "Cas", "Ber", "Lom", "Ver", "Fal", "Mar", "Pol", "Bor", "Cer", "Ad", "Pi", "Tor",
            "Fer", "Gal", "Lu", "Nar", "Sab"),
           ("tana", "ello", "ini", "ardi", "etti", "one", "aro", "ese", "ucci", "ona", "ari", "elli", "oni", "ani",
            "oli", "erio", "anti", "iano", "eri", "ozzi")),
    "en": (("Ash", "Brook", "Hal", "North", "Stan", "Wex", "Carl", "Dun", "Kel", "Mor", "Pen", "Thorn", "Whit",
            "Fern", "Glen", "Hart", "Lyn", "Red", "Sel", "Ward"),
           ("ford", "field", "ton", "ley", "wood", "mere", "bridge", "gate", "well", "combe", "ham", "by", "worth",
            "stead", "holm", "dale", "bury", "wick", "shaw", "more")),
    "pl": (("Wis", "Kor", "Mal", "Gor", "Bial", "Pol", "Ost", "War", "Zab", "Lub", "Rad", "Sob"),
           ("mex", "pol", "lan", "bud", "chem", "trans", "stal", "rol", "plast", "met", "max", "ex")),
    "es": (("Val", "Ara", "Cas", "Mon", "Rio", "Sol", "Mir", "Tor", "Alc", "Ber", "Gua", "Lin"),
           ("ega", "osa", "ana", "edo", "ales", "illa", "ero", "onda", "ita", "eña", "ar", "oz")),
}

DESCRIPTORS: dict[str, dict[str, tuple[str, ...]]] = {
    "CHEMICALS": {"nl": ("Chemie", "Polymers", "Coatings"), "fr": ("Chimie", "Polymères"),
                  "de": ("Chemie", "Polymere", "Kunststoffe"), "it": ("Chimica", "Polimeri"),
                  "en": ("Chemicals", "Polymers"), "pl": ("Chemia", "Plast"), "es": ("Química", "Polímeros")},
    "FOOD": {"nl": ("Foods", "Voeding"), "fr": ("Alimentaire", "Foods"), "de": ("Lebensmittel", "Feinkost"),
             "it": ("Alimentari", "Food"), "en": ("Foods", "Food Group"), "pl": ("Food", "Żywność"),
             "es": ("Alimentación", "Foods")},
    "PAPER/PACK": {"nl": ("Verpakkingen", "Paper"), "fr": ("Emballages", "Papeterie"),
                   "de": ("Papier", "Verpackung"), "it": ("Imballaggi", "Carta"), "en": ("Packaging", "Paper"),
                   "pl": ("Opakowania", "Papier"), "es": ("Embalajes", "Papel")},
    "STEEL": {"nl": ("Staal", "Steel"), "fr": ("Aciers", "Métal"), "de": ("Stahl", "Stahlhandel"),
              "it": ("Acciai", "Siderurgica"), "en": ("Steel", "Metals"), "pl": ("Stal", "Steel"),
              "es": ("Aceros", "Metales")},
    "CONSTRUCT": {"nl": ("Bouwmaterialen", "Bouwstoffen"), "fr": ("Matériaux", "Céramiques"),
                  "de": ("Baustoffe", "Keramik"), "it": ("Ceramiche", "Laterizi"),
                  "en": ("Building Products", "Ceramics"), "pl": ("Budownictwo", "Ceramika"),
                  "es": ("Cerámicas", "Materiales")},
    "RETAIL": {"nl": ("Retail", "Distributie"), "fr": ("Distribution", "Commerce"), "de": ("Handel", "Vertrieb"),
               "it": ("Distribuzione", "Commerciale"), "en": ("Retail", "Home"), "pl": ("Handel", "Dystrybucja"),
               "es": ("Distribución", "Comercial")},
    "AGRI": {"nl": ("Agri", "Veevoeders"), "fr": ("Agri", "Engrais"), "de": ("Agrar", "Futtermittel"),
             "it": ("Agricola", "Mangimi"), "en": ("Agri", "Feeds"), "pl": ("Agro", "Pasze"), "es": ("Agro", "Piensos")},
    "AUTOMOTIVE": {"nl": ("Automotive", "Components"), "fr": ("Équipements", "Automobile"),
                   "de": ("Fahrzeugteile", "Automotive"), "it": ("Componenti", "Automotive"),
                   "en": ("Automotive", "Components"), "pl": ("Automotive", "Komponenty"),
                   "es": ("Automoción", "Componentes")},
}
BUSINESS: dict[str, tuple[str, ...]] = {
    "nl": ("Distributie", "Groothandel", "Logistiek Centrum", "Bouwcenter", "Retail DC", "Handelshuis"),
    "fr": ("Distribution", "Entrepôts", "Négoce", "Plateforme Logistique", "Grossiste", "Centrale d'Achat"),
    "de": ("Handels GmbH", "Zentrallager", "Distribution", "Baustoffhandel", "Großhandel", "Logistikzentrum"),
    "it": ("Distribuzione", "Centro Logistico", "Commerciale", "Magazzini", "Grossisti", "Supermercati DC"),
    "en": ("Distribution", "Wholesale", "Logistics Centre", "Trading", "Retail DC", "Supplies"),
    "pl": ("Dystrybucja", "Hurtownia", "Centrum Logistyczne", "Handel"),
    "es": ("Distribución", "Almacenes", "Logística", "Comercial"),
}
OPERATOR_WORDS: dict[str, tuple[str, ...]] = {
    "nl": ("Logistics", "Warehousing", "Opslag"), "fr": ("Logistique", "Entreposage"),
    "de": ("Logistik", "Lagerhaus", "Spedition"), "it": ("Logistica", "Magazzini Generali"),
    "en": ("Logistics", "Warehousing"), "pl": ("Logistyka",), "es": ("Logística",),
}
PLANT_WORDS: dict[str, tuple[str, ...]] = {
    "nl": ("Plant {n}", "Fabriek {city}", "Site {city}"), "fr": ("Usine de {city}", "Site {n}"),
    "de": ("Werk Nord", "Werk Süd", "Werk {city}", "Werk {n}"), "it": ("Stabilimento {city}", "Stabilimento {n}"),
    "en": ("Plant {n}", "{city} Works"), "pl": ("Zakład {n}",), "es": ("Planta {n}",),
}
LEGAL_FORMS: dict[str, tuple[str, ...]] = {
    "BE": ("NV", "BV"), "NL": ("BV",), "DE": ("GmbH",), "FR": ("SAS",), "IT": ("S.p.A.",), "PL": ("Sp. z o.o.",),
    "ES": ("S.L.",), "GB": ("Ltd",), "LU": ("SAS",),
}
COUNTRY_LANG = {"NL": "nl", "DE": "de", "FR": "fr", "IT": "it", "PL": "pl", "ES": "es", "GB": "en", "LU": "fr"}
WRITES = {"nl": "nl", "fr": "fr", "de": "de", "it": "it", "en": "en", "pl": "en", "es": "en"}


# --- goods and load profiles --------------------------------------------------------------------


class Template(NamedTuple):
    equipment: str
    package: str
    count: int
    weight: int
    li: str = "FTL"


@dataclass(frozen=True)
class GoodsSpec:
    name: str
    group: str
    family: str
    templates: tuple[Template, ...]


TAUT, MEGA, REEF, BOX45, COIL, WALK, TIPPER, BOX77 = EQUIPMENT


def _g(name: str, group: str, family: str, *templates: tuple[Any, ...]) -> GoodsSpec:
    return GoodsSpec(name, group, family, tuple(Template(*t) for t in templates))


GOODS: dict[str, tuple[GoodsSpec, ...]] = {
    "CHEMICALS": (
        _g("POLYPROPYLENE PP-H 450", "CHEMICALS", "granulate", (TAUT, "BIGBAG", 24, 24000), (TAUT, "PLT", 24, 24000),
           (TAUT, "BAG", 960, 24000)),
        _g("PE GRANULATE LD 2420", "CHEMICALS", "granulate", (TAUT, "BIGBAG", 24, 24000), (TAUT, "PLT", 24, 24000),
           (TAUT, "BAG", 960, 24000)),
        _g("PVC COMPOUND K67", "CHEMICALS", "granulate", (TAUT, "BIGBAG", 20, 20000), (TAUT, "PLT", 20, 20000)),
        _g("PET RESIN BOTTLE GRADE", "CHEMICALS", "granulate", (TAUT, "BIGBAG", 22, 22000),
           (BOX45, "BIGBAG", 22, 22000)),
        _g("TITANIUM DIOXIDE RUTILE", "CHEMICALS", "powder", (TAUT, "BAG", 960, 24000), (TAUT, "PLT", 24, 24000)),
        _g("IRON OXIDE PIGMENT", "CHEMICALS", "powder", (TAUT, "BAG", 800, 20000), (TAUT, "PLT", 20, 20000)),
        _g("CAUSTIC SODA 50%", "CHEMICALS", "liquid", (TAUT, "IBC", 16, 24000)),
        _g("EPOXY RESIN LIQUID", "CHEMICALS", "liquid", (TAUT, "DRUM", 80, 17600), (TAUT, "IBC", 18, 19800)),
        _g("INDUSTRIAL LUBRICANTS", "CHEMICALS", "liquid", (TAUT, "DRUM", 80, 16000), (TAUT, "IBC", 20, 18000)),
        _g("WATER-BASED ADHESIVES", "CHEMICALS", "liquid", (TAUT, "PLT", 26, 18000), (TAUT, "IBC", 20, 20000)),
    ),
    "FOOD": (
        _g("DURUM PASTA", "FOOD", "pasta", (TAUT, "PLT", 33, 22000), (MEGA, "PLT", 33, 21000), (BOX45, "PLT", 33, 22000)),
        _g("FROZEN FRIES", "FOOD", "frozen", (REEF, "PLT", 33, 21000)),
        _g("FROZEN VEGETABLES", "FOOD", "frozen", (REEF, "PLT", 33, 20000)),
        _g("CHILLED DAIRY DESSERTS", "FOOD", "chilled", (REEF, "PLT", 33, 18000)),
        _g("MILK CHOCOLATE BARS", "FOOD", "food", (REEF, "PLT", 33, 16000), (TAUT, "PLT", 33, 16000)),
        _g("CANNED TOMATOES", "FOOD", "food", (TAUT, "PLT", 26, 24000), (BOX45, "PLT", 26, 24000)),
        _g("MINERAL WATER PET", "FOOD", "drinks", (TAUT, "PLT", 26, 25000)),
        _g("BEER IN CANS", "FOOD", "drinks", (TAUT, "PLT", 26, 24000), (BOX45, "PLT", 26, 24000)),
        _g("BUTTER BISCUITS", "FOOD", "food", (MEGA, "PLT", 33, 9000), (TAUT, "PLT", 33, 9000)),
        _g("DRY PET FOOD", "FOOD", "food", (TAUT, "PLT", 33, 22000), (MEGA, "PLT", 33, 18000)),
        _g("BEET SUGAR", "FOOD", "food", (TAUT, "BIGBAG", 24, 24000), (TIPPER, "LOAD", 1, 27000)),
    ),
    "PAPER/PACK": (
        _g("PAPER REELS", "PAPER/PACK", "paper", (TAUT, "ROLL", 20, 24000), (MEGA, "ROLL", 20, 22000)),
        _g("KRAFT PAPER REELS", "PAPER/PACK", "paper", (TAUT, "ROLL", 22, 24000)),
        _g("CARDBOARD SHEETS", "PAPER/PACK", "board", (TAUT, "PLT", 26, 20000), (MEGA, "PLT", 30, 18000)),
        _g("CORRUGATED BOXES", "PAPER/PACK", "board", (MEGA, "PLT", 33, 9000), (TAUT, "PLT", 33, 8000)),
        _g("FOLDING BOXBOARD", "PAPER/PACK", "board", (TAUT, "PLT", 24, 22000)),
        _g("TISSUE PARENT REELS", "PAPER/PACK", "paper", (MEGA, "ROLL", 24, 12000)),
        _g("STRETCH FILM", "PAPER/PACK", "board", (TAUT, "PLT", 24, 18000)),
    ),
    "STEEL": (
        _g("HOT ROLLED COILS", "STEEL", "coils", (COIL, "COIL", 1, 24000), (COIL, "COIL", 2, 25000)),
        _g("COLD ROLLED COILS", "STEEL", "coils", (COIL, "COIL", 2, 24000), (COIL, "COIL", 3, 25000)),
        _g("GALVANISED COILS", "STEEL", "coils", (COIL, "COIL", 2, 24000)),
        _g("WIRE ROD COILS", "STEEL", "coils", (COIL, "COIL", 12, 25000), (TAUT, "COIL", 12, 25000)),
        _g("STEEL BEAMS HEA", "STEEL", "steel", (TAUT, "PCS", 20, 25000)),
        _g("WELDED STEEL TUBES", "STEEL", "steel", (TAUT, "PCS", 30, 22000)),
        _g("STEEL SHEETS 2MM", "STEEL", "steel", (TAUT, "PLT", 12, 24000)),
    ),
    "CONSTRUCT": (
        _g("CERAMIC WALL TILES", "CONSTRUCT", "tiles", (TAUT, "PLT", 22, 26000), (TAUT, "CRATE", 22, 26000)),
        _g("PORCELAIN STONEWARE TILES", "CONSTRUCT", "tiles", (TAUT, "PLT", 24, 26000)),
        _g("CLAY ROOF TILES", "CONSTRUCT", "tiles", (TAUT, "PLT", 24, 25000)),
        _g("FACING BRICKS", "CONSTRUCT", "building", (TAUT, "PLT", 22, 26000)),
        _g("CEMENT CEM II IN BAGS", "CONSTRUCT", "building", (TAUT, "PLT", 26, 26000)),
        _g("MINERAL WOOL PANELS", "CONSTRUCT", "building", (MEGA, "PLT", 30, 6000)),
        _g("GYPSUM PLASTERBOARD", "CONSTRUCT", "building", (TAUT, "PLT", 18, 24000)),
        _g("RIVER SAND 0/2", "CONSTRUCT", "bulk", (TIPPER, "LOAD", 1, 27000)),
        _g("CRUSHED GRAVEL 4/14", "CONSTRUCT", "bulk", (TIPPER, "LOAD", 1, 27000)),
    ),
    "RETAIL": (
        _g("GARDEN FURNITURE", "RETAIL", "furniture", (MEGA, "PLT", 33, 7000), (BOX45, "PLT", 33, 7000)),
        _g("HOUSEHOLD APPLIANCES", "RETAIL", "retail", (MEGA, "PLT", 33, 9000), (BOX45, "PLT", 33, 9000)),
        _g("TEXTILES IN CARTONS", "RETAIL", "retail", (MEGA, "PLT", 33, 6000)),
        _g("TOYS IN CARTONS", "RETAIL", "retail", (MEGA, "PLT", 33, 5000)),
        _g("DIY ARTICLES", "RETAIL", "retail", (TAUT, "PLT", 33, 12000), (MEGA, "PLT", 33, 10000)),
        _g("CITY BICYCLES", "RETAIL", "retail", (MEGA, "PCS", 160, 3500), (BOX45, "PCS", 180, 3800)),
        _g("POCKET SPRING MATTRESSES", "RETAIL", "furniture", (MEGA, "PCS", 120, 3000)),
    ),
    "AGRI": (
        _g("NPK FERTILIZER 15-15-15", "AGRI", "fertilizer", (TAUT, "BIGBAG", 24, 24000), (TIPPER, "LOAD", 1, 27000)),
        _g("COMPOUND FEED PELLETS", "AGRI", "feed", (TIPPER, "LOAD", 1, 26000), (TAUT, "BIGBAG", 24, 24000)),
        _g("WOOD PELLETS ENPLUS A1", "AGRI", "biomass", (WALK, "LOAD", 1, 24000), (TAUT, "PLT", 22, 22000)),
        _g("WOOD CHIPS G30", "AGRI", "biomass", (WALK, "LOAD", 1, 22000)),
        _g("FEED WHEAT", "AGRI", "grain", (TIPPER, "LOAD", 1, 28000), (WALK, "LOAD", 1, 27000)),
        _g("SEED POTATOES", "AGRI", "potatoes", (TAUT, "BIGBAG", 24, 24000), (REEF, "BIGBAG", 24, 24000)),
        _g("SOYBEAN MEAL", "AGRI", "feed", (TIPPER, "LOAD", 1, 27000)),
    ),
    "AUTOMOTIVE": (
        _g("CAR PARTS IN GITTERBOXES", "AUTOMOTIVE", "parts", (MEGA, "CRATE", 40, 12000), (BOX45, "CRATE", 40, 12000)),
        _g("PASSENGER CAR TYRES", "AUTOMOTIVE", "tyres", (MEGA, "PCS", 600, 5000)),
        _g("CAR SEATS", "AUTOMOTIVE", "parts", (MEGA, "CRATE", 36, 5000)),
        _g("ENGINE PARTS", "AUTOMOTIVE", "parts", (TAUT, "CRATE", 30, 14000), (BOX45, "CRATE", 30, 14000)),
        _g("GEARBOXES", "AUTOMOTIVE", "parts", (TAUT, "CRATE", 26, 16000)),
        _g("EXHAUST SYSTEMS", "AUTOMOTIVE", "parts", (MEGA, "CRATE", 30, 6000)),
    ),
}
LTL_TEMPLATES = (Template(BOX77, "PLT", 6, 3000, "LTL"), Template(TAUT, "PLT", 8, 5200, "LTL"),
                 Template(BOX77, "CRATE", 4, 1800, "LTL"), Template(TAUT, "PLT", 12, 6000, "LTL"))
# A switch a customer may make for a product, or a one-off a mail may ask for.
EQUIPMENT_SWITCH = {TAUT: MEGA, MEGA: TAUT, BOX45: TAUT, TIPPER: WALK, WALK: TIPPER, BOX77: TAUT}
EQUIPMENT_ONE_OFF = {TAUT: MEGA, MEGA: TAUT, BOX45: TAUT, COIL: TAUT, REEF: TAUT, TIPPER: WALK, WALK: TIPPER,
                     BOX77: TAUT}
RENAME_SUFFIXES = (" PREMIUM", " FSC", " BIO", " PLUS", " HQ", " EU")


@dataclass(frozen=True)
class Profile:
    """A whole load: the fields that travel together."""

    goods: str
    group: str
    equipment: str
    li: str
    package: str
    count: int
    weight: int
    ldm: Decimal

    def value(self, key: str) -> Any:
        return {
            "goods_description": self.goods, "product_group": self.group, "equipment_type": self.equipment,
            "load_indicator": self.li, "package_type": self.package, "package_count": self.count,
            "gross_weight_kg": self.weight, "loading_meters": self.ldm,
        }[key]


def loading_meters(equipment: str, li: str, package: str, count: int) -> Decimal:
    if li == "LTL":
        per = Decimal("0.4") if package in ("PLT", "CRATE") else Decimal("0.8")
        return min(Decimal("13.6"), max(Decimal("0.4"), per * count)).normalize()
    return Decimal("7.7") if equipment == BOX77 else Decimal("13.6")


def round_to(value: float, step: int) -> int:
    return max(step, round(value / step) * step)


# --- entities -----------------------------------------------------------------------------------


@dataclass
class Contact:
    name: str
    first: str
    email: str
    phone: str
    lang: str


@dataclass(eq=False)
class Operator:
    """A third-party warehouse company that stores goods for several customers."""

    key: str
    name: str
    domain: str
    lang: str
    contacts: list[Contact] = field(default_factory=list)


@dataclass(eq=False)
class Site:
    uid: int
    code: str
    name: str
    street: str
    postcode: str
    city: City
    kind: str  # plant | warehouse | consignee
    active: bool = True
    owner: str | None = None
    operator: Operator | None = None
    load_hour: time | None = None
    unload_hour: time | None = None
    alias: str | None = None
    successor: Site | None = None
    migrated_on: date | None = None
    twin_of: str | None = None
    popularity: float = 1.0
    vat: str = ""
    phone: str = ""

    def code_at(self, day: date) -> str:
        if self.successor is not None and self.migrated_on is not None and day >= self.migrated_on:
            return self.successor.code
        return self.code

    @property
    def country(self) -> str:
        return self.city.country


@dataclass(eq=False)
class CustomerGoods:
    spec: GoodsSpec
    templates: tuple[Template, ...]
    template: int
    rename: tuple[date, str] | None = None
    switch: tuple[date, str, str] | None = None  # day, old equipment, new equipment
    reweigh: tuple[date, int] | None = None  # day, new standard weight

    def name_at(self, day: date) -> str:
        return self.rename[1] if self.rename and day >= self.rename[0] else self.spec.name


@dataclass(frozen=True)
class Component:
    goods: int
    template: int
    variant: str = "std"  # std | partial | lane_weight | groupage
    ratio: float = 1.0
    delta: int = 0


@dataclass(frozen=True)
class Habit:
    kind: str  # stable | mixed
    components: tuple[Component, ...]
    weights: tuple[float, ...]


@dataclass(eq=False)
class Lane:
    customer: str
    index: int
    load: Site
    unload: Site
    habit: Habit
    created: date
    count: int = 0
    last: date | None = None
    load_rule: str | None = None  # a lane's own reference habit (desk v2)
    unload_rule: str | None = None

    def codes_at(self, day: date) -> tuple[str, str]:
        return self.load.code_at(day), self.unload.code_at(day)


@dataclass
class DriftEvent:
    customer: str
    kind: str
    field: str
    day: date
    old: str
    new: str
    goods: int | None = None


@dataclass(eq=False)
class Customer:
    code: str
    name: str
    short: str
    stem: str
    abbr: str
    country: str
    city: City
    street: str
    postcode: str
    lang: str
    email_domain: str
    tier: str  # giant | key | regular | tail | head
    group: str
    office: str
    volume: int = 0
    start: date = HISTORY_START
    end: date = HISTORY_END
    contacts: list[Contact] = field(default_factory=list)
    invoice_code: str = ""
    key_account: bool = False
    ka_from: date | None = None
    goods: list[CustomerGoods] = field(default_factory=list)
    goods_weights: list[float] = field(default_factory=list)
    ref_formats: list[str] = field(default_factory=list)
    ref_switch: tuple[date, str] | None = None
    load_rule: str = "same"
    unload_rule: str = "empty"
    pickup_format: str = "#######"
    release_format: str = "REL######"
    delivery_format: str = "80######"
    plants: list[Site] = field(default_factory=list)
    warehouses: list[Site] = field(default_factory=list)
    markets: dict[str, float] = field(default_factory=dict)
    directions: dict[str, float] = field(default_factory=dict)
    alpha: float = 1.0
    ltl: bool = False
    uses_shared: bool = False
    shared_domain: bool = False
    order_dates: list[date] = field(default_factory=list)
    lanes: list[Lane] = field(default_factory=list)
    lane_index: dict[tuple[int, int], Lane] = field(default_factory=dict)
    drift: list[DriftEvent] = field(default_factory=list)
    vat: str = ""
    phone: str = ""

    def is_key_account(self, day: date) -> bool:
        return self.key_account or (self.ka_from is not None and day >= self.ka_from)

    def ref_patterns_at(self, day: date) -> list[str]:
        return [self.ref_switch[1]] if self.ref_switch and day >= self.ref_switch[0] else self.ref_formats


@dataclass
class World:
    seed: int
    stream: str
    sites: list[Site] = field(default_factory=list)
    operators: list[Operator] = field(default_factory=list)
    customers: list[Customer] = field(default_factory=list)
    colleagues: list[Contact] = field(default_factory=list)
    drift: list[DriftEvent] = field(default_factory=list)
    used_refs: set[str] = field(default_factory=set)
    names: set[str] = field(default_factory=set)
    site_seq: dict[str, int] = field(default_factory=dict)
    seq_start: int = 1
    uid_start: int = 0
    crp_multiplier: float = 1.0
    typos: list[dict[str, str]] = field(default_factory=list)
    shared_sites: list[Site] = field(default_factory=list)
    config: Config = V1

    @property
    def ordering(self) -> list[Customer]:
        return [c for c in self.customers if c.tier != "head"]

    def customer(self, code: str) -> Customer:
        return next(c for c in self.customers if c.code == code)


# --- small builders -----------------------------------------------------------------------------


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


CREF_FORMATS = ("45########", "PO-######", "SO/{YYYY}/#####", "DEL#######", "########", "ORD-#####", "{YY}-#####",
                "B{YYYY}-####", "TR######", "4600######", "VK######", "{YYYY}######")
PICKUP_FORMATS = ("#######", "PU######", "ABH-#####", "PK########")
RELEASE_FORMATS = ("REL######", "RLS-######", "FR#######")
DELIVERY_FORMATS = ("80######", "DN#######", "LS######", "BL######")
DECOY_FORMATS = ("WH-{YY}-#####", "Q-{YYYY}-####", "C-#####", "INV{YYYY}#####", "J######", "K-####/{YY}",
                 "{YYYY}/#####", "AWB ###-########")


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


def working_days(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)
            if (start + timedelta(days=i)).weekday() < 5]


def add_working_days(day: date, n: int) -> date:
    while n > 0:
        day += timedelta(days=1)
        n -= day.weekday() < 5
    return day


def next_working_day(day: date) -> date:
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def season(day: date) -> float:
    if day.month == 8:
        return 0.7
    if (day.month == 12 and day.day >= 20) or (day.month == 1 and day.day <= 4):
        return 0.4
    return 1.0


def unique_code(prefix: str, codes: set[str]) -> str:
    for n in range(1, 100):
        if f"{prefix}{n:02d}" not in codes:
            codes.add(f"{prefix}{n:02d}")
            return f"{prefix}{n:02d}"
    raise RuntimeError(prefix)


# --- sites --------------------------------------------------------------------------------------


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


WAREHOUSE_COUNTRIES = {"BE": 0.42, "NL": 0.18, "DE": 0.16, "FR": 0.1, "IT": 0.08, "ES": 0.02, "PL": 0.02, "GB": 0.02}
CONSIGNEE_COUNTRIES = {"BE": 90, "NL": 45, "DE": 70, "FR": 60, "IT": 40, "ES": 15, "PL": 12, "GB": 12, "LU": 6}
WAREHOUSE_LABELS = (" Warehouse {n}", " Hal {n}", " DC {city}", " Terminal {n}", " Lager {n}")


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


# --- customers ----------------------------------------------------------------------------------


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


VOLUMES = {"core": {"key": (380, 680), "regular": (75, 150), "tail": (5, 30)},
           "distractor": {"key": (350, 650), "regular": (80, 180), "tail": (5, 40)},
           "v2": {"giant": (1250, 1700), "key": (240, 440), "regular": (100, 250), "tail": (5, 50)}}
GROUP_WEIGHTS = {"CHEMICALS": 0.22, "FOOD": 0.2, "PAPER/PACK": 0.1, "STEEL": 0.1, "CONSTRUCT": 0.12, "RETAIL": 0.1,
                 "AGRI": 0.08, "AUTOMOTIVE": 0.08}
KEY_GROUPS = ("CHEMICALS", "FOOD", "STEEL", "CHEMICALS", "AUTOMOTIVE", "PAPER/PACK", "CONSTRUCT", "FOOD", "RETAIL",
              "AGRI")
FOREIGN_MARKETS = {"DE": 0.25, "FR": 0.24, "NL": 0.2, "IT": 0.12, "ES": 0.06, "PL": 0.06, "GB": 0.05, "LU": 0.02}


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


def build_colleagues(world: World, rng: random.Random) -> None:
    for lang, city in (("nl", "ANR"), ("nl", "ANR"), ("en", "ANR"), ("nl", "GNK"), ("fr", "GNT"), ("nl", "GNT")):
        world.colleagues.append(person(rng, "fr" if lang == "fr" else "nl", DESK_DOMAIN, CITY_BY_CODE[city], lang))


# --- drift --------------------------------------------------------------------------------------


DRIFT_KINDS = {"goods_rename": 0.25, "equipment_switch": 0.2, "site_migration": 0.15, "weight_change": 0.2,
               "reference_format": 0.1, "department_change": 0.1}


def plan_drift(world: World, rng: random.Random, share: float = 0.3) -> None:
    eligible = [c for c in world.ordering if c.start <= world.config.drift_by and c.end == HISTORY_END and c.volume >= 15]
    keys = [c for c in eligible if c.tier == "key"]
    chosen = [c for c in eligible if c.tier == "giant"] + rng.sample(keys, k=min(4, len(keys)))
    rest = [c for c in eligible if c.tier not in ("key", "giant")]
    chosen += rng.sample(rest, k=min(len(rest), round(share * len(world.ordering)) - len(chosen)))
    window = working_days(DRIFT_FROM, DRIFT_TO)
    migrations = 0
    for cust in sorted(chosen, key=lambda c: c.code):
        kinds: list[str] = []
        while len(kinds) < (3 if cust.tier == "giant" else 1 if rng.random() < 0.65 else 2):
            kind = choose(rng, list(DRIFT_KINDS), list(DRIFT_KINDS.values()))
            if kind not in kinds:
                kinds.append(kind)
        for kind in kinds:
            event = apply_drift(world, cust, kind, rng.choice(window), rng, migrations % 2 == 0)
            if event is not None:
                migrations += kind == "site_migration"
                cust.drift.append(event)
                world.drift.append(event)


def apply_drift(world: World, cust: Customer, kind: str, day: date, rng: random.Random,
                old_active: bool) -> DriftEvent | None:
    gi = 0 if rng.random() < 0.7 else rng.randrange(len(cust.goods))
    g = cust.goods[gi]
    if kind == "goods_rename" and not g.rename:
        g.rename = (day, g.spec.name + rng.choice(RENAME_SUFFIXES))
        return DriftEvent(cust.code, kind, "goods_description", day, g.spec.name, g.rename[1], gi)
    if kind == "equipment_switch" and not g.switch and g.templates[g.template].equipment in EQUIPMENT_SWITCH:
        old = g.templates[g.template].equipment
        g.switch = (day, old, EQUIPMENT_SWITCH[old])
        return DriftEvent(cust.code, kind, "equipment_type", day, old, g.switch[2], gi)
    if kind == "weight_change" and not g.reweigh and g.templates[g.template].weight >= 4000:
        base = g.templates[g.template].weight
        new = min(28000, round_to(base * rng.choice((0.85, 0.88, 0.9, 1.08, 1.1, 1.12)), 500))
        if new != base:
            g.reweigh = (day, new)
            return DriftEvent(cust.code, kind, "gross_weight_kg", day, str(base), str(new), gi)
    if kind == "site_migration":
        plants = [p for p in cust.plants if p.successor is None]
        site = plants[0] if rng.random() < 0.7 else rng.choice(plants)
        successor = migrate(world, site, day, rng, old_active)
        return DriftEvent(cust.code, kind, "site", day, site.code, successor.code)
    if kind == "reference_format":
        cust.ref_switch = (day, rng.choice([f for f in CREF_FORMATS if f not in cust.ref_formats]))
        return DriftEvent(cust.code, kind, "customer_reference", day, cust.ref_formats[0], cust.ref_switch[1])
    if kind == "department_change" and not cust.key_account:
        cust.ka_from = day
        return DriftEvent(cust.code, kind, "department_code", day, "", "KA1")
    return None


# --- the world ----------------------------------------------------------------------------------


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
    for c in world.ordering:
        c.alpha = lane_alpha(c.volume, world.crp_multiplier, config.crp_power)
    return world


def lane_alpha(volume: int, multiplier: float, power: float) -> float:
    return multiplier * (math.sqrt(volume) if power == 0.5 else volume**power)


# --- lanes --------------------------------------------------------------------------------------


def crp_choice(rng: random.Random, counts: list[int], alpha: float) -> int:
    """-1 opens a new lane; otherwise a known lane, by how often it was used."""
    n = sum(counts)
    if not counts or rng.random() < alpha / (n + alpha):
        return -1
    return rng.choices(range(len(counts)), weights=counts, k=1)[0]


def repeat_share(world: World, multiplier: float) -> float:
    repeat = total = 0
    for c in world.ordering:
        rng = rng_for(world.seed, world.stream, "crp", c.code)
        counts: list[int] = []
        for day in c.order_dates:
            i = crp_choice(rng, counts, lane_alpha(c.volume, multiplier, world.config.crp_power))
            if i < 0:
                counts.append(1)
            else:
                counts[i] += 1
            if day >= LAST_SIX_MONTHS:
                total += 1
                repeat += i >= 0
    return repeat / total if total else 1.0


def calibrate_crp(world: World, target: float) -> float:
    lo, hi = 0.1, 8.0
    for _ in range(16):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if repeat_share(world, mid) > target else (lo, mid)
    return round((lo + hi) / 2, 4)


def site_pool(world: World, cust: Customer) -> list[Site]:
    pool = world.sites + (world.shared_sites if cust.uses_shared else [])
    return [s for s in pool if s.twin_of is None and s.active and s.kind in ("warehouse", "consignee")]


def pick_market(cust: Customer, rng: random.Random, exclude: str = "BE") -> str:
    items = [(k, v) for k, v in cust.markets.items() if k != exclude]
    return choose(rng, [k for k, _ in items], [v for _, v in items])


def pick_consignee(world: World, cust: Customer, country: str, rng: random.Random) -> Site | None:
    known = [lane.unload for lane in cust.lanes if lane.unload.kind == "consignee" and lane.unload.country == country]
    if known and rng.random() < 0.35:
        return rng.choice(known)
    pool = [s for s in site_pool(world, cust) if s.kind == "consignee" and s.country == country]
    return choose(rng, pool, [s.popularity for s in pool]) if pool else None


def pick_origin(cust: Customer, rng: random.Random) -> Site:
    home_wh = [w for w in cust.warehouses if w.country == cust.country]
    items = cust.plants + home_wh
    return choose(rng, items, [3.0 if i == 0 else 1.5 for i in range(len(cust.plants))] + [1.2] * len(home_wh))


def pick_supplier(world: World, cust: Customer, country: str, rng: random.Random) -> Site | None:
    own = [w for w in cust.warehouses if w.country == country]
    if own and rng.random() < 0.5:
        return rng.choice(own)
    pool = [s for s in site_pool(world, cust) if s.country == country]
    return choose(rng, pool, [s.popularity * (1.0 if s.kind == "consignee" else 0.4) for s in pool]) if pool else None


def pick_be_origin(world: World, cust: Customer, rng: random.Random) -> Site | None:
    be_wh = [w for w in cust.warehouses if w.country == "BE"]
    return rng.choice(be_wh) if be_wh and rng.random() < 0.75 else pick_supplier(world, cust, "BE", rng)


def pick_pair(world: World, cust: Customer, direction: str, rng: random.Random) -> tuple[Site | None, Site | None]:
    if cust.country == "BE":
        if direction == "EXP":
            return pick_origin(cust, rng), pick_consignee(world, cust, pick_market(cust, rng), rng)
        if direction == "DOM":
            return pick_origin(cust, rng), pick_consignee(world, cust, "BE", rng)
        if direction == "IMP":
            return pick_supplier(world, cust, pick_market(cust, rng), rng), pick_origin(cust, rng)
        return (pick_supplier(world, cust, pick_market(cust, rng), rng),
                pick_consignee(world, cust, pick_market(cust, rng), rng))
    if direction == "IMP":
        return pick_origin(cust, rng), pick_consignee(world, cust, "BE", rng)
    if direction == "XTR":
        country = cust.country if rng.random() < 0.15 else pick_market(cust, rng)
        return pick_origin(cust, rng), pick_consignee(world, cust, country, rng)
    if direction == "EXP":
        unload = pick_origin(cust, rng) if rng.random() < 0.6 else pick_consignee(world, cust, cust.country, rng)
        return pick_be_origin(world, cust, rng), unload
    return pick_be_origin(world, cust, rng), pick_consignee(world, cust, "BE", rng)


def make_habit(cust: Customer, rng: random.Random) -> Habit:
    main = choose(rng, list(range(len(cust.goods))), cust.goods_weights)
    g = cust.goods[main]
    r = rng.random()
    if r < 0.7 or (len(g.templates) == 1 and r < 0.85):
        mode = Component(main, g.template)
    elif r < 0.85:
        mode = Component(main, rng.choice([i for i in range(len(g.templates)) if i != g.template]))
    else:
        mode = Component(main, g.template, "lane_weight", delta=rng.choice((-4000, -2000, -1000, 1000)))
    options = [Component(i, cust.goods[i].template) for i in range(len(cust.goods)) if i != main]
    options += [Component(main, t) for t in range(len(g.templates)) if t != mode.template]
    options += [Component(main, g.template, "partial", ratio=x) for x in (0.5, 0.67, 0.75)]
    options = [o for o in options if o != mode]
    stable = rng.random() < 0.75
    p_mode = rng.uniform(0.95, 0.99) if stable else rng.uniform(0.30, 0.60)
    n_alt = (1 if rng.random() < 0.6 else 2) if stable else max(math.floor((1 - p_mode) / p_mode) + 1,
                                                                    rng.randint(2, 4))
    alts = rng.sample(options, k=min(n_alt, len(options)))
    if not alts:
        return Habit("stable", (mode,), (1.0,))
    raw = [rng.uniform(0.6, 1.0) for _ in alts]
    weights = [(1 - p_mode) * w / sum(raw) for w in raw]
    if max(weights) >= p_mode:
        weights = [(1 - p_mode) / len(alts)] * len(alts)
    return Habit("stable" if stable else "mixed", (mode, *alts), (p_mode, *weights))


def new_lane(world: World, cust: Customer, day: date, rng: random.Random, persist: bool = True) -> Lane:
    for _ in range(60):
        direction = choose(rng, list(cust.directions), list(cust.directions.values()))
        load, unload = pick_pair(world, cust, direction, rng)
        if load is None or unload is None or load is unload or (load.uid, unload.uid) in cust.lane_index:
            continue
        lane = Lane(cust.code, len(cust.lanes), load, unload, make_habit(cust, rng), day)
        if world.config.lane_rules:
            lane.load_rule, lane.unload_rule = lane_rules(cust, load, unload, rng)
        if persist:
            cust.lanes.append(lane)
            cust.lane_index[(load.uid, unload.uid)] = lane
        return lane
    return max(cust.lanes, key=lambda x: x.count)


def lane_rules(cust: Customer, load: Site, unload: Site, rng: random.Random) -> tuple[str, str]:
    """A lane's own reference habit: a warehouse hands out pickup numbers, a large DC wants a delivery number."""
    load_rule, unload_rule = cust.load_rule, cust.unload_rule
    if load.kind == "warehouse" and rng.random() < 0.7:
        load_rule = "pickup" if rng.random() < 0.7 else "release"
    elif rng.random() < 0.15:
        load_rule = choose(rng, ["same", "pickup", "prefixed", "empty", "release"], [0.40, 0.25, 0.15, 0.10, 0.10])
    if unload.kind == "consignee" and unload.popularity > 0.5 and rng.random() < 0.6:
        unload_rule = "delivery"
    elif rng.random() < 0.15:
        unload_rule = choose(rng, ["empty", "delivery", "same"], [0.5, 0.3, 0.2])
    return load_rule, unload_rule


def rules(cust: Customer, lane: Lane | None) -> tuple[str, str]:
    """The load and unload reference rule that applies on a lane."""
    if lane is None:
        return cust.load_rule, cust.unload_rule
    return lane.load_rule or cust.load_rule, lane.unload_rule or cust.unload_rule


# --- what the mail states, and the order ---------------------------------------------------------


STYLE_RATES = {"short": 0.25, "formal": 0.20, "form": 0.15, "table": 0.10, "forward": 0.12, "warehouse": 0.10,
               "quoted": 0.08}
INNER_RATES = {"short": 0.25, "formal": 0.20, "form": 0.15, "table": 0.10}
STYLE_SCALE = {"short": 0.6, "formal": 1.0, "form": 1.4, "table": 1.35, "warehouse": 1.1, "list": 0.9}
BASE_STATED = {
    "customer_reference": 0.85, "load_site": 0.85, "unload_site": 0.95, "load_date": 0.92, "unload_date": 0.45,
    "load_time": 0.35, "unload_time": 0.25, "equipment": 0.20, "load_indicator": 0.15, "goods_exact": 0.10,
    "goods_vague": 0.55, "package": 0.50, "weight": 0.60, "loading_meters": 0.10, "number_given": 0.9,
}
SCALED = ("unload_date", "load_time", "unload_time", "equipment", "load_indicator", "goods_exact", "package", "weight",
          "loading_meters")
P_DEVIATION = 0.05
DEVIATIONS = {"equipment": 0.35, "fewer": 0.30, "half": 0.20, "groupage": 0.15}
LEAD_DAYS = tuple(range(15))
LEAD_WEIGHTS = (0.08, 0.38, 0.22, 0.11, 0.06, 0.04, 0.03, 0.02, 0.015, 0.01, 0.01, 0.005, 0.005, 0.005, 0.005)


def draw_style(rng: random.Random, rates: dict[str, float] | None = None) -> tuple[str, str]:
    rates = rates or STYLE_RATES
    style = choose(rng, list(rates), list(rates.values()))
    if style in ("forward", "quoted", "quote_booking"):
        return style, choose(rng, list(INNER_RATES), list(INNER_RATES.values()))
    return style, style


@dataclass
class StatedPlan:
    style: str
    inner: str
    customer_reference: bool = True
    load_site: bool = True
    unload_site: bool = True
    load_date: bool = True
    unload_date: bool = False
    load_time: bool = False
    unload_time: bool = False
    load_reference: bool = False
    unload_reference: bool = False
    equipment: bool = False
    load_indicator: bool = False
    goods: str = "none"  # exact | vague | none
    package: bool = False
    weight: bool = False
    loading_meters: bool = False
    deviation: str | None = None


def draw_plan(rng: random.Random, style: str, inner: str, cust: Customer, lane: Lane | None = None) -> StatedPlan:
    """Which fields the mail states: the same probabilities for a history order and a test mail."""
    scale = STYLE_SCALE["warehouse" if style == "warehouse" else inner]
    load_rule, unload_rule = rules(cust, lane)

    def p(key: str) -> float:
        return min(0.98, BASE_STATED[key] * scale) if key in SCALED else BASE_STATED[key]

    plan = StatedPlan(style=style, inner=inner)
    plan.customer_reference = rng.random() < p("customer_reference")
    plan.load_site = rng.random() < p("load_site") or style == "warehouse"
    plan.unload_site = rng.random() < p("unload_site")
    plan.load_date = rng.random() < p("load_date")
    plan.unload_date = rng.random() < p("unload_date")
    plan.load_time = rng.random() < p("load_time")
    plan.unload_time = rng.random() < p("unload_time")
    plan.load_reference = rng.random() < p("number_given") and load_rule in ("pickup", "release")
    plan.unload_reference = rng.random() < p("number_given") and unload_rule == "delivery"
    plan.equipment = rng.random() < p("equipment")
    plan.load_indicator = rng.random() < p("load_indicator")
    r = rng.random()
    plan.goods = "exact" if r < p("goods_exact") else "vague" if r < p("goods_exact") + p("goods_vague") else "none"
    plan.package = rng.random() < p("package")
    plan.weight = rng.random() < p("weight")
    plan.loading_meters = rng.random() < p("loading_meters")
    if rng.random() < P_DEVIATION:
        plan.deviation = choose(rng, list(DEVIATIONS), list(DEVIATIONS.values()))
        plan.equipment = plan.equipment or plan.deviation == "equipment"
        plan.package = plan.package or plan.deviation == "fewer"
        plan.weight = plan.weight or plan.deviation in ("fewer", "half", "groupage")
        plan.load_indicator = plan.load_indicator or plan.deviation == "groupage"
    return plan


def component_profile(cust: Customer, comp: Component, day: date) -> Profile:
    g = cust.goods[comp.goods]
    tmpl = g.templates[comp.template]
    equipment = g.switch[2] if g.switch and day >= g.switch[0] and tmpl.equipment == g.switch[1] else tmpl.equipment
    weight = g.reweigh[1] if g.reweigh and day >= g.reweigh[0] and comp.template == g.template else tmpl.weight
    count, li = tmpl.count, tmpl.li
    if comp.variant == "partial":
        count = max(1, round(count * comp.ratio)) if count > 1 else 1
        weight = round_to(weight * comp.ratio, 500)
    elif comp.variant == "lane_weight":
        weight = max(2000, weight + comp.delta)
    elif comp.variant == "groupage":
        count, li, weight = max(2, count // 4), "LTL", round_to(weight * max(2, count // 4) / count, 50)
    return Profile(g.name_at(day), g.spec.group, equipment, li, tmpl.package, count, weight,
                   loading_meters(equipment, li, tmpl.package, count))


def field_distribution(cust: Customer, lane: Lane, day: date, key: str,
                       given: dict[str, str] | None = None) -> dict[str, float]:
    """The habit's spread of one field on a lane that day, narrowed by what the mail stated when it can be."""
    pairs = [(component_profile(cust, c, day), w) for c, w in zip(lane.habit.components, lane.habit.weights)]
    if given:
        kept = [(p, w) for p, w in pairs if all(canonical(p.value(k)) == v for k, v in given.items())]
        pairs = kept or pairs
    total = sum(w for _, w in pairs)
    out: dict[str, float] = {}
    for p, w in pairs:
        out[canonical(p.value(key))] = out.get(canonical(p.value(key)), 0.0) + w / total
    return out


def distribution_mode(dist: dict[str, float]) -> tuple[str, float]:
    return min(dist.items(), key=lambda kv: (-round(kv[1], 9), kv[0]))


@dataclass
class OrderDraw:
    customer: Customer
    lane: Lane
    day: date
    plan: StatedPlan
    component: int
    standard: Profile
    actual: Profile
    deviation: str | None
    load_date: date
    unload_date: date
    load_time: time | None
    unload_time: time | None
    reference: str
    pickup: str | None
    delivery: str | None
    keyed: dict[str, Any]
    order_no: str = ""


def deviate(profile: Profile, kind: str, rng: random.Random) -> Profile | None:
    p = profile
    if kind == "equipment":
        new = REEF if p.group == "FOOD" and p.equipment in (TAUT, MEGA, BOX45) else EQUIPMENT_ONE_OFF.get(p.equipment)
        if new:
            return Profile(p.goods, p.group, new, p.li, p.package, p.count, p.weight,
                           loading_meters(new, p.li, p.package, p.count))
    if kind == "fewer" and p.count >= 4:
        count = max(1, round(p.count * rng.uniform(0.45, 0.75)))
        return Profile(p.goods, p.group, p.equipment, p.li, p.package, count, round_to(p.weight * count / p.count, 10),
                       p.ldm)
    if kind == "half" and p.weight >= 8000:
        weight = round_to(p.weight * rng.uniform(0.4, 0.6), 1000)
        count = max(1, round(p.count * weight / p.weight)) if p.count > 1 else 1
        return Profile(p.goods, p.group, p.equipment, p.li, p.package, count, weight, p.ldm)
    if kind == "groupage" and p.li == "FTL" and p.package in ("PLT", "CRATE", "BIGBAG"):
        count = max(2, p.count // 4)
        return Profile(p.goods, p.group, p.equipment, "LTL", p.package, count, round_to(p.weight * count / p.count, 50),
                       loading_meters(p.equipment, "LTL", p.package, count))
    return None


def jitter(p: Profile, rng: random.Random) -> Profile:
    """What actually ships: count and weight move a little around the standard."""
    count, weight = p.count, p.weight
    if count >= 4 and rng.random() < 0.25:
        count = max(1, count - max(1, count // 20) * rng.randint(1, 4))
        weight = round_to(weight * count / p.count, 10)
    elif rng.random() < 0.5:
        weight = round_to(weight * (1 + max(-0.08, min(0.08, rng.gauss(0, 0.03)))), 10)
    return Profile(p.goods, p.group, p.equipment, p.li, p.package, count, min(weight, 29000), p.ldm)


def transit_days(load: Site, unload: Site) -> int:
    a, b = load.country, unload.country
    if a == b:
        return 0 if a in ("BE", "NL", "LU") else 1
    near = {"BE", "NL", "LU", "DE", "FR"}
    if a in near and b in near:
        return 1
    return 3 if {"ES", "IT"} & {a, b} else 2


def department(cust: Customer, load: Site, unload: Site, day: date) -> str:
    if cust.is_key_account(day):
        return "KA1"
    lb, ub = load.country == "BE", unload.country == "BE"
    return "DOM" if lb and ub else "EXP" if lb else "IMP" if ub else "XTR"


def unique_ref(world: World, pattern: str, rng: random.Random, day: date) -> str:
    for _ in range(100):
        ref = make_ref(pattern, rng, day)
        if ref not in world.used_refs:
            world.used_refs.add(ref)
            return ref
    raise RuntimeError(pattern)


def stated_time(usual: time | None, rng: random.Random, unload: bool) -> time:
    if usual is not None and rng.random() < 0.5:
        return usual
    base = usual.hour * 60 + usual.minute if usual else (8 if unload else 9) * 60
    minutes = max(5 * 60, min(17 * 60, base + rng.choice((-120, -90, -60, -30, 30, 60, 90, 120, 180, 240))))
    return time(minutes // 60, minutes % 60)


def draw_order(world: World, cust: Customer, lane: Lane, day: date, plan: StatedPlan, rng: random.Random,
               load_date: date | None = None) -> OrderDraw:
    """One order: stated fields keyed as shipped (with jitter), the rest as the lane's standard that day."""
    k = rng.choices(range(len(lane.habit.components)), weights=lane.habit.weights, k=1)[0]
    standard = component_profile(cust, lane.habit.components[k], day)
    actual, deviation = jitter(standard, rng), None
    if plan.deviation:
        changed = deviate(standard, plan.deviation, rng)
        if changed is not None:
            actual, deviation = changed, plan.deviation
    if load_date is None:
        lead = rng.choices(LEAD_DAYS, weights=LEAD_WEIGHTS, k=1)[0]
        load_date = day if lead == 0 else add_working_days(day, lead)
    unload_date = next_working_day(load_date + timedelta(days=transit_days(lane.load, lane.unload)))
    load_time = stated_time(lane.load.load_hour, rng, False)
    unload_time = stated_time(lane.unload.unload_hour, rng, True)
    load_rule, unload_rule = rules(cust, lane)
    patterns = cust.ref_patterns_at(day)
    reference = unique_ref(world, patterns[0] if len(patterns) == 1 or rng.random() < 0.7 else patterns[1], rng, day)
    pickup = None
    if load_rule in ("pickup", "release"):
        fmt = cust.pickup_format if load_rule == "pickup" else cust.release_format
        pickup = unique_ref(world, fmt, rng, day)
    delivery = unique_ref(world, cust.delivery_format, rng, day) if unload_rule == "delivery" else None
    cref = reference if plan.customer_reference else None
    load_ref = {"same": cref, "prefixed": f"{cust.abbr}-{cref}" if cref else None, "empty": None}.get(
        load_rule, pickup if plan.load_reference else None)
    unload_ref = {"same": cref, "empty": None}.get(unload_rule, delivery if plan.unload_reference else None)
    load_code, unload_code = lane.codes_at(day)
    keyed: dict[str, Any] = {
        "customer_code": cust.code,
        "invoice_party_code": cust.invoice_code,
        "customer_reference": cref,
        "office_code": cust.office,
        "department_code": department(cust, lane.load, lane.unload, day),
        "load_indicator": actual.li if plan.load_indicator else standard.li,
        "equipment_type": actual.equipment if plan.equipment else standard.equipment,
        "load_site_code": load_code,
        "load_date": load_date,
        "load_time": load_time if plan.load_time else lane.load.load_hour,
        "load_reference": load_ref,
        "unload_site_code": unload_code,
        "unload_date": unload_date,
        "unload_time": unload_time if plan.unload_time else lane.unload.unload_hour,
        "unload_reference": unload_ref,
        "goods_description": standard.goods,
        "product_group": standard.group,
        "package_type": actual.package if plan.package else standard.package,
        "package_count": actual.count if plan.package else standard.count,
        "gross_weight_kg": actual.weight if plan.weight else standard.weight,
        "loading_meters": actual.ldm if plan.loading_meters else standard.ldm,
    }
    return OrderDraw(cust, lane, day, plan, k, standard, actual, deviation, load_date, unload_date,
                     load_time if plan.load_time else None, unload_time if plan.unload_time else None, reference,
                     pickup, delivery, keyed)


# --- the history ---------------------------------------------------------------------------------


def simulate_customer(world: World, cust: Customer) -> list[OrderDraw]:
    rng_crp = rng_for(world.seed, world.stream, "crp", cust.code)
    rng_lane = rng_for(world.seed, world.stream, "newlane", cust.code)
    rng_order = rng_for(world.seed, world.stream, "orders", cust.code)
    out = []
    for day in cust.order_dates:
        i = crp_choice(rng_crp, [lane.count for lane in cust.lanes], cust.alpha)
        lane = new_lane(world, cust, day, rng_lane) if i < 0 else cust.lanes[i]
        style, inner = draw_style(rng_order, world.config.style_rates())
        draw = draw_order(world, cust, lane, day, draw_plan(rng_order, style, inner, cust, lane), rng_order)
        lane.count += 1
        lane.last = day
        out.append(draw)
    return out


def simulate_history(world: World, first_number: int, typo_rate: float = 0.005) -> list[OrderDraw]:
    orders = [o for cust in world.ordering for o in simulate_customer(world, cust)]
    orders.sort(key=lambda o: (o.day, o.customer.code, o.reference))
    for n, order in enumerate(orders):
        order.order_no = f"SF{first_number + n}"
    add_typos(world, orders, typo_rate)
    return orders


TYPO_FIELDS = {"goods": "goods_description", "weight": "gross_weight_kg", "reference": "customer_reference"}


def add_typos(world: World, orders: list[OrderDraw], rate: float) -> None:
    rng = rng_for(world.seed, world.stream, "typos")
    renamed = {(e.customer, v) for e in world.drift if e.kind == "goods_rename" for v in (e.old, e.new)}
    for order in orders:
        if rng.random() >= rate:
            continue
        row = order.keyed
        kind = choose(rng, ["goods", "weight", "reference"], [0.6, 0.25, 0.15])
        key = TYPO_FIELDS[kind]
        before = row[key]
        if kind == "goods" and (order.customer.code, before) not in renamed:
            row[key] = misspell(before, rng)
        elif kind == "weight" and before >= 10000 and before % 10 == 0:
            row[key] = before // 10
        elif kind == "reference" and before:
            row[key] = swap_digits(before, rng)
        if row[key] != before:
            world.typos.append({"order_no": order.order_no, "field": key, "intended": str(before),
                                "keyed": str(row[key])})


def misspell(text: str, rng: random.Random) -> str:
    letters = [i for i, c in enumerate(text) if c.isalpha()]
    i = rng.choice(letters[1:-1])
    r = rng.random()
    if r < 0.4:
        return text[:i] + text[i + 1:]
    if r < 0.7 and text[i + 1:i + 2].isalpha() and text[i + 1] != text[i]:
        return text[:i] + text[i + 1] + text[i] + text[i + 2:]
    return text[:i] + text[i] + text[i:]


def swap_digits(text: str, rng: random.Random) -> str:
    spots = [i for i in range(len(text) - 1) if text[i].isdigit() and text[i + 1].isdigit() and text[i] != text[i + 1]]
    if not spots:
        return text
    i = rng.choice(spots)
    return text[:i] + text[i + 1] + text[i] + text[i + 2:]


# --- the distractor desk ------------------------------------------------------------------------


def build_distractors(core: World) -> World:
    """200 more customers from their own seed stream; they share stems, domains and sites with the core."""
    world = World(seed=core.seed, stream="distractor", seq_start=501, uid_start=100_000)
    world.used_refs = set(core.used_refs)
    world.names = set(core.names)
    world.shared_sites = [s for s in core.sites if s.kind in ("warehouse", "consignee")]
    world.site_seq = {}
    rng = rng_for(core.seed, "distractor", "world")
    taken = {fold(c.stem).lower() for c in core.customers}
    taken |= {fold(s.name.split()[0]).lower() for s in core.sites}
    codes = {c.code for c in core.customers}
    build_operators(world, rng, taken, 12)
    build_consignees(world, rng, taken, 0.8)
    create_customers(world, rng, taken, codes)
    ordering = world.ordering
    shuffled = rng.sample(ordering, k=len(ordering))
    n = len(shuffled)
    core_ordering = core.ordering
    for cust in shuffled[: n // 5]:
        donor = rng.choice(core_ordering)
        rename_stem(world, cust, donor.stem, codes, rng)
    for cust in shuffled[n // 5: n // 5 + n // 10]:
        set_domain(cust, rng.choice(core_ordering).email_domain)
    for cust in rng.sample(ordering, k=round(0.4 * n)):
        cust.uses_shared = True
    own_wh = [s for s in world.sites if s.kind == "warehouse"]
    core_wh = [s for s in world.shared_sites if s.kind == "warehouse" and s.twin_of is None and s.active]
    for cust in ordering:
        cust.invoice_code = cust.code
        equip(world, cust, core_wh + own_wh if cust.uses_shared else own_wh)
    world.crp_multiplier = core.crp_multiplier
    for c in ordering:
        c.alpha = world.crp_multiplier * math.sqrt(c.volume)
    return world
