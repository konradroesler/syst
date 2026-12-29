"""Prices in the form the backtest engine takes: exact decimals, open and close."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

from trading.data.series import Observation


@dataclass(frozen=True)
class Session:
    """Trading hours of an exchange. Early closes are ignored, which only delays a signal."""

    zone: ZoneInfo
    opens: time
    closes: time

    def open_on(self, day: date) -> datetime:
        return datetime.combine(day, self.opens, tzinfo=self.zone)

    def close_on(self, day: date) -> datetime:
        return datetime.combine(day, self.closes, tzinfo=self.zone)


XETRA = Session(ZoneInfo("Europe/Berlin"), time(9, 0), time(17, 30))
NEW_YORK = Session(ZoneInfo("America/New_York"), time(9, 30), time(16, 0))


@dataclass(frozen=True)
class DailyPrice:
    day: date
    open: Decimal
    close: Decimal
    session: Session = XETRA


def to_daily_prices(
    rows: Iterable[Observation], *, decimals: int, session: Session = XETRA
) -> list[DailyPrice]:
    """Round stored prices to the instrument's precision. A day without an open is an error."""
    prices = []
    for row in rows:
        if row.open is None:
            raise ValueError(f"no opening price on {row.day}")
        prices.append(
            DailyPrice(row.day, _round(row.open, decimals), _round(row.close, decimals), session)
        )
    return prices


def _round(value: float, decimals: int) -> Decimal:
    return Decimal(f"{value:.{decimals}f}")
