"""What a test mail should come out as. Written by the generator, read by the scorer.

Expected values are canonical strings (the same wire forms Savant writes, "" for empty); the scorer
types them through ``sub_qperator.fieldtypes.parse`` with the profile, so truth and answer are compared
as dates, integers and decimals, never as text prefixes.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Basis = Literal["mail", "habit", "rule", "directory", "notice", "none"]
Split = Literal["dev", "test"]

CHALLENGES = (
    "sender_not_customer",   # the envelope domain is not the customer's
    "principal_unnamed",     # ...and the customer's name and domain appear nowhere in the mail
    "drifted_habit",         # a drift event changed an unstated field; the new value differs from the all-history mode
    "new_lane",              # the customer never used this (load, unload) pair
    "old_lane",              # known lane, no order on it in the last 60 days
    "ambiguous_site",        # the mail's place wording fits two or more sites; the history uses one
    "mail_overrides_habit",  # a stated value differs from the lane's current habit
    "reference_shape",       # two or more reference-like numbers; the right one is picked by the customer's format
    "quoted_stale_order",    # a quoted older order carries other dates and references; the newest message wins
    "relative_date",         # the date is written relative to the mail ("tomorrow", "Monday")
    "date_is_week",          # only a week or "asap" is given: the date stays empty
    "pdf_only",              # the order's details are only in a PDF attachment
    "unseen_template",       # the mail's style or phrasing never occurs in the dev set
)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FieldTruth(Strict):
    expected: str
    basis: Basis
    stated: bool
    surface: str = ""


class TruthRecord(Strict):
    mail_id: str
    split: Split
    booster: bool = False
    received_at: datetime
    sender: str
    customer_code: str
    lane: tuple[str, str]
    style: str
    language: str
    template_ids: list[str] = Field(default_factory=list)
    has_pdf: bool = False
    fields: dict[str, FieldTruth]
    challenges: list[str] = Field(default_factory=list)
    challenge_detail: dict[str, Any] = Field(default_factory=dict)
    order_index: int = 0
    order_count: int = 1


def load_truth(path: Path) -> list[TruthRecord]:
    """One mail's orders: a file holds one record (desk v1) or a list of them (desk v2)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    return [TruthRecord.model_validate(d) for d in (data if isinstance(data, list) else [data])]


def load_truths(folder: Path) -> list[TruthRecord]:
    return [t for p in sorted(folder.glob("*.json")) for t in load_truth(p)]
