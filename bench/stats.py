"""Intervals and paired tests. The unit is the mail: one order per mail."""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence


def wilson(k: float, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def bootstrap(
    units: Sequence[str],
    statistic: Callable[[list[str]], float],
    draws: int = 2000,
    seed: int = 11,
) -> tuple[float, float]:
    """Percentile interval of ``statistic`` over resamples of whole mails."""
    rng = random.Random(seed)
    values = []
    pool = list(units)
    for _ in range(draws):
        sample = [pool[rng.randrange(len(pool))] for _ in pool]
        values.append(statistic(sample))
    values.sort()
    return (values[int(0.025 * draws)], values[int(0.975 * draws) - 1])


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact p-value for b discordant pairs one way and c the other."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2**n
    return min(1.0, 2 * tail)
