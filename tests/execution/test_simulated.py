from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import msgspec
import pyarrow as pa
import pytest

from trading.config.settings import AccountSettings, ExampleStrategySettings, SystemSettings, load
from trading.data.daily_prices import NEW_YORK, DailyPrice, to_daily_prices
from trading.data.research import ResearchData
from trading.data.review import Review
from trading.data.series import ETF_2X, SERIES, Observation
from trading.data.store import Store
from trading.data.synthetic import random_walk
from trading.execution.simulated import BacktestResult, run_backtest
from trading.sizing.whole_shares import SizingRules
from trading.strategy.base import Decision, Strategy
from trading.strategy.example import ExampleStrategy

CONFIG = Path(__file__).parents[2] / "config"
ACCOUNT = load(CONFIG / "account.toml", AccountSettings)
SYSTEM = load(CONFIG / "system.toml", SystemSettings)
EXAMPLE_SETTINGS = load(CONFIG / "strategies" / "example.toml", ExampleStrategySettings)
EXAMPLE = ExampleStrategy(EXAMPLE_SETTINGS)
EXAMPLE_ONE_DAY = ExampleStrategy(msgspec.structs.replace(EXAMPLE_SETTINGS, average_days=1))
# Entry limit far away and no volatility target, so that tests can use simple numbers.
PLAIN = SizingRules(
    vol_target=None, vol_window_days=20, resize_open_positions=True, entry_limit_offset=Decimal(0)
)
WIDE = replace(PLAIN, entry_limit_offset=Decimal("0.05"))


class Always:
    def __init__(self, weight: float) -> None:
        self._weight = weight

    def decide(
        self, closes: Mapping[str, Sequence[float]], positions: Mapping[str, int]
    ) -> Decision:
        return Decision({"EXAMPLE": self._weight}, "always")


class SignalAbove100:
    """Holds the traded instrument while another series closed above 100."""

    def decide(
        self, closes: Mapping[str, Sequence[float]], positions: Mapping[str, int]
    ) -> Decision:
        return Decision({"EXAMPLE": 0.5 if closes["INDEX"][-1] > 100 else 0.0}, "signal")


def run(
    prices: Sequence[DailyPrice],
    strategy: Strategy = EXAMPLE,
    account: AccountSettings = ACCOUNT,
    leverage: int = 1,
    sizing: SizingRules = PLAIN,
    signals: Mapping[str, Sequence[Observation]] | None = None,
    trade_from: date | None = None,
) -> BacktestResult:
    return run_backtest(
        strategy=strategy,
        prices=prices,
        account=account,
        system=SYSTEM,
        leverage_factor=Decimal(leverage),
        sizing=sizing,
        signals=signals or {},
        trade_from=trade_from,
    )


def observations(*values: tuple[date, float]) -> list[Observation]:
    return [Observation(day, close) for day, close in values]


def flat_days(*opens_and_closes: tuple[int, int]) -> list[DailyPrice]:
    return [
        DailyPrice(date(2015, 1, 5) + timedelta(days=i), Decimal(o), Decimal(c))
        for i, (o, c) in enumerate(opens_and_closes)
    ]


def test_sizes_on_the_entry_limit_and_fills_at_the_next_open() -> None:
    result = run(flat_days((40, 50), (51, 60)), Always(0.95), sizing=WIDE)
    (fill,) = result.fills
    assert fill.quantity == 18  # 950 / 52.50, the limit 5% above the last close
    assert fill.price == 51  # the opening price, not the limit
    assert fill.time == datetime(2015, 1, 6, 8, 0, tzinfo=UTC)  # 09:00 in Berlin
    assert fill.cost_eur == Decimal("2.37")  # 1.25 + 0.20 + 0.918, rounded up
    assert result.equity_curve[-1].equity_eur == 1000 + 18 * (60 - 51) - Decimal("2.37")


def test_entry_above_its_limit_is_cancelled_and_tried_again() -> None:
    result = run(flat_days((50, 50), (53, 53), (53, 53)), Always(0.9), sizing=WIDE)
    assert result.unfilled_entries == 1
    (fill,) = result.fills
    assert (fill.time.date(), fill.price) == (date(2015, 1, 7), Decimal(53))


def test_exit_is_filled_however_low_the_price_opens() -> None:
    prices = flat_days((50, 50), (50, 50), (20, 20))
    signal = observations((date(2015, 1, 2), 101), (date(2015, 1, 6), 99))
    result = run(prices, SignalAbove100(), signals={"INDEX": signal})
    assert [(fill.quantity, fill.price) for fill in result.fills] == [
        (10, Decimal(50)),
        (-10, Decimal(20)),
    ]


def test_new_york_close_is_first_known_at_the_next_xetra_open() -> None:
    prices = flat_days((50, 50), (50, 50), (50, 50))  # 5, 6 and 7 January 2015
    signal = observations((date(2015, 1, 2), 99), (date(2015, 1, 5), 99), (date(2015, 1, 6), 101))
    (fill,) = run(prices, SignalAbove100(), signals={"INDEX": signal}).fills
    assert fill.time.date() == date(2015, 1, 7)


def test_signal_holiday_keeps_the_last_known_signal() -> None:
    prices = flat_days((50, 50), (50, 50), (50, 50))
    signal = observations((date(2015, 1, 5), 101))  # nothing on the 6th
    keep = replace(PLAIN, resize_open_positions=False)
    result = run(prices, SignalAbove100(), signals={"INDEX": signal}, sizing=keep)
    assert [fill.time.date() for fill in result.fills] == [date(2015, 1, 6)]


def test_future_signals_do_not_change_past_decisions() -> None:
    prices = [replace(p, open=Decimal(50), close=Decimal(50)) for p in random_walk(seed=1, days=90)]
    signal = [Observation(p.day, 99.0 if i % 7 < 3 else 101.0) for i, p in enumerate(prices)]
    cut = 60
    flipped = signal[:cut] + [replace(x, close=200 - x.close) for x in signal[cut:]]
    original = run(prices, SignalAbove100(), signals={"INDEX": signal}).fills
    changed = run(prices, SignalAbove100(), signals={"INDEX": flipped}).fills
    # The close of day `cut` may first matter at the open of the day after.
    last_same = prices[cut].day
    assert len([f for f in original if f.time.date() <= last_same]) > 10
    assert [f for f in original if f.time.date() <= last_same] == [
        f for f in changed if f.time.date() <= last_same
    ]
    assert original != changed


def test_new_york_session_fills_at_its_own_open() -> None:
    prices = [replace(p, session=NEW_YORK) for p in flat_days((50, 50), (50, 50))]
    (fill,) = run(prices, Always(0.5)).fills
    assert fill.time == datetime(2015, 1, 6, 14, 30, tzinfo=UTC)  # 09:30 in New York


def test_trading_can_start_later_with_earlier_days_as_history() -> None:
    prices = random_walk(seed=1, days=120)
    start = prices[40].day
    result = run(prices, sizing=WIDE, trade_from=start)
    assert result.equity_curve[0].time.date() == start
    assert len(result.equity_curve) == 80
    # Volatility needs 21 closes: with the history it is known on the first day.
    rules = replace(WIDE, vol_target=0.15)
    known = run(prices, Always(0.9), sizing=rules, trade_from=start).fills[0]
    unknown = run(prices[40:], Always(0.9), sizing=rules).fills[0]
    assert (known.time.date(), unknown.time.date()) == (start, prices[61].day)


def test_volatility_target_reduces_the_position() -> None:
    prices = random_walk(seed=1, days=60)
    calm = run(prices, Always(0.9), sizing=replace(WIDE, vol_target=0.6)).fills[0]
    scaled = run(prices, Always(0.9), sizing=replace(WIDE, vol_target=0.08)).fills[0]
    assert calm.time == scaled.time == datetime(2015, 1, 30, 8, tzinfo=UTC)  # 21 closes are known
    assert 0 < scaled.quantity < calm.quantity


def test_position_size_is_kept_when_resizing_is_off() -> None:
    prices = random_walk(seed=1, days=100)
    rules = replace(WIDE, vol_target=0.15, resize_open_positions=False)
    assert len(run(prices, Always(0.9), sizing=rules).fills) == 1
    assert (
        len(run(prices, Always(0.9), sizing=replace(rules, resize_open_positions=True)).fills) > 1
    )


def test_weight_for_something_untraded_is_an_error() -> None:
    signal = observations((date(2015, 1, 5), 1))
    with pytest.raises(ValueError, match="INDEX"):
        run(flat_days((50, 50), (50, 50)), EXAMPLE_ONE_DAY, signals={"INDEX": signal})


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
    strategy = ExampleStrategy(msgspec.structs.replace(EXAMPLE_SETTINGS, target_weight=0.45))
    original = run(prices, strategy)
    assert len(past(original)) > 3
    assert past(run(changed, strategy)) == past(original)
    assert run(changed, strategy).fills != original.fills


def test_todays_open_changes_the_fill_price_but_not_the_order() -> None:
    low = run(flat_days((50, 50), (49, 50)), Always(0.95), sizing=WIDE).fills[0]
    high = run(flat_days((50, 50), (51, 50)), Always(0.95), sizing=WIDE).fills[0]
    assert (low.quantity, low.price) == (18, Decimal(49))
    assert (high.quantity, high.price) == (18, Decimal(51))


def test_orders_go_through_the_risk_check() -> None:
    days = flat_days((50, 50), (50, 50))
    assert run(days, Always(-0.9)).fills == []  # shorting is off
    half = msgspec.structs.replace(ACCOUNT, max_gross_weight=0.5)
    assert run(days, Always(0.9), half).fills[0].quantity == 10
    assert run(days, Always(0.9), leverage=4).fills[0].quantity == 10  # exposure limit 2.0


def test_full_weight_leaves_cash_for_the_cost() -> None:
    (fill,) = run(flat_days((10, 10), (10, 10)), Always(1.0)).fills
    assert fill.quantity == 99
    assert 1000 - fill.quantity * fill.price - fill.cost_eur >= 0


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
        sizing=PLAIN,
    )
    (fill,) = result.fills
    assert (fill.quantity, fill.price) == (400, Decimal("1.1281"))
    assert len(result.equity_curve) == 2  # the locked day never reaches the engine


def test_drawdown_sells_everything_and_blocks_entries_for_the_rest_of_the_run() -> None:
    # 18 shares at 50; at 38 the account is down 21.8%.
    prices = flat_days((50, 50), (50, 50), (50, 38), (39, 60), (60, 60), (60, 60))
    result = run(prices, Always(0.95), sizing=replace(WIDE, resize_open_positions=False))
    assert [(fill.quantity, fill.price) for fill in result.fills] == [
        (18, Decimal(50)),
        (-18, Decimal(39)),
    ]


class Steps:
    """A given weight for each day."""

    def __init__(self, *weights: float) -> None:
        self._weights = weights

    def decide(
        self, closes: Mapping[str, Sequence[float]], positions: Mapping[str, int]
    ) -> Decision:
        return Decision({"EXAMPLE": self._weights[len(closes["EXAMPLE"]) - 1]}, "step")


def test_daily_loss_blocks_entries_for_one_run_only() -> None:
    # 9 shares lose 3 EUR each on the third day: 2.7% of the account.
    prices = flat_days((50, 50), (50, 50), (50, 47), (47, 47), (47, 47))
    account = msgspec.structs.replace(ACCOUNT, daily_loss_block=0.02)
    result = run(prices, Steps(0.45, 0.45, 0.95, 0.95, 0.95), account)
    # It wants more on the 8th already, but may only buy on the 9th.
    assert [f.time.date().day for f in result.fills if f.quantity > 0] == [6, 9]
