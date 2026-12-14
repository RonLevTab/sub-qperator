from __future__ import annotations

import json
import threading
import time
from decimal import Decimal

import pytest

from sub_qperator.engine.limits import BudgetExceeded, BudgetGuard, TokenGate, estimate_tokens, worst_case_usd


def _run(gate: TokenGate, sizes: list[int]) -> tuple[int, int]:
    peak = [0, 0]
    lock = threading.Lock()

    def work(tokens: int) -> None:
        gate.acquire(tokens)
        try:
            with lock:
                requests, held = gate.in_flight
                peak[0], peak[1] = max(peak[0], requests), max(peak[1], held)
            time.sleep(0.02)
        finally:
            gate.release(tokens)

    threads = [threading.Thread(target=work, args=(n,)) for n in sizes]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    assert not any(t.is_alive() for t in threads)
    assert gate.in_flight == (0, 0)
    return peak[0], peak[1]


def test_gate_caps_requests() -> None:
    requests, tokens = _run(TokenGate(max_tokens=10_000, max_requests=2), [10] * 10)
    assert requests == 2
    assert tokens <= 20


def test_gate_caps_tokens() -> None:
    requests, tokens = _run(TokenGate(max_tokens=100, max_requests=10), [60] * 6)
    assert requests == 1
    assert tokens == 60


def test_gate_mixed_sizes() -> None:
    requests, tokens = _run(TokenGate(max_tokens=100, max_requests=3), [50, 30, 20, 70, 10, 40, 60, 25])
    assert requests <= 3
    assert tokens <= 100


def test_oversized_request_runs_alone() -> None:
    gate = TokenGate(max_tokens=100, max_requests=5)
    gate.acquire(500)
    assert gate.in_flight == (1, 500)
    entered = threading.Event()

    def small() -> None:
        gate.acquire(10)
        entered.set()
        gate.release(10)

    t = threading.Thread(target=small)
    t.start()
    assert not entered.wait(0.1)
    gate.release(500)
    assert entered.wait(2)
    t.join(2)


def test_estimate_tokens() -> None:
    assert estimate_tokens(0) == 2000
    assert estimate_tokens(1770) == 3030
    assert estimate_tokens(1000, ratio=1.0) == 3030


def test_budget_raises_over_cap(tmp_path) -> None:
    guard = BudgetGuard(ledger=tmp_path / "ledger" / "calls.jsonl", cap_usd=Decimal(1))
    guard.record({"cost_usd": "0.70"})
    with guard.reserved(Decimal("0.30")):
        pass
    with pytest.raises(BudgetExceeded):
        guard.reserve(Decimal("0.31"))


def test_calls_in_flight_count_against_the_cap_until_released(tmp_path) -> None:
    guard = BudgetGuard(ledger=tmp_path / "calls.jsonl", cap_usd=Decimal(1))
    guard.reserve(Decimal("0.60"))
    with pytest.raises(BudgetExceeded, match="in flight 0.60"):
        guard.reserve(Decimal("0.50"))
    guard.release(Decimal("0.60"))
    guard.reserve(Decimal("0.50"))


def test_budget_free_is_noop_and_not_counted(tmp_path) -> None:
    ledger = tmp_path / "calls.jsonl"
    free = BudgetGuard(ledger=ledger, cap_usd=Decimal(1), free=True)
    free.record({"cost_usd": "5"})
    with free.reserved(Decimal(100)):
        pass
    paid = BudgetGuard(ledger=ledger, cap_usd=Decimal(1))
    assert paid.spent() == Decimal(0)


def test_the_worst_case_is_uncached_input_and_the_longest_answer() -> None:
    assert worst_case_usd(1_000_000) == Decimal("0.120000")


def test_budget_record_appends_json_lines(tmp_path) -> None:
    ledger = tmp_path / "calls.jsonl"
    guard = BudgetGuard(ledger=ledger)
    assert guard.spent() == Decimal(0)
    guard.record({"mail": "m1", "cost_usd": Decimal("0.25")})
    guard.record({"mail": "m2", "cost_usd": 0.5})
    lines = ledger.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    first = json.loads(lines[0])
    assert first["mail"] == "m1" and first["free"] is False and "at" in first
    assert guard.spent() == Decimal("0.75")
