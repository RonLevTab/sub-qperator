"""Find a quote in the mail: the one matcher behind the checks and the review page's highlights."""

from __future__ import annotations

import re
import unicodedata

_STRIP = " \t\r\n\"'“”‘’«»…."


def _normalised(text: str) -> tuple[str, list[int]]:
    """Text folded for matching (case, spacing, compatibility forms) and, per folded char, its index."""
    out: list[str] = []
    index: list[int] = []
    previous_space = False
    for i, ch in enumerate(text):
        ch = unicodedata.normalize("NFKC", ch)
        if not ch:
            continue
        if ch.isspace():
            if previous_space or not out:
                continue
            out.append(" ")
            index.append(i)
            previous_space = True
            continue
        previous_space = False
        lower = ch.lower()
        for c in lower if len(lower) == len(ch) else ch:
            out.append(c)
            index.append(i)
    return "".join(out), index


def find_quote(quote: str, text: str) -> tuple[int, int] | None:
    """The span of ``quote`` in ``text``, tolerant of case, spacing and quote marks; None if absent."""
    q = quote.strip(_STRIP)
    if not q:
        return None
    folded_text, index = _normalised(text)
    folded_quote, _ = _normalised(q)
    folded_quote = folded_quote.strip()
    if not folded_quote:
        return None
    at = folded_text.find(folded_quote)
    if at < 0:
        return None
    end = at + len(folded_quote) - 1
    return index[at], index[end] + 1


def ref_shape(value: str) -> str:
    """The shape of a reference: digits as 9, letters as A, the rest kept ("PO-2025-0042" is "AA-9999-9999")."""
    return re.sub(r"[A-Za-z]", "A", re.sub(r"\d", "9", value.strip()))
