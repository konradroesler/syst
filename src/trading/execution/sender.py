"""Sends orders at most once and keeps the ledger in step with the broker."""

from trading.execution.broker import Broker, Order, OrderState
from trading.ledger.events import OrderClosed, OrderIntended, Unfrozen
from trading.ledger.ledger import Ledger
from trading.ledger.state import LedgerState


class Sender:
    def __init__(self, ledger: Ledger, broker: Broker) -> None:
        self._ledger = ledger
        self._broker = broker

    def send(self, order: Order, proposal_id: str) -> None:
        """Record the intention, then send.

        After a crash or a lost connection the order stays open in the ledger, and its ID cannot
        be used again. `settle` then asks the broker what happened to it.
        """
        self._ledger.append(OrderIntended(order, proposal_id))
        try:
            self._broker.submit(order)
        except ConnectionError:
            return  # not lost: the order is open in the ledger, and `settle` will ask

    def settle(self) -> list[str]:
        """Record what happened to every open order. Returns those the broker does not know."""
        unknown = []
        for order_id, order in self._ledger.state().open_orders.items():
            status = self._broker.status(order_id)
            if status is None:
                unknown.append(order_id)
                continue
            for fill in status.fills:
                self._ledger.record_fill(fill)
            complete = self._ledger.state().filled(order_id) == order.quantity
            if status.state is OrderState.WORKING:
                continue
            if status.state is OrderState.FILLED and not complete:
                continue  # some fills are still on their way
            self._ledger.append(OrderClosed(order_id, status.state))
        return unknown


def differences(state: LedgerState, broker: Broker) -> list[str]:
    """Everything on which ledger and broker disagree. Nothing is corrected."""
    found = []
    held = broker.positions()
    for name in sorted({*state.positions, *held}):
        ours, theirs = state.positions.get(name, 0), held.get(name, 0)
        if ours != theirs:
            found.append(f"{name}: ledger {ours} shares, broker {theirs}")
    cash = broker.cash()
    if cash != state.broker_cash:
        found.append(f"cash: ledger {state.broker_cash} EUR, broker {cash} EUR")
    ours_open, theirs_open = set(state.open_orders), set(broker.open_orders())
    found += [f"order {name}: open only at the broker" for name in sorted(theirs_open - ours_open)]
    found += [f"order {name}: open only in the ledger" for name in sorted(ours_open - theirs_open)]
    return found


def resume(ledger: Ledger, broker: Broker) -> list[str]:
    """Lift a freeze if ledger and broker agree. Only the user's command may call this.

    An order the broker has no record of is closed here, because the user has looked at it.
    """
    for order_id in Sender(ledger, broker).settle():
        ledger.append(OrderClosed(order_id, OrderState.NEVER_ARRIVED))
    found = differences(ledger.state(), broker)
    if not found:
        ledger.append(Unfrozen())
    return found
