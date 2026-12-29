"""Performance statistics on daily returns.

The Deflated Sharpe follows Bailey and Lopez de Prado (2014). It assumes returns that are
independent over time and trials that are independent of each other. Correlated trials make the
true number smaller, so counting all of them is strict.
"""

import math
from collections.abc import Sequence
from datetime import date, timedelta
from statistics import NormalDist, fmean, stdev, variance

from trading.data.leverage import Lookup
from trading.data.series import Observation

TRADING_DAYS_PER_YEAR = 252
_EULER_GAMMA = 0.5772156649015329

type DatedReturns = Sequence[tuple[date, float]]


def excess_returns(returns: DatedReturns, overnight_percent: Sequence[Observation]) -> list[float]:
    """Returns above the euro overnight rate, paid for calendar days over 360."""
    rates = Lookup(overnight_percent)
    result = []
    before = returns[0][0] - timedelta(days=1)
    for day, value in returns:
        rate = rates.at(max(before, rates.first)) / 100
        result.append(value - rate * (day - before).days / 360)
        before = day
    return result


def sharpe(excess: Sequence[float]) -> float:
    """Daily Sharpe ratio, not annualised. Zero if the returns never change."""
    deviation = stdev(excess)
    return fmean(excess) / deviation if deviation > 0 else 0.0


def yearly_sharpe(excess: Sequence[float]) -> float:
    return sharpe(excess) * math.sqrt(TRADING_DAYS_PER_YEAR)


def growth(returns: Sequence[float]) -> float:
    """End value of 1 invested at the start."""
    return math.prod(1 + value for value in returns)


def max_drawdown(returns: Sequence[float]) -> float:
    """Largest fall from an earlier peak (or the start), as a positive fraction of it."""
    level = peak = 1.0
    worst = 0.0
    for value in returns:
        level *= 1 + value
        peak = max(peak, level)
        worst = max(worst, 1 - level / peak)
    return worst


def expected_best_sharpe(*, variance: float, trials: int) -> float:
    """Sharpe ratio that the best of `trials` worthless strategies reaches on average."""
    if trials < 2:
        return 0.0
    quantile = NormalDist().inv_cdf
    return math.sqrt(variance) * (
        (1 - _EULER_GAMMA) * quantile(1 - 1 / trials)
        + _EULER_GAMMA * quantile(1 - 1 / (trials * math.e))
    )


def probabilistic_sharpe(
    observed: float, threshold: float, *, days: int, skewness: float, kurtosis: float
) -> float:
    """Probability that the true Sharpe exceeds `threshold`. Daily values, normal kurtosis is 3."""
    spread = 1 - skewness * observed + (kurtosis - 1) / 4 * observed**2
    return NormalDist().cdf((observed - threshold) * math.sqrt(days - 1) / math.sqrt(spread))


def deflated_sharpe(excess: Sequence[float], trial_sharpes: Sequence[float], trials: int) -> float:
    """`trial_sharpes` are the daily Sharpe ratios of all trials over the same days."""
    if max(excess) == min(excess):
        return 0.0
    mean = fmean(excess)
    second = fmean((value - mean) ** 2 for value in excess)
    third = fmean((value - mean) ** 3 for value in excess)
    fourth = fmean((value - mean) ** 4 for value in excess)
    spread = variance(trial_sharpes) if len(trial_sharpes) > 1 else 0.0
    return probabilistic_sharpe(
        sharpe(excess),
        expected_best_sharpe(variance=spread, trials=trials),
        days=len(excess),
        skewness=third / second**1.5,
        kurtosis=fourth / second**2,
    )
