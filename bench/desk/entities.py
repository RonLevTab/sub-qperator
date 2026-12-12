"""The world's records: cities, goods, load shapes, sites, customers, lanes, drift events and the world itself."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, time
from decimal import Decimal
from typing import Any, NamedTuple

from bench.desk.config import HISTORY_END, HISTORY_START, V1, Config

SHAPE_FIELDS = ("goods_description", "product_group", "equipment_type", "load_indicator", "package_type",
                "package_count", "gross_weight_kg", "loading_meters")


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


@dataclass(frozen=True)
class LoadShape:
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
