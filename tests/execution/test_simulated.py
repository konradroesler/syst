from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import msgspec
import pyarrow as pa
import pytest

from trading.config.settings import AccountSettings, ExampleStrategySettings, SystemSettings, load
from trading.data.daily_prices import DailyPrice, to_daily_prices
from trading.data.research import ResearchData
from trading.data.review import Review
from trading.data.series import ETF_2X, SERIES
from trading.data.store import Store
from trading.data.synthetic import random_walk
from trading.execution.simulated import BacktestResult, run_backtest
from trading.strategy.base import Decision, Strategy
from trading.strategy.example import ExampleStrategy

CONFIG = Path(__file__).parents[2] / "config"
ACCOUNT = load(CONFIG / "account.toml", AccountSettings)
SYSTEM = load(CONFIG / "system.toml", SystemSettings)
EXAMPLE = ExampleStrategy(load(CONFIG / "strategies" / "example.toml", ExampleStrategySettings))


class Always:
    def __init__(self, weight: float) -> None:
        self._weight = weight

    def decide(
        self, closes: Mapping[str, Sequence[float]], positions: Mapping[str, int]
    ) -> Decision:
        return Decision(dict.fromkeys(closes, self._weight), "always")


def run(
    prices: Sequence[DailyPrice],
    strategy: Strategy = EXAMPLE,
    account: AccountSettings = ACCOUNT,
    leverage: int = 1,
) -> BacktestResult:
    return run_backtest(
        strategy=strategy,
        prices=prices,
        account=account,
        system=SYSTEM,
        leverage_factor=Decimal(leverage),
    )


def flat_days(*opens_and_closes: tuple[int, int]) -> list[DailyPrice]:
    return [
        DailyPrice(date(2015, 1, 5) + timedelta(days=i), Decimal(o), Decimal(c))
        for i, (o, c) in enumerate(opens_and_closes)
    ]


def test_sizes_on_the_last_close_and_fills_at_the_next_open() -> None:
    result = run(flat_days((40, 50), (51, 60)), Always(0.95))
    (fill,) = result.fills
    assert fill.quantity == 19  # 950 / 50, although the opening price is 51
    assert fill.price == 51
    assert fill.time == datetime(2015, 1, 6, 8, 0, tzinfo=UTC)  # 09:00 in Berlin
    assert fill.cost_eur == Decimal("2.42")  # 1.25 + 0.20 + 0.969, rounded up
    assert result.equity_curve[-1].equity_eur == 1000 + 19 * (60 - 51) - Decimal("2.42")


def test_equity_matches_an_independent_recalculation() -> None:
    prices = random_walk(seed=1, days=500)
    result = run(prices)
    assert len(result.fills) > 10
    opens = {p.day: p.open for p in prices}
    cash, shares = Decimal(1000), 0
    for fill in result.fills:
        assert fill.price == opens[fill.time.date()]
        cash -= fill.quantity * fill.price + fill.cost_eur
        shares += fill.quantity
        assert cash >= 0
        assert shares >= 0
    assert result.equity_curve[-1].equity_eur == cash + shares * prices[-1].close


def test_future_prices_do_not_change_past_decisions() -> None:
    prices = random_walk(seed=1, days=200)
    cut = 120
    changed = prices[:cut] + [replace(p, open=p.open * 2, close=p.close * 2) for p in prices[cut:]]
    before = datetime.combine(prices[cut].day, datetime.min.time(), tzinfo=UTC)

    def past(result: BacktestResult) -> list[object]:
        return [f for f in result.fills if f.time < before]

    # Prices double overnight at the cut, so use a smaller weight that stays affordable.
    strategy = ExampleStrategy(ExampleStrategySettings(average_days=20, target_weight=0.45))
    original = run(prices, strategy)
    assert len(past(original)) > 3
    assert past(run(changed, strategy)) == past(original)
    assert run(changed, strategy).fills != original.fills


def test_todays_open_changes_the_fill_price_but_not_the_order() -> None:
    low = run(flat_days((50, 50), (49, 50)), Always(0.95)).fills[0]
    high = run(flat_days((50, 50), (51, 50)), Always(0.95)).fills[0]
    assert (low.quantity, low.price) == (19, Decimal(49))
    assert (high.quantity, high.price) == (19, Decimal(51))


def test_orders_go_through_the_risk_check() -> None:
    days = flat_days((50, 50), (50, 50))
    assert run(days, Always(-0.9)).fills == []  # shorting is off
    half = msgspec.structs.replace(ACCOUNT, max_gross_weight=0.5)
    assert run(days, Always(0.9), half).fills[0].quantity == 10
    assert run(days, Always(0.9), leverage=4).fills[0].quantity == 10  # exposure limit 2.0


def test_an_order_the_account_cannot_pay_for_stops_the_run() -> None:
    with pytest.raises(RuntimeError, match="denied"):
        run(flat_days((50, 50), (60, 60)), Always(1.0))


def test_stored_prices_run_through_the_engine(tmp_path: Path) -> None:
    store, now = Store(tmp_path), datetime(2020, 1, 1, tzinfo=UTC)
    days = [date(2015, 1, 5), date(2015, 1, 6), date(2024, 1, 2)]
    table = pa.table({"day": days, "open": [1.1, 1.1281, 9.0], "close": [1.25, 1.3, 9.0]})
    file = store.save_raw(SERIES[ETF_2X], table, now)
    snapshot = store.create_snapshot({ETF_2X: file}, now)
    rows = ResearchData(store, snapshot, Review(), unlocked=False).series(ETF_2X)

    result = run_backtest(
        strategy=Always(0.5),
        prices=to_daily_prices(rows, decimals=4),
        account=ACCOUNT,
        system=SYSTEM,
        leverage_factor=Decimal(2),
        price_decimals=4,
    )
    (fill,) = result.fills
    assert (fill.quantity, fill.price) == (400, Decimal("1.1281"))
    assert len(result.equity_curve) == 2  # the locked day never reaches the engine
