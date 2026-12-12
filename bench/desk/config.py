"""What sets one desk apart, the dates of its history, and the desk's own identity."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta, timezone

HISTORY_START = date(2025, 6, 1)
HISTORY_END = date(2026, 11, 30)
DRIFT_FROM = date(2026, 4, 30)  # 7 months before the history ends
DRIFT_TO = date(2026, 9, 30)  # 2 months before
LAST_SIX_MONTHS = date(2026, 6, 1)
STYLE_RATES = {"short": 0.25, "formal": 0.20, "form": 0.15, "table": 0.10, "forward": 0.12, "warehouse": 0.10,
               "quoted": 0.08}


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
TZ = timezone(timedelta(hours=1))  # the desk's clock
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
