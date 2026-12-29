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


@dataclass(frozen=True)
class SeriesSpec:
    """Facts about a series. Nothing here is meant to be tuned."""

    name: str
    source: Source
    symbol: str
    start: date
    calendar: str  # exchange_calendars code: the days that must have a value
    # Interest rates stay unchanged for weeks and jump by large ratios near zero, so the move
    # and stale checks make no sense for them. They can also be zero or negative.
    is_price: bool = True
    # The newest value appears this many days late.
    publish_lag_days: int = 0
    # Set for a series that is no longer published.
    final_day: date | None = None


SP500 = "sp500"
SP500_TOTAL_RETURN = "sp500_total_return"
SPY = "spy"
ETF_2X = "etf_2x"
EURUSD = "eurusd"
EONIA = "eonia"
ESTR = "estr"

# US series start in 1998, so that averages are warm when EUR history starts in 1999.
SERIES: dict[str, SeriesSpec] = {
    spec.name: spec
    for spec in (
        SeriesSpec(SP500, Source.YAHOO, "^GSPC", date(1998, 1, 2), "XNYS"),
        SeriesSpec(SP500_TOTAL_RETURN, Source.YAHOO, "^SP500TR", date(1998, 1, 2), "XNYS"),
        # Only for its opening prices: those of the index are wrong until about 2007.
        SeriesSpec(SPY, Source.YAHOO, "SPY", date(1998, 1, 2), "XNYS"),
        # First Xetra price on Yahoo. The fund itself launched in Paris in June 2009.
        SeriesSpec(ETF_2X, Source.YAHOO, "18MF.DE", date(2010, 3, 4), "XETR"),
        # The ECB publishes a rate on every Xetra trading day.
        SeriesSpec(EURUSD, Source.ECB, "EXR.D.USD.EUR.SP00.A", date(1999, 1, 4), "XETR"),
        # Euro overnight rates, in percent. EONIA was replaced by the euro short-term rate.
        SeriesSpec(
            EONIA,
            Source.ECB,
            "EON.D.EONIA_TO.RATE",
            date(1999, 1, 4),
            "XETR",
            is_price=False,
            final_day=date(2021, 12, 31),
        ),
        SeriesSpec(
            ESTR,
            Source.ECB,
            "EST.B.EU000A2X2A25.WT",
            date(2019, 10, 1),
            "XETR",
            is_price=False,
            publish_lag_days=5,
        ),
    )
}
