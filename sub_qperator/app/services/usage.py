"""What the readings cost: the budget that holds a call back, and the totals of the usage ledger."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from sub_qperator.app.models import RunRecord
from sub_qperator.app.repositories.runs import RunRepo
from sub_qperator.app.schemas import BudgetOut, UsageDay, UsageSummary
from sub_qperator.engine.limits import BudgetGuard


class Budget:
    """The engine's budget guard under the cap the settings hold."""

    def __init__(self, ledger: Path, *, free: bool, cap: Callable[[], float]) -> None:
        self._cap = cap
        self._guard = BudgetGuard(ledger, cap_usd=Decimal(str(cap())), free=free)

    @property
    def free(self) -> bool:
        return self._guard.free

    def guard(self) -> BudgetGuard:
        """The guard, capped by the settings as they are now."""
        self._guard.cap_usd = Decimal(str(self._cap()))
        return self._guard

    def record(self, entry: dict[str, Any]) -> None:
        self._guard.record(entry)

    def status(self) -> BudgetOut:
        return BudgetOut(cap=self._cap(), spent=float(self._guard.spent()), free=self.free)


class UsageService:
    def __init__(self, runs: RunRepo) -> None:
        self.runs = runs

    def summary(self) -> UsageSummary:
        runs = self.runs.all()
        reads = [r for r in runs if r.purpose == "read"]
        done = [r for r in reads if r.ok]
        days: dict[date, list[RunRecord]] = defaultdict(list)
        for run in reads:
            days[run.started_at.date()].append(run)
        prompt = sum(r.prompt_tokens for r in done)
        return UsageSummary(
            calls=len(reads),
            failed_calls=len(reads) - len(done),
            replayed_calls=sum(r.replayed for r in reads),
            triage_calls=len(runs) - len(reads),
            spent_list_price=round(sum(r.cost_usd for r in reads), 6),
            live_spent_usd=round(sum(r.cost_usd for r in reads if not r.replayed), 6),
            cached_share=round(sum(r.cached_tokens for r in done) / prompt, 4) if prompt else 0.0,
            mean_latency_s=round(sum(r.latency_ms for r in done) / len(done) / 1000, 2) if done else 0.0,
            by_day=[
                UsageDay(day=day, calls=len(items), cost_usd=round(sum(r.cost_usd for r in items), 6),
                         prompt_tokens=sum(r.prompt_tokens for r in items),
                         cached_tokens=sum(r.cached_tokens for r in items))
                for day, items in sorted(days.items())
            ],
        )
