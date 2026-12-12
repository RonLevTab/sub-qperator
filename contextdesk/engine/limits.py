"""Stay inside SubQ's limits and the budget.

Measured on 12 Dec 2026: four 1.16M-token requests run at once; a fifth is refused with
"Concurrent input tokens limit exceeded", cached tokens included. So requests wait at a gate sized
in input tokens (5M less a margin), not only in request count.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

CHARS_PER_TOKEN = 1.77


def estimate_tokens(chars: int, ratio: float = CHARS_PER_TOKEN) -> int:
    return int(chars / ratio * 1.03) + 2000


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

    @property
    def in_flight(self) -> tuple[int, int]:
        with self._cond:
            return self._requests, self._tokens


class BudgetExceeded(RuntimeError):
    pass


@dataclass
class BudgetGuard:
    """A ledger of every call at list price, and a cap that refuses a call whose worst case would pass it.
    While the API is free (``free``), calls are recorded but do not count against the cap."""

    ledger: Path
    cap_usd: Decimal = Decimal(15)
    free: bool = False

    def __post_init__(self) -> None:
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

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

    def check(self, worst_case_usd: Decimal) -> None:
        if self.free:
            return
        with self._lock:
            spent = self.spent()
            if spent + worst_case_usd > self.cap_usd:
                raise BudgetExceeded(f"spent {spent} of {self.cap_usd}; this call could cost {worst_case_usd}")

    def record(self, entry: dict[str, Any]) -> None:
        entry = {**entry, "free": self.free, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        with self._lock, self.ledger.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, default=str) + "\n")
