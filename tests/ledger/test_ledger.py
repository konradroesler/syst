import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import msgspec
import pytest

from trading.execution.broker import Fill, Order, OrderState
from trading.ledger.events import (
    DayStarted,
    DrawdownHit,
    MoneyMoved,
    OrderClosed,
    OrderIntended,
    Unfrozen,
)
from trading.ledger.ledger import FrozenError, Ledger, LedgerError

NOW = datetime(2020, 1, 2, 8, tzinfo=UTC)
BUY = Order("a-limit", "ETF", 10, limit_price=Decimal("50.50"), expires_at=NOW)
FILL = Fill("f1", "a-limit", "ETF", 10, Decimal("50.10"), Decimal("1.96"))


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "ledger.sqlite"


@pytest.fixture
def ledger(path: Path) -> Ledger:
    return Ledger(path, clock=lambda: NOW)


def test_positions_and_cash_come_from_the_events(ledger: Ledger, path: Path) -> None:
    ledger.append(MoneyMoved(Decimal(1000), "start"))
    ledger.append(OrderIntended(BUY, "a"))
    assert ledger.record_fill(FILL)
    ledger.append(OrderClosed("a-limit", OrderState.FILLED))
    state = Ledger(path, clock=lambda: NOW).state()  # the same after a restart
    assert state.positions == {"ETF": 10}
    assert state.broker_cash == Decimal("497.04")
    assert state.open_orders == {}


def test_capital_above_the_cap_is_not_used(ledger: Ledger) -> None:
    ledger.append(MoneyMoved(Decimal(1_000_000), "paper account"))
    ledger.append(OrderIntended(BUY, "a"))
    ledger.record_fill(FILL)
    state = ledger.state()
    assert state.cash(cap=Decimal(1000)) == Decimal("497.04")
    assert state.broker_cash == Decimal("999497.04")


def test_the_same_fill_counts_once(ledger: Ledger) -> None:
    ledger.append(OrderIntended(BUY, "a"))
    assert ledger.record_fill(FILL)
    assert not ledger.record_fill(FILL)
    assert ledger.state().positions == {"ETF": 10}


def test_a_changed_fill_is_an_error(ledger: Ledger) -> None:
    ledger.append(OrderIntended(BUY, "a"))
    ledger.record_fill(FILL)
    with pytest.raises(LedgerError, match="differs"):
        ledger.record_fill(msgspec.structs.replace(FILL, quantity=9))


@pytest.mark.parametrize(
    "fill",
    [
        msgspec.structs.replace(FILL, order_id="other"),  # never ordered
        msgspec.structs.replace(FILL, quantity=11),  # more than ordered
        msgspec.structs.replace(FILL, quantity=-10),  # wrong side
        msgspec.structs.replace(FILL, instrument="OTHER"),
    ],
)
def test_impossible_fills_are_refused_and_not_stored(ledger: Ledger, fill: Fill) -> None:
    ledger.append(OrderIntended(BUY, "a"))
    with pytest.raises(LedgerError):
        ledger.record_fill(fill)
    assert ledger.state().positions == {}


def test_an_order_id_is_used_once(ledger: Ledger) -> None:
    ledger.append(OrderIntended(BUY, "a"))
    with pytest.raises(LedgerError, match="already"):
        ledger.append(OrderIntended(BUY, "a"))


def test_no_order_can_be_recorded_while_frozen(ledger: Ledger, path: Path) -> None:
    ledger.freeze("test")
    with pytest.raises(FrozenError):
        Ledger(path, clock=lambda: NOW).append(OrderIntended(BUY, "a"))
    ledger.append(Unfrozen())
    ledger.append(OrderIntended(BUY, "a"))


def test_events_are_stored_together_or_not_at_all(ledger: Ledger) -> None:
    ledger.append(DayStarted(date(2020, 1, 2)))
    with pytest.raises(LedgerError):
        ledger.append(DrawdownHit(date(2020, 1, 2)), DayStarted(date(2020, 1, 2)))
    assert not ledger.state().drawdown_hit


def test_a_change_by_another_process_is_seen(ledger: Ledger, path: Path) -> None:
    assert ledger.state().frozen is None
    Ledger(path, clock=lambda: NOW).freeze("other process")
    frozen = ledger.state().frozen
    assert frozen is not None
    assert frozen.reason == "other process"


@pytest.mark.parametrize("statement", ["delete from events", "update events set data = '{}'"])
def test_events_cannot_be_changed(ledger: Ledger, path: Path, statement: str) -> None:
    ledger.append(MoneyMoved(Decimal(1), "x"))
    with (
        closing(sqlite3.connect(path)) as connection,
        pytest.raises(sqlite3.IntegrityError, match="append-only"),
    ):
        connection.execute(statement)
