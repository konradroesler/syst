from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from daily_harness import ACCOUNT, CONFIG, DAY, NEXT_DAY, SYSTEM, World, with_account

from trading.approval.chat import Reply, Resume
from trading.approval.rules import BERLIN
from trading.config.settings import ExampleStrategySettings, load
from trading.data.synthetic import random_walk
from trading.execution.messages import Alert
from trading.execution.simulated import run_backtest
from trading.execution.simulated_broker import Fault
from trading.ledger.events import DrawdownReset, MoneyMoved, OrderIntended
from trading.strategy.example import ExampleStrategy


def test_approved_entry_goes_out_at_five_past_nine(world: World) -> None:
    world.wish.weight = 0.9
    world.until("08:10")
    text, buttons = world.chat.sent[-1]
    assert buttons == world.proposal[0]
    assert "buy 17 ETF, limit 50.50 EUR" in text
    assert "850.00 EUR" in text
    assert "0% -> 170%" in text
    world.answer(approved=True)
    world.until("09:04")
    assert world.orders == []
    world.until("09:06")
    assert [(o.quantity, o.limit_price) for o in world.orders] == [(17, Decimal("50.50"))]
    world.until("09:45")
    assert "Holding 17 ETF" in world.chat.sent[-1][0]
    assert world.daily.tick()


def test_entry_without_an_answer_expires(world: World) -> None:
    world.wish.weight = 0.9
    world.until("09:06")
    world.answer(approved=True)
    world.until("09:45")
    assert world.orders == []
    assert "no longer open" in world.texts


def test_rejected_entry_is_not_sent(world: World) -> None:
    world.wish.weight = 0.9
    world.until("08:10")
    world.answer(approved=False)
    world.answer(approved=True)  # the first answer counts
    world.until("09:45")
    assert world.orders == []
    assert "already answered" in world.texts


def test_unfilled_entry_ends_at_half_past_nine(world: World) -> None:
    world.wish.weight = 0.9
    world.broker.set_price("ETF", Decimal(52))
    world.until("08:10")
    world.answer(approved=True)
    world.until("09:31")
    world.broker.set_price("ETF", Decimal(50))
    world.until("09:45")
    assert world.shares == 0
    assert world.state.open_orders == {}


def test_exit_reminds_twice_and_goes_out_by_itself(world: World) -> None:
    world.buy()
    world.wish.weight = 0.0
    world.until("08:29")
    assert "Reminder" not in world.texts
    world.until("08:40")
    assert world.texts.count("Reminder") == 1
    world.until("09:04")
    assert world.texts.count("Reminder") == 2
    assert world.shares == 17
    world.until("09:06")
    assert world.shares == 0


def test_rejected_exit_is_asked_again_the_next_day(world: World) -> None:
    world.buy()
    world.wish.weight = 0.0
    world.until("08:10")
    first = world.proposal[0]
    world.answer(approved=False)
    world.until("09:45")
    assert world.shares == 17
    world.until("08:10", date(2020, 1, 6))
    assert world.proposal[0] != first
    world.chat.write(Reply(first, approved=False))  # an old button
    world.until("09:45")
    assert world.shares == 0


def test_unfilled_exit_becomes_a_market_order(world: World) -> None:
    world.buy()
    world.wish.weight = 0.0
    world.broker.set_price("ETF", Decimal(45))  # below the limit of 48.50
    world.until("09:29")
    assert world.shares == 17
    world.until("09:45")
    assert world.shares == 0
    assert world.orders[-1].limit_price is None


def test_rejected_order_is_reported_and_the_exit_still_happens(world: World) -> None:
    world.buy()
    world.wish.weight = 0.0
    world.broker.next_submit = Fault.REJECTED
    world.until("09:29")
    assert "REJECTED" in world.alerts
    assert world.shares == 17  # the market order waits until 09:30
    world.until("09:45")
    assert world.shares == 0


def test_risk_check_is_repeated_before_sending(world: World) -> None:
    world.wish.weight = 0.9
    world.until("08:10")
    world.answer(approved=True)
    # The approved order is now too large for the account.
    world.ledger.append(MoneyMoved(Decimal(-500), "withdrawal"))
    world.broker.balance -= 500
    world.until("09:45")
    assert "RISK_CHECK" in world.alerts
    assert world.orders == []
    assert world.state.frozen is None


def test_exit_that_never_fills_is_reported(world: World) -> None:
    world.buy()
    world.wish.weight = 0.0
    world.broker.set_price("ETF", None)
    world.until("17:10")
    assert "EXIT_UNFILLED" in world.alerts
    assert NEXT_DAY in world.state.finished


def test_late_run_skips_entries(world: World) -> None:
    world.wish.weight = 0.9
    world.jump("09:06")
    world.until("09:45")
    assert world.orders == []
    assert "started too late" in world.texts


def test_late_run_still_sends_exits_until_five(world: World) -> None:
    world.buy()
    world.wish.weight = 0.0
    world.jump("14:00", NEXT_DAY)
    world.until("14:10")
    assert world.shares == 0


def test_no_exit_after_five(world: World) -> None:
    world.buy()
    world.wish.weight = 0.0
    world.jump("17:01", NEXT_DAY)
    world.until("17:10")
    assert world.shares == 17
    assert NEXT_DAY in world.state.finished


def test_entry_approved_in_time_does_not_go_out_after_a_long_sleep(world: World) -> None:
    world.wish.weight = 0.9
    world.until("08:10")
    world.answer(approved=True)
    world.until("08:12")
    world.jump("10:00")
    world.until("10:05")
    assert world.orders == []


def test_missed_days_are_counted(world: World) -> None:
    world.until("09:45")
    world.until("09:45", date(2020, 1, 2))
    world.jump("08:00", date(2020, 1, 8))
    assert world.state.missed == [date(2020, 1, 3), date(2020, 1, 6), date(2020, 1, 7)]
    assert "DAY_MISSED" in world.alerts


def test_nothing_happens_on_a_weekend(world: World) -> None:
    world.jump("08:00", date(2020, 1, 4))
    assert world.daily.tick()
    assert world.state.started == []


def test_telegram_being_down_counts_as_no_answer(world: World) -> None:
    world.buy()
    world.wish.weight = 0.0
    world.chat.available = False
    world.until("09:40")
    assert world.shares == 0
    world.chat.available = True
    world.until("09:45")
    assert Alert.CHAT_UNREACHABLE.value in world.texts
    assert world.texts.count(Alert.CHAT_UNREACHABLE.value) == 1


def test_stop_cancels_an_order_that_waits_at_the_broker(world: World) -> None:
    world.wish.weight = 0.9
    world.broker.set_price("ETF", Decimal(52))
    world.until("08:10")
    world.answer(approved=True)
    world.until("09:10")
    world.stop()
    world.until("09:12")
    world.broker.set_price("ETF", Decimal(50))
    world.until("09:45")
    assert world.shares == 0
    assert world.state.frozen
    assert "FROZEN: /stop" in world.texts


def test_resume_needs_a_matching_broker_and_must_be_newer(world: World) -> None:
    world.broker.balance += 500  # a deposit that nobody recorded
    world.until("08:05")
    assert world.alerts == ["MISMATCH"]
    world.resume()
    world.until("08:06")
    assert world.state.frozen
    assert "Still frozen" in world.texts
    world.ledger.append(MoneyMoved(Decimal(500), "forgotten"))
    world.chat.write(Resume(datetime(2020, 1, 1, tzinfo=BERLIN)))
    world.until("08:07")
    assert world.state.frozen
    world.resume()
    world.until("08:08")
    assert world.state.frozen is None


def test_drawdown_reset_allows_entries_again(world: World) -> None:
    world.buy()
    world.feed.prices = [50.0, 38.0]
    world.broker.set_price("ETF", Decimal(38))
    world.until("09:45")
    world.ledger.append(DrawdownReset())
    world.until("08:10", date(2020, 1, 6))
    assert world.proposal[1].is_entry
    assert world.alerts.count("DRAWDOWN") == 1


def test_deposit_does_not_hide_a_drawdown(tmp_path: Path) -> None:
    world = World(tmp_path, account=with_account(capital_cap_eur=5000))
    world.buy()
    world.ledger.append(MoneyMoved(Decimal(1000), "more"))
    world.broker.balance += 1000
    world.feed.prices = [50.0, 38.0]
    world.until("08:10")
    assert "DRAWDOWN" in world.alerts


def test_a_large_paper_account_is_traded_like_a_small_one(tmp_path: Path) -> None:
    world = World(tmp_path, deposit=1_000_000)
    world.buy()  # 17 shares, not 17,000
    world.feed.prices = [50.0, 38.0]
    world.until("08:10")
    assert "DRAWDOWN" in world.alerts


def test_approval_settings_are_used(tmp_path: Path) -> None:
    world = World(tmp_path, account=with_account(approve_entries=False))
    world.wish.weight = 0.9
    world.until("09:45")
    assert world.shares == 17


def test_a_crash_at_any_moment_never_sends_an_order_twice(tmp_path: Path) -> None:
    """Restart every minute, and crash after each event that announces an order."""
    world = World(tmp_path)
    world.wish.weight = 0.9
    for minute in range(120):
        world.now = datetime.combine(DAY, time(8), tzinfo=BERLIN) + timedelta(minutes=minute)
        world.restart()
        world.daily.tick()
        if minute == 10:
            world.answer(approved=True)
    assert len(world.orders) == 1
    assert world.shares == 17


def test_a_crash_between_ledger_and_broker_freezes(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.wish.weight = 0.9
    world.until("08:10")
    world.answer(approved=True)

    def crash(order: object) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        patch.setattr(world.broker, "submit", crash)
        world.until("09:06")
    world.restart()
    world.until("09:45")
    assert world.orders == []
    assert "ORDER_UNKNOWN" in world.alerts
    assert sum(isinstance(e.event, OrderIntended) for e in world.ledger.entries()) == 1


def test_an_error_reaches_the_user_even_if_the_ledger_is_broken(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*events: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(world.ledger, "append", broken)
    world.now += timedelta(minutes=1)
    with pytest.raises(OSError, match="disk full"):
        world.run_to_the_end()
    assert Alert.SOFTWARE_ERROR.value in world.texts


def test_every_alert_is_in_the_runbook() -> None:
    runbook = (CONFIG.parent / "docs" / "runbook.md").read_text()
    for alert in Alert:
        assert f"\n## {alert.value}\n" in runbook


class Closes:
    """Feeds the closes before each day."""

    def __init__(self, closes: Mapping[date, float]) -> None:
        self._closes = closes

    def before(self, day: date) -> Sequence[float]:
        return [value for d, value in self._closes.items() if d < day]


def test_daily_run_trades_exactly_like_the_backtest(tmp_path: Path) -> None:
    settings = load(CONFIG / "strategies" / "example.toml", ExampleStrategySettings)
    prices = random_walk(seed=5, days=150)
    trade_from = prices[40].day
    backtest = run_backtest(
        strategy=ExampleStrategy(settings),
        prices=prices,
        account=ACCOUNT,
        system=SYSTEM,
        sizing=settings.sizing_rules(),
        trade_from=trade_from,
        leverage_factor=Decimal(2),
        symbol="ETF",
    )
    world = World(
        tmp_path,
        strategy=ExampleStrategy(settings),
        sizing=settings.sizing_rules(),
        first_day=trade_from,
    )
    closes = Closes({p.day: float(p.close) for p in prices})
    for price in prices[40:]:
        world.broker.set_price("ETF", None)
        world.feed.prices = list(closes.before(price.day))
        world.now = datetime.combine(price.day, time(8), tzinfo=BERLIN)
        for _ in range(4):
            world.daily.tick()
        if price.day in world.state.decisions and world.state.decisions[price.day].quantity:
            world.answer(approved=True)
            world.daily.tick()
        world.broker.set_price("ETF", price.open)
        for clock in ("09:05", "09:06", "09:30", "09:31", "09:32", "09:33", "09:45"):
            world.now = datetime.combine(price.day, time.fromisoformat(clock), tzinfo=BERLIN)
            world.daily.tick()
    state = world.state
    assert state.frozen is None
    daily = [
        (state.fill_times[f.fill_id].astimezone(BERLIN).date(), f.quantity, f.price, f.cost_eur)
        for fills in state.fills.values()
        for f in fills
    ]
    expected = [
        (f.time.astimezone(BERLIN).date(), f.quantity, f.price, f.cost_eur) for f in backtest.fills
    ]
    assert len(expected) >= 6
    assert daily == expected
