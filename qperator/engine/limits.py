"""Stay inside SubQ's limits and the budget.

Measured on 12 Dec 2026: four 1.16M-token requests run at once; a fifth is refused with
"Concurrent input tokens limit exceeded", cached tokens included. So requests wait at a gate sized
in input tokens (5M less a margin), not only in request count.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

CHARS_PER_TOKEN = 1.77
BYTES_PER_FILE_TOKEN = 3
MAX_OUTPUT_TOKENS = 40_000  # SubQ answered no whole-desk call capped at 44k or 48k on 12 Dec; no answer seen passed 28k
PRICES = {"input": Decimal("0.10"), "cached": Decimal("0.01"), "output": Decimal("0.50")}


def estimate_tokens(chars: int, ratio: float = CHARS_PER_TOKEN) -> int:
    return int(chars / ratio * 1.03) + 2000


def cost_usd(usage: dict[str, int], prices: dict[str, Decimal] = PRICES) -> Decimal:
    """List price of one call: uncached input, cached input and output (reasoning bills as output)."""
    prompt = usage.get("prompt_tokens", 0)
    cached = min(usage.get("cached_tokens", 0), prompt)
    output = usage.get("completion_tokens", 0)
    total = (prompt - cached) * prices["input"] + cached * prices["cached"] + output * prices["output"]
    return (total / Decimal(1_000_000)).quantize(Decimal("0.000001"))


def worst_case_usd(tokens: int) -> Decimal:
    """What a call could cost: no input cached, the longest answer."""
    return cost_usd({"prompt_tokens": tokens, "completion_tokens": MAX_OUTPUT_TOKENS})


class TokenGate:
    """At most ``max_requests`` in flight and at most ``max_tokens`` input tokens in flight.
    A request larger than the whole budget still runs, alone."""

    def __init__(self, max_tokens: int = 4_700_000, max_requests: int = 10) -> None:
        self.max_tokens = max_tokens
        self.max_requests = max_requests
        self._tokens = 0
        self._requests = 0
        self._cond = threading.Condition()

    def acquire(self, tokens: int) -> None:
        with self._cond:
            while self._requests >= self.max_requests or (
                self._requests > 0 and self._tokens + tokens > self.max_tokens
            ):
                self._cond.wait()
            self._tokens += tokens
            self._requests += 1

    def release(self, tokens: int) -> None:
        with self._cond:
            self._tokens -= tokens
            self._requests -= 1
            self._cond.notify_all()

    @contextmanager
    def held(self, tokens: int) -> Iterator[None]:
        self.acquire(tokens)
        try:
            yield
        finally:
            self.release(tokens)

    @property
    def in_flight(self) -> tuple[int, int]:
        with self._cond:
            return self._requests, self._tokens


class BudgetExceeded(RuntimeError):
    pass


@dataclass
class BudgetGuard:
    """A ledger of every call at list price, and a cap that refuses a call whose worst case, with the worst
    cases of the calls in flight, would pass it. While the API is free (``free``), nothing is refused and
    calls are recorded but do not count against the cap."""

    ledger: Path
    cap_usd: Decimal = Decimal(15)
    free: bool = False

    def __post_init__(self) -> None:
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._reserved = Decimal(0)

    def spent(self) -> Decimal:
        if not self.ledger.exists():
            return Decimal(0)
        total = Decimal(0)
        for line in self.ledger.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                if not row.get("free"):
                    total += Decimal(str(row.get("cost_usd", 0)))
        return total

    def reserve(self, worst_case: Decimal) -> None:
        with self._lock:
            if not self.free:
                spent = self.spent()
                if spent + self._reserved + worst_case > self.cap_usd:
                    raise BudgetExceeded(f"spent {spent} of {self.cap_usd}; this call could cost {worst_case}, "
                                         f"the calls in flight {self._reserved}")
            self._reserved += worst_case

    def release(self, worst_case: Decimal) -> None:
        with self._lock:
            self._reserved -= worst_case

    @contextmanager
    def reserved(self, worst_case: Decimal) -> Iterator[None]:
        self.reserve(worst_case)
        try:
            yield
        finally:
            self.release(worst_case)

    def record(self, entry: dict[str, Any]) -> None:
        entry = {**entry, "free": self.free, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        with self._lock, self.ledger.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, default=str) + "\n")
