from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from trading.execution.broker import Order, OrderState
from trading.execution.sender import Sender, differences, resume
from trading.execution.simulated_broker import Fault, SimulatedBroker
from trading.ledger.events import MoneyMoved
from trading.ledger.ledger import FrozenError, Ledger

START = datetime(2020, 1, 2, 8, 5, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def broker(clock: Clock) -> SimulatedBroker:
    broker = SimulatedBroker(Decimal(1000), cost=lambda _: Decimal(2), clock=clock)
    broker.set_price("ETF", Decimal(50))
    return broker


@pytest.fixture
def ledger(tmp_path: Path, clock: Clock) -> Ledger:
    ledger = Ledger(tmp_path / "ledger.sqlite", clock=clock)
    ledger.append(MoneyMoved(Decimal(1000), "start"))
    return ledger


@pytest.fixture
def sender(ledger: Ledger, broker: SimulatedBroker) -> Sender:
    return Sender(ledger, broker)


def buy(limit: int = 51, quantity: int = 10) -> Order:
    return Order("a-limit", "ETF", quantity, Decimal(limit), START + timedelta(minutes=25))


def test_filled_order_matches_the_broker(
    sender: Sender, ledger: Ledger, broker: SimulatedBroker
) -> None:
    sender.send(buy(), "a")
    assert sender.settle() == []
    state = ledger.state()
    assert state.positions == {"ETF": 10}
    assert state.open_orders == {}
    assert differences(state, broker) == []


def test_unfilled_order_expires_at_the_broker(sender: Sender, ledger: Ledger, clock: Clock) -> None:
    sender.send(buy(limit=49), "a")
    sender.settle()
    assert list(ledger.state().open_orders) == ["a-limit"]
    clock.now += timedelta(minutes=25)
    sender.settle()
    assert ledger.state().closed_orders == {"a-limit": OrderState.CANCELLED}
    assert ledger.state().positions == {}


def test_partial_fill_is_kept(sender: Sender, ledger: Ledger, broker: SimulatedBroker) -> None:
    broker.fill_at_most = 4
    sender.send(buy(), "a")
    sender.settle()
    assert ledger.state().positions == {"ETF": 4}
    assert list(ledger.state().open_orders) == ["a-limit"]


def test_duplicate_message_counts_once(
    sender: Sender, ledger: Ledger, broker: SimulatedBroker
) -> None:
    broker.repeat_fills = True
    sender.send(buy(), "a")
    sender.settle()
    assert ledger.state().positions == {"ETF": 10}


def test_order_that_arrived_before_the_disconnect_is_not_sent_again(
    sender: Sender, ledger: Ledger, broker: SimulatedBroker
) -> None:
    broker.next_submit = Fault.LOST_AFTER
    sender.send(buy(), "a")  # nobody knows yet whether it arrived
    assert list(ledger.state().open_orders) == ["a-limit"]
    with pytest.raises(ConnectionError):
        sender.settle()
    broker.connected = True
    assert sender.settle() == []
    assert ledger.state().positions == {"ETF": 10}
    assert [order.order_id for order in broker.received] == ["a-limit"]


def test_order_that_never_arrived_is_reported_and_not_sent_again(
    sender: Sender, ledger: Ledger, broker: SimulatedBroker
) -> None:
    broker.next_submit = Fault.LOST_BEFORE
    sender.send(buy(), "a")
    broker.connected = True
    assert sender.settle() == ["a-limit"]
    assert list(ledger.state().open_orders) == ["a-limit"]  # still open: it is not a guess
    assert broker.received == []


def test_nothing_is_sent_while_frozen(
    sender: Sender, ledger: Ledger, broker: SimulatedBroker
) -> None:
    ledger.freeze("test")
    with pytest.raises(FrozenError):
        sender.send(buy(), "a")
    assert broker.received == []


def test_differences_name_what_is_wrong(ledger: Ledger, broker: SimulatedBroker) -> None:
    assert differences(ledger.state(), broker) == []
    broker.holdings["ETF"] = 3
    broker.balance += 500
    broker.submit(Order("foreign", "ETF", 1, Decimal(1), START + timedelta(hours=1)))
    found = " | ".join(differences(ledger.state(), broker))
    assert "ETF" in found
    assert "cash" in found
    assert "foreign" in found


def test_resume_needs_a_matching_broker(
    sender: Sender, ledger: Ledger, broker: SimulatedBroker
) -> None:
    ledger.freeze("test")
    broker.balance += 500
    assert resume(ledger, broker) != []
    assert ledger.state().frozen
    ledger.append(MoneyMoved(Decimal(500), "forgotten deposit"))
    assert resume(ledger, broker) == []
    assert not ledger.state().frozen


def test_resume_closes_an_order_that_never_arrived(
    sender: Sender, ledger: Ledger, broker: SimulatedBroker
) -> None:
    broker.next_submit = Fault.LOST_BEFORE
    sender.send(buy(), "a")
    broker.connected = True
    ledger.freeze("unknown order")
    assert resume(ledger, broker) == []
    assert ledger.state().closed_orders == {"a-limit": OrderState.NEVER_ARRIVED}
