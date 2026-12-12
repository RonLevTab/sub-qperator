"""A candidate mail and its orders, as a split picks from them."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from bench.truth import CHALLENGES, FieldTruth

TAGS = (*CHALLENGES, "multi_load", "multi_principal", "big_customer")


@dataclass
class Part:
    """One order of a mail."""

    customer: str
    lane: tuple[str, str]
    fields: dict[str, FieldTruth]
    tags: list[str]
    detail: dict[str, Any]
    modes: dict[str, Any]
    new_lane: dict[str, Any] | None


@dataclass
class Candidate:
    split: str
    index: int
    received: datetime
    style: str
    lang: str
    sender: str
    eml: dict[str, Any]
    parts: list[Part]
    template_ids: list[str]
    has_pdf: bool = False
    mail_id: str = ""
    booster: bool = False

    @property
    def tags(self) -> list[str]:
        found = {t for part in self.parts for t in part.tags}
        return [t for t in TAGS if t in found]


def with_tags(tags: list[str], extra: set[str]) -> list[str]:
    return [t for t in TAGS if t in tags or t in extra]
