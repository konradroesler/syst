"""Which series the system uses, and how one observation looks."""

from dataclasses import dataclass
from datetime import date
from enum import Enum


@dataclass(frozen=True)
class Observation:
    """One day of one series. Rates have only a `close`: the published value."""

    day: date
    close: float
    open: float | None = None


class Source(Enum):
    YAHOO = "yfinance"
    ECB = "ecb"
    FRED = "fred"


@dataclass(frozen=True)
class SeriesSpec:
    """Facts about a series. Nothing here is meant to be tuned."""

    name: str
    source: Source
    symbol: str
    start: date
    # exchange_calendars code, or None when every calendar day has a value.
    calendar: str | None
    # Interest rates stay unchanged for weeks and jump by large ratios near zero, so the move
    # and stale checks make no sense for them. They can also be zero or negative.
    is_price: bool = True
    # The newest value appears this many days late.
    publish_lag_days: int = 0


SP500 = "sp500"
SP500_TOTAL_RETURN = "sp500_total_return"
ETF_2X = "etf_2x"
EURUSD = "eurusd"
US_OVERNIGHT = "us_overnight"

# US series start in 1998, so that averages are warm when EUR history starts in 1999.
SERIES: dict[str, SeriesSpec] = {
    spec.name: spec
    for spec in (
        SeriesSpec(SP500, Source.YAHOO, "^GSPC", date(1998, 1, 2), "XNYS"),
        SeriesSpec(SP500_TOTAL_RETURN, Source.YAHOO, "^SP500TR", date(1998, 1, 2), "XNYS"),
        # First Xetra price on Yahoo. The fund itself launched in Paris in June 2009.
        SeriesSpec(ETF_2X, Source.YAHOO, "18MF.DE", date(2010, 3, 4), "XETR"),
        # The ECB publishes a rate on every Xetra trading day.
        SeriesSpec(EURUSD, Source.ECB, "EXR.D.USD.EUR.SP00.A", date(1999, 1, 4), "XETR"),
        SeriesSpec(
            US_OVERNIGHT,
            Source.FRED,
            "DFF",
            date(1998, 1, 1),
            calendar=None,
            is_price=False,
            publish_lag_days=5,
        ),
    )
}
