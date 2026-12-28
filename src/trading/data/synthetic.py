"""Invented prices for the example and the tests. They say nothing about any real market."""

import math
import random
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal


@dataclass(frozen=True)
class DailyPrice:
    day: date
    open: Decimal
    close: Decimal


def random_walk(*, seed: int, days: int, start: date = date(2015, 1, 1)) -> list[DailyPrice]:
    """A random walk on weekdays, starting at 50 with about 16% yearly volatility."""
    rng = random.Random(seed)
    prices: list[DailyPrice] = []
    level, day = 50.0, start
    while len(prices) < days:
        if day.weekday() < 5:
            opening = level * math.exp(rng.gauss(0, 0.004))
            level = opening * math.exp(rng.gauss(0, 0.009))
            prices.append(DailyPrice(day, _cents(opening), _cents(level)))
        day += timedelta(days=1)
    return prices


def _cents(value: float) -> Decimal:
    return Decimal(f"{value:.2f}")
