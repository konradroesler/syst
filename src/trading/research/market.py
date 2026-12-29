"""Everything a research run needs: signals, tradable prices and the overnight rate."""

import math
import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from trading.data.checks import expected_days
from trading.data.daily_prices import NEW_YORK, DailyPrice, to_daily_prices
from trading.data.etf_history import before_real_prices, scaled, simulate_prices
from trading.data.leverage import AMUNDI_USA_2X, LeveragedEtf, simulate, to_eur
from trading.data.research import LAST_OPEN_DAY, ResearchData
from trading.data.series import (
    EONIA,
    ESTR,
    ETF_2X,
    EURUSD,
    SERIES,
    SP500,
    SP500_TOTAL_RETURN,
    SPY,
    Observation,
)
from trading.research.simulation import evaluate, load_inputs
from trading.research.trials import DataKind

INDEX_1X = "index_1x"
# Yearly fee assumed for an ordinary S&P 500 ETF.
ORDINARY_ETF = LeveragedEtf(leverage=1.0, yearly_fee=0.0007)
_FIRST_PRICE_1X = 10.0
# Prices adjusted for splits are far below 1 EUR in the early years and need the digits.
_PRICE_DECIMALS = 6


@dataclass(frozen=True)
class TradedInstrument:
    prices: Sequence[DailyPrice]
    leverage: Decimal
    price_decimals: int = _PRICE_DECIMALS


@dataclass(frozen=True)
class Market:
    data_kind: DataKind
    data_id: str
    signals: Mapping[str, Sequence[Observation]]
    instruments: Mapping[str, TradedInstrument]
    overnight_percent: Sequence[Observation]


def real_market(data: ResearchData, until: date = LAST_OPEN_DAY) -> Market:
    """Days after LAST_OPEN_DAY are refused by `data` unless research is unlocked."""
    return build_market(
        lambda name: data.series(name, until=until), DataKind.REAL, data.snapshot_id
    )


def build_market(
    series: Callable[[str], Sequence[Observation]], kind: DataKind, data_id: str
) -> Market:
    """Join simulated and real prices of the 2x ETF, and make a 1x ETF from the index."""
    inputs = load_inputs(series)
    simulation = evaluate(inputs, AMUNDI_USA_2X)
    if not simulation.passed:
        raise ValueError("the simulated ETF is too far from the real one: just check-simulation")

    def simulated(spread: float, etf: LeveragedEtf) -> list[Observation]:
        return simulate_prices(inputs.index_eur, series(SPY), inputs.overnight_percent, spread, etf)

    early_2x = before_real_prices(simulated(simulation.spread, AMUNDI_USA_2X), inputs.real)
    prices_2x = [
        *to_daily_prices(early_2x, decimals=_PRICE_DECIMALS, session=NEW_YORK),
        *to_daily_prices(inputs.real, decimals=_PRICE_DECIMALS),
    ]
    all_1x = scaled(simulated(0.0, ORDINARY_ETF), _FIRST_PRICE_1X)
    prices_1x = to_daily_prices(all_1x, decimals=_PRICE_DECIMALS, session=NEW_YORK)
    return Market(
        data_kind=kind,
        data_id=data_id,
        signals={SP500: series(SP500)},
        instruments={
            INDEX_1X: TradedInstrument(prices_1x, Decimal(1)),
            ETF_2X: TradedInstrument(prices_2x, Decimal(2)),
        },
        overnight_percent=inputs.overnight_percent,
    )


def invented_market(seed: int, until: date = LAST_OPEN_DAY) -> Market:
    """Random prices on the real calendars, built by the same code as the real market."""
    series = invented_series(seed, until)
    return build_market(series.__getitem__, DataKind.SYNTHETIC, f"invented_market(seed={seed})")


def invented_series(seed: int, until: date) -> dict[str, list[Observation]]:
    rng = random.Random(seed)
    days = {name: expected_days(spec, until) for name, spec in SERIES.items()}
    level = 1000.0
    index, total_return, spy = [], [], []
    for number, day in enumerate(days[SP500]):
        opening = level * math.exp(rng.gauss(0.0002, 0.006))
        level = opening * math.exp(rng.gauss(0.0001, 0.009))
        index.append(Observation(day, level, opening))
        total_return.append(Observation(day, level * math.exp(0.00007 * number)))
        spy.append(Observation(day, level / 10, opening / 10))
    rate = 1.1
    eurusd = []
    for day in days[EURUSD]:
        rate *= math.exp(rng.gauss(0, 0.005))
        eurusd.append(Observation(day, rate))
    eonia = [Observation(day, 2.0) for day in days[EONIA]]
    estr = [Observation(day, 1.0) for day in days[ESTR]]

    closes = simulate(to_eur(total_return, eurusd), eonia, 0.01, AMUNDI_USA_2X)
    by_day = {row.day: row.close for row in closes}
    real = [
        Observation(day, by_day[day], by_day[day] * math.exp(rng.gauss(0, 0.005)))
        for day in days[ETF_2X]
        if day in by_day and day >= date(2010, 3, 4)
    ]
    return {
        SP500: index,
        SP500_TOTAL_RETURN: total_return,
        SPY: spy,
        EURUSD: eurusd,
        EONIA: eonia,
        ESTR: estr,
        ETF_2X: real,
    }
