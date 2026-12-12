"""The two benchmark desks: each split's dates, sizes and quotas, the seed, and whether distractors come along."""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date

from bench.desk.config import V1, V2, Config
from bench.mailgen.lexicon import Picker

HARD = ("sender_not_customer", "principal_unnamed", "drifted_habit", "new_lane", "old_lane", "ambiguous_site",
        "mail_overrides_habit")


@dataclass(frozen=True)
class SplitPlan:
    name: str
    first: date
    last: date
    natural: int
    boosters: int
    minimum: int  # mails, at least, with each HARD tag
    pool: int
    principals: int = 0  # minimum mails that list several principals
    lists: float = 0.0  # share of the natural mails that list several loads
    quotes: int = 0  # natural mails, at least, where a quote turns into a booking

    def picker(self, rng: random.Random) -> Picker:
        """A test mail draws on the held-out phrases three times in ten."""
        return Picker(rng, unseen=self.name == "test" and rng.random() < 0.3)


SPLITS = (SplitPlan("dev", date(2026, 12, 1), date(2026, 12, 3), 30, 10, 4, 600),
          SplitPlan("test", date(2026, 12, 4), date(2026, 12, 11), 90, 30, 15, 2000))
V2_SPLITS = (SplitPlan("dev", date(2026, 12, 1), date(2026, 12, 3), 22, 8, 3, 300, 3, 0.25, 1),
             SplitPlan("test", date(2026, 12, 4), date(2026, 12, 11), 60, 20, 10, 900, 3, 0.25, 2))


@dataclass(frozen=True)
class Setup:
    config: Config
    splits: tuple[SplitPlan, ...]
    seed: int
    distractors: bool


SETUPS = {"v1": Setup(V1, SPLITS, 7, True), "v2": Setup(V2, V2_SPLITS, 11, False)}
