"""Working days, the season's pace of orders, and the transit days between two countries."""

from __future__ import annotations

from datetime import date, timedelta

from bench.desk.entities import Site


def working_days(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)
            if (start + timedelta(days=i)).weekday() < 5]


def add_working_days(day: date, n: int) -> date:
    while n > 0:
        day += timedelta(days=1)
        n -= day.weekday() < 5
    return day


def next_working_day(day: date) -> date:
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def season(day: date) -> float:
    if day.month == 8:
        return 0.7
    if (day.month == 12 and day.day >= 20) or (day.month == 1 and day.day <= 4):
        return 0.4
    return 1.0


def transit_days(load: Site, unload: Site) -> int:
    a, b = load.country, unload.country
    if a == b:
        return 0 if a in ("BE", "NL", "LU") else 1
    near = {"BE", "NL", "LU", "DE", "FR"}
    if a in near and b in near:
        return 1
    return 3 if {"ES", "IT"} & {a, b} else 2
