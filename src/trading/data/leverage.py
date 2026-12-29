"""Simulated daily-leveraged ETF, for the years before the real one existed.

The formula is in SPEC.md, section Data. All rates are yearly fractions (0.05 is 5%).
"""

from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from itertools import pairwise

from trading.data.series import Observation

# MSCI switched its EUR indexes from EONIA to the euro short-term rate on this day.
ESTR_FROM = date(2021, 9, 1)
_DAYS_PER_YEAR = 365.25


@dataclass(frozen=True)
class LeveragedEtf:
    leverage: float
    yearly_fee: float  # total expense ratio


# Amundi MSCI USA Daily (2x), Xetra ticker 18MF.
AMUNDI_USA_2X = LeveragedEtf(leverage=2.0, yearly_fee=0.005)


def period_return(
    index_return_eur: float, overnight: float, spread: float, days: int, etf: LeveragedEtf
) -> float:
    """Return from one trading day to the next, `days` calendar days later."""
    financing = (etf.leverage - 1) * (overnight + spread) * days / 360
    return etf.leverage * index_return_eur - financing - etf.yearly_fee * days / 365


def euro_overnight(eonia: Sequence[Observation], estr: Sequence[Observation]) -> list[Observation]:
    """One series in percent: EONIA, then the euro short-term rate."""
    return [
        *(row for row in eonia if row.day < ESTR_FROM),
        *(row for row in estr if row.day >= ESTR_FROM),
    ]


def simulate(
    index_eur: Sequence[Observation],
    overnight_percent: Sequence[Observation],
    spread: float,
    etf: LeveragedEtf,
) -> list[Observation]:
    """Value of 1 EUR invested on the first day of the index (total return, in EUR)."""
    rates = Lookup(overnight_percent)
    level = 1.0
    levels = [Observation(index_eur[0].day, level)]
    for old, new in pairwise(index_eur):
        # The rate of the earlier day is the one paid until the later day.
        overnight = rates.at(old.day) / 100
        days = (new.day - old.day).days
        level *= 1 + period_return(new.close / old.close - 1, overnight, spread, days, etf)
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
