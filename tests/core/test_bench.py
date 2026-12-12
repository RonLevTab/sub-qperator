from __future__ import annotations

from datetime import date, time
from decimal import Decimal

import pytest

from bench.score import verdict
from bench.stats import bootstrap, mcnemar_exact, wilson


@pytest.mark.parametrize(
    ("key", "got", "want", "expected"),
    [
        ("customer_code", None, None, "NA"),
        ("customer_code", "ACME01", None, "SPURIOUS"),
        ("customer_code", None, "ACME01", "MISS"),
        ("customer_code", "acme01 ", "ACME01", "OK"),
        ("customer_code", "ACME02", "ACME01", "WRONG"),
        ("load_indicator", "ftl", "FTL", "OK"),
        ("load_indicator", "LTL", "FTL", "WRONG"),
        ("customer_reference", "po-12/34", "PO 1234", "OK"),
        ("customer_reference", "0042", "42", "OK"),
        ("customer_reference", "ABC-123-PO", "PO 123 ABC", "NEAR"),
        ("customer_reference", "PO-124", "PO-123", "WRONG"),
        ("loading_meters", Decimal("13.62"), Decimal("13.6"), "OK"),
        ("loading_meters", Decimal("13.65"), Decimal("13.6"), "OK"),
        ("loading_meters", Decimal("13.7"), Decimal("13.6"), "WRONG"),
        ("goods_description", "Steel-coils", "steel coils", "OK"),
        ("goods_description", "Steel coils", "steel coil", "NEAR"),
        ("goods_description", "Paper rolls", "steel coils", "WRONG"),
        ("load_date", date(2026, 12, 8), date(2026, 12, 8), "OK"),
        ("load_date", date(2026, 12, 9), date(2026, 12, 8), "WRONG"),
        ("load_date", date(2026, 12, 8), None, "SPURIOUS"),
        ("load_time", time(8, 0), time(8, 0), "OK"),
        ("load_time", time(8, 30), time(8, 0), "WRONG"),
        ("package_count", 33, 33, "OK"),
        ("package_count", 32, 33, "WRONG"),
        ("gross_weight_kg", 24000, 24000, "OK"),
        ("gross_weight_kg", 23999, 24000, "WRONG"),
    ],
)
def test_verdict(profile, key, got, want, expected: str) -> None:
    assert verdict(profile.field(key), got, want) == expected


def test_wilson_known_value() -> None:
    lo, hi = wilson(8, 10)
    assert lo == pytest.approx(0.4902, abs=1e-4)
    assert hi == pytest.approx(0.9433, abs=1e-4)
    assert wilson(0, 0) == (0.0, 0.0)
    assert wilson(10, 10)[1] == 1.0


@pytest.mark.parametrize(("b", "c", "p"), [(0, 0, 1.0), (0, 6, 0.03125), (6, 0, 0.03125), (3, 3, 1.0), (1, 4, 0.375)])
def test_mcnemar_exact(b: int, c: int, p: float) -> None:
    assert mcnemar_exact(b, c) == pytest.approx(p)


def test_bootstrap_is_deterministic() -> None:
    values = {f"m{i}": float(i % 3) for i in range(30)}
    stat = lambda sample: sum(values[u] for u in sample) / len(sample)
    first = bootstrap(list(values), stat, seed=11)
    assert first == bootstrap(list(values), stat, seed=11)
    lo, hi = first
    assert 0.0 <= lo <= stat(list(values)) <= hi <= 2.0
    assert bootstrap(list(values), stat, draws=200, seed=11) == bootstrap(list(values), stat, draws=200)


def test_bootstrap_constant_statistic() -> None:
    assert bootstrap(["a", "b", "c"], lambda s: 0.5) == (0.5, 0.5)
