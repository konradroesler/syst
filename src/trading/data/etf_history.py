"""Opening and closing prices of an index ETF for the whole research period.

Closing prices come from the simulation in `leverage.py`. For opening prices, the day's index
return is split into an overnight and an intraday part. SPY gives the intraday part, because
Yahoo's opening prices of the index itself are wrong until about 2007.
"""

from collections.abc import Sequence
from dataclasses import replace
from itertools import pairwise

from trading.data.leverage import LeveragedEtf, Lookup, period_return
from trading.data.series import Observation


def simulate_prices(
    index_eur: Sequence[Observation],
    spy: Sequence[Observation],
    overnight_percent: Sequence[Observation],
    spread: float,
    etf: LeveragedEtf,
) -> list[Observation]:
    """Simulated opens and closes, starting on the second day of the index.

    Currency moves and dividends count as overnight: the ECB rate is fixed before New York
    opens, and an ex-dividend price drops at the open.
    """
    rates = Lookup(overnight_percent)
    intraday = {row.day: row.close / row.open for row in spy if row.open}
    level = 1.0
    prices = []
    for old, new in pairwise(index_eur):
        rate = rates.at(old.day) / 100
        days = (new.day - old.day).days
        whole_day = new.close / old.close
        until_open = whole_day / intraday[new.day]
        opening = level * (1 + period_return(until_open - 1, rate, spread, days, etf))
        level *= 1 + period_return(whole_day - 1, rate, spread, days, etf)
        prices.append(Observation(new.day, close=level, open=opening))
    return prices


def scaled(prices: Sequence[Observation], factor: float) -> list[Observation]:
    return [
        replace(row, close=row.close * factor, open=None if row.open is None else row.open * factor)
        for row in prices
    ]


def before_real_prices(
    simulated: Sequence[Observation], real: Sequence[Observation]
) -> list[Observation]:
    """Simulated days before the first real one, scaled to meet the real price on that day."""
    first = real[0]
    factor = first.close / Lookup(simulated).at(first.day)
    return [row for row in scaled(simulated, factor) if row.day < first.day]
