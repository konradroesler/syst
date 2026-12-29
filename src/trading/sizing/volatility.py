"""Volatility target: hold less of an instrument while it moves a lot."""

import math
from collections.abc import Sequence
from itertools import pairwise
from statistics import stdev

_TRADING_DAYS_PER_YEAR = 252


def yearly_volatility(closes: Sequence[float], window_days: int) -> float | None:
    """Annualised standard deviation of the last `window_days` daily returns, if there are any."""
    if len(closes) <= window_days:
        return None
    recent = closes[-window_days - 1 :]
    returns = [new / old - 1 for old, new in pairwise(recent)]
    return stdev(returns) * math.sqrt(_TRADING_DAYS_PER_YEAR)


def scale_weight(weight: float, volatility: float | None, *, target: float) -> float:
    """Reduce a weight so that the position moves about `target` a year. Never raises it."""
    if volatility is None:
        return 0.0  # not enough history to judge the risk
    return weight if volatility <= target else weight * target / volatility
