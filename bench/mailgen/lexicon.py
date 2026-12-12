"""Per-language phrase banks: every entry has a stable id, and a quarter of each category is held out for test."""

from __future__ import annotations

import hashlib
import random
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

LEXICON_DIR = Path(__file__).parent / "lexicon"
LANGS = ("en", "nl", "de", "fr", "it")
TEST_ONLY_SHARE = 0.25


def _cat_id(category: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", category.lower()).strip("-")


class Lexicon:
    def __init__(self, lang: str, data: dict[str, Any]):
        self.lang = lang
        self.calendar: dict[str, Any] = data["calendar"]
        self.entries: dict[str, list[tuple[str, str]]] = {}
        for category, items in data["phrases"].items():
            self._add(category, items)
        for group, sub in data["vocab"].items():
            for key, items in sub.items():
                self._add(f"{group}/{key}", items)
        self.test_only = {i for c in self.entries for i in held_out([e[0] for e in self.entries[c]])}

    def _add(self, category: str, items: list[str]) -> None:
        self.entries[category] = [(f"{self.lang}.{_cat_id(category)}.{n + 1}", str(t)) for n, t in enumerate(items)]


def held_out(ids: list[str]) -> list[str]:
    k = int(len(ids) * TEST_ONLY_SHARE)
    return sorted(ids, key=lambda i: hashlib.sha256(i.encode("utf-8")).hexdigest())[:k]


def load_lexicons() -> dict[str, Lexicon]:
    return {lang: Lexicon(lang, yaml.safe_load((LEXICON_DIR / f"{lang}.yaml").read_text(encoding="utf-8")))
            for lang in LANGS}


@dataclass
class Picker:
    """Draws phrases for one mail and remembers which ids it used."""

    rng: random.Random
    unseen: bool = False
    used: list[str] = field(default_factory=list)

    def __call__(self, lex: Lexicon, category: str) -> str:
        entries = lex.entries[category]
        pool = entries if self.unseen else [e for e in entries if e[0] not in lex.test_only]
        ident, text = self.rng.choice(pool)
        self.used.append(ident)
        return text
