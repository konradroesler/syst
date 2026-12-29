"""Triggers every row of the risk table in SPEC.md in a whole trading day (`just check-risk`)."""

from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest
from daily_harness import NEXT_DAY, World, risk_table, with_account

from trading.execution.decision import Rules
from trading.execution.simulated_broker import Fault

row = pytest.mark.risk_row


@row("Equity 20% below its peak")
def test_drawdown_sells_everything_and_blocks_entries_until_the_reset(world: World) -> None:
    world.buy()
    world.feed.prices = [50.0, 38.0]  # equity 794
    world.broker.set_price("ETF", Decimal(38))
    world.until("08:10")
    assert "DRAWDOWN" in world.alerts
    assert not world.proposal[1].can_reject
    world.answer(approved=False)  # has no effect
    world.until("09:45")
    assert world.shares == 0
    # The strategy still wants to buy, days later and at a better price.
    for day in (6, 7):
        world.feed.prices = [*world.feed.prices, 60.0]
        world.until("09:45", NEXT_DAY.replace(day=day))
    assert len(world.orders) == 2
    assert len(world.state.proposals) == 2  # no new entry was even proposed
    assert world.state.drawdown_hit


@row("Equity down 5% in one day")
def test_daily_loss_blocks_entries_for_one_run(tmp_path: Path) -> None:
    world = World(tmp_path, account=with_account(min_order_eur=100))
    world.rules = _resizing(world)
    world.restart()
    world.wish.weight = 0.6
    world.until("08:10")
    world.answer(approved=True)
    world.until("09:45")
    held = world.shares
    world.feed.prices = [50.0, 45.0]  # 5.7% of the account
    world.broker.set_price("ETF", Decimal(45))
    world.wish.weight = 0.9
    world.until("09:45", NEXT_DAY)
    assert "DAILY_LOSS" in world.alerts
    assert world.shares == held
    assert len(world.state.proposals) == 1  # not even asked
    world.until("08:10", NEXT_DAY.replace(day=6))
    assert world.proposal[1].is_entry  # allowed again


def _resizing(world: World) -> Rules:
    return replace(world.rules, sizing=replace(world.rules.sizing, resize_open_positions=True))


@row("Order would exceed an exposure limit")
def test_exposure_limit_reduces_or_blocks_the_order(tmp_path: Path) -> None:
    # At 2x leverage, an exposure of 1.0 leaves half of the account.
    reduced = World(tmp_path / "a", account=with_account(max_effective_exposure=1.0))
    reduced.wish.weight = 0.9
    reduced.until("08:10")
    assert reduced.proposal[1].quantity == 10
    assert "max_effective_exposure" in reduced.proposal[1].reason
    # What is left is below the smallest order.
    blocked = World(tmp_path / "b", account=with_account(max_effective_exposure=0.5))
    blocked.wish.weight = 0.9
    blocked.until("09:45")
    assert blocked.state.proposals == {}
    assert blocked.orders == []


@row("Data check fails")
def test_failed_data_check_blocks_entries_but_not_exits(world: World) -> None:
    world.wish.weight = 0.9
    world.feed.problems = ["ETF 2020-01-01 missing_day: no value"]
    world.until("09:45")
    assert "DATA_CHECK" in world.alerts
    assert "missing_day" in world.texts
    assert world.state.proposals == {}  # not even asked
    world.feed.problems = []
    world.until("08:10", NEXT_DAY)
    world.answer(approved=True)
    world.until("09:45")
    world.feed.problems = ["still broken"]
    world.wish.weight = 0.0
    world.until("09:45", NEXT_DAY.replace(day=6))
    assert world.shares == 0


@row("Ledger and broker disagree")
def test_mismatch_freezes_even_a_drawdown_exit(world: World) -> None:
    world.buy()
    world.feed.prices = [50.0, 30.0]
    world.until("08:10")
    world.broker.holdings["ETF"] = 16  # after the exit was planned
    world.until("09:45")
    assert "MISMATCH" in world.alerts
    assert "ledger 17 shares, broker 16" in world.texts
    assert len(world.orders) == 1  # only the purchase
    world.until("17:10", NEXT_DAY.replace(day=6))  # the freeze lasts
    assert len(world.orders) == 1


@row("Order status unknown after a disconnect")
def test_order_that_arrived_is_found_and_not_sent_again(world: World) -> None:
    world.wish.weight = 0.9
    world.until("08:10")
    world.answer(approved=True)
    world.broker.next_submit = Fault.LOST_AFTER
    world.until("09:10")
    assert "BROKER_UNREACHABLE" in world.alerts
    world.restart()
    world.until("09:15")
    world.broker.connected = True
    world.until("09:45")
    assert len(world.orders) == 1
    assert world.state.positions == {"ETF": 17}
    assert world.state.frozen is None


@row("Order status unknown after a disconnect")
def test_order_the_broker_never_saw_freezes_and_is_not_sent_again(world: World) -> None:
    world.wish.weight = 0.9
    world.until("08:10")
    world.answer(approved=True)
    world.broker.next_submit = Fault.LOST_BEFORE
    world.until("09:05")
    world.broker.connected = True
    world.until("09:45")
    assert "ORDER_UNKNOWN" in world.alerts
    assert world.state.frozen
    assert world.orders == []


@row("Partial fill")
def test_partial_entry_is_kept_and_the_rest_cancelled(world: World) -> None:
    world.wish.weight = 0.9
    world.broker.fill_at_most = 5
    world.until("08:10")
    world.answer(approved=True)
    world.until("09:45")
    assert world.shares == 5
    assert world.state.open_orders == {}
    assert len(world.orders) == 1
    assert "5 of 17 filled" in world.texts


@row("Partial fill")
def test_partial_exit_is_continued_until_nothing_is_left(world: World) -> None:
    world.buy()
    world.wish.weight = 0.0
    world.broker.fill_at_most = 5
    world.until("09:29")
    assert world.shares == 12
    world.broker.fill_at_most = None
    world.until("09:45")
    assert world.shares == 0
    assert [(o.quantity, o.limit_price) for o in world.orders[1:]] == [
        (-17, Decimal("48.50")),
        (-12, None),
    ]


@row("Software error")
def test_software_error_freezes_and_changes_nothing(world: World) -> None:
    world.buy()
    world.wish.weight = 0.0
    world.feed.error = RuntimeError("a bug")
    with pytest.raises(RuntimeError, match="a bug"):
        world.run_to_the_end()
    assert "SOFTWARE_ERROR" in world.alerts
    assert "a bug" in world.texts
    world.feed.error = None
    world.restart()
    world.until("17:10")
    assert world.shares == 17
    assert len(world.orders) == 1


@row("You send `/stop`")
def test_stop_holds_all_orders_until_resume(world: World) -> None:
    world.buy()
    world.wish.weight = 0.0
    world.until("08:10")
    world.stop()
    world.until("09:20")
    assert len(world.orders) == 1  # the automatic exit did not go out
    assert "STOPPED" in world.alerts
    world.resume()
    world.until("09:25")
    assert world.shares == 0


def test_every_row_has_a_test() -> None:
    text = Path(__file__).read_text()
    for event, _ in risk_table():
        assert f'@row("{event}")' in text
