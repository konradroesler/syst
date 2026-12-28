"""Simulated daily-leveraged ETF, for the years before the real one existed.

The formula is in SPEC.md, section Data. All rates are yearly fractions (0.05 is 5%).
"""

from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from itertools import pairwise

from trading.data.series import Observation

_TRADING_DAYS = 252
_DAYS_PER_YEAR = 365.25


@dataclass(frozen=True)
class LeveragedEtf:
    leverage: float
    yearly_fee: float  # total expense ratio


# Amundi MSCI USA Daily (2x), Xetra ticker 18MF.
AMUNDI_USA_2X = LeveragedEtf(leverage=2.0, yearly_fee=0.005)


def daily_return(index_return: float, overnight: float, spread: float, etf: LeveragedEtf) -> float:
    financing = (etf.leverage - 1) * (overnight + spread) / _TRADING_DAYS
    return etf.leverage * index_return - financing - etf.yearly_fee / _TRADING_DAYS


def simulate_usd(
    index: Sequence[Observation],
    overnight_percent: Sequence[Observation],
    spread: float,
    etf: LeveragedEtf,
) -> list[Observation]:
    """Value of 1 USD invested on the first day of the total-return index."""
    rates = Lookup(overnight_percent)
    level = 1.0
    levels = [Observation(index[0].day, level)]
    for old, new in pairwise(index):
        overnight = rates.at(new.day) / 100
        level *= 1 + daily_return(new.close / old.close - 1, overnight, spread, etf)
        levels.append(Observation(new.day, level))
    return levels


def to_eur(usd: Sequence[Observation], usd_per_eur: Sequence[Observation]) -> list[Observation]:
    """Convert with the latest ECB rate of that day or before. Earlier days are left out."""
    rates = Lookup(usd_per_eur)
    return [
        Observation(row.day, row.close / rates.at(row.day)) for row in usd if row.day >= rates.first
    ]


def yearly_return(levels: Sequence[Observation], start: date, end: date) -> float:
    """Annualised return between the last values on or before `start` and `end`."""
    values = Lookup(levels)
    years = (end - start).days / _DAYS_PER_YEAR
    return float((values.at(end) / values.at(start)) ** (1 / years)) - 1


class Lookup:
    """Latest value on or before a day. Never looks ahead."""

    def __init__(self, rows: Sequence[Observation]) -> None:
        self._days = [row.day for row in rows]
        self._rows = rows
        self.first = self._days[0]

    def at(self, day: date) -> float:
        position = bisect_right(self._days, day)
        if position == 0:
            raise ValueError(f"no value on or before {day}, the first is {self.first}")
        return self._rows[position - 1].close
