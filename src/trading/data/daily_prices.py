"""Prices in the form the backtest engine takes: exact decimals, open and close."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from trading.data.series import Observation


@dataclass(frozen=True)
class DailyPrice:
    day: date
    open: Decimal
    close: Decimal


def to_daily_prices(rows: Iterable[Observation], *, decimals: int) -> list[DailyPrice]:
    """Round stored prices to the instrument's precision. A day without an open is an error."""
    prices = []
    for row in rows:
        if row.open is None:
            raise ValueError(f"no opening price on {row.day}")
        prices.append(DailyPrice(row.day, _round(row.open, decimals), _round(row.close, decimals)))
    return prices


def _round(value: float, decimals: int) -> Decimal:
    return Decimal(f"{value:.{decimals}f}")
