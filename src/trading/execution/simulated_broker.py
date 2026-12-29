"""A broker in memory. It can be told to fail in the ways a real one does."""

from collections import Counter
from collections.abc import Callable, Mapping
from datetime import datetime
from decimal import Decimal
from enum import Enum

from trading.execution.broker import Fill, Order, OrderState, OrderStatus


class Fault(Enum):
    LOST_BEFORE = "the connection is lost before the order arrives"
    LOST_AFTER = "the connection is lost after the order arrived"
    REJECTED = "the order is rejected"


class SimulatedBroker:
    def __init__(
        self, cash: Decimal, cost: Callable[[Decimal], Decimal], clock: Callable[[], datetime]
    ) -> None:
        self.balance = cash
        self.holdings: Counter[str] = Counter()
        self.received: list[Order] = []
        # Faults
        self.connected = True
        self.next_submit: Fault | None = None
        self.fill_at_most: int | None = None  # shares, for each order
        self.repeat_fills = False

        self._cost = cost
        self._clock = clock
        self._prices: dict[str, Decimal] = {}
        self._states: dict[str, OrderState] = {}
        self._fills: dict[str, list[Fill]] = {}

    def set_price(self, instrument: str, price: Decimal | None) -> None:
        """None means that the instrument is not trading."""
        if price is None:
            self._prices.pop(instrument, None)
        else:
            self._prices[instrument] = price
        self._match()

    def submit(self, order: Order) -> None:
        self._check_connection()
        fault, self.next_submit = self.next_submit, None
        if fault is Fault.LOST_BEFORE:
            self.connected = False
            raise ConnectionError("lost")
        self.received.append(order)
        self._fills.setdefault(order.order_id, [])
        self._states[order.order_id] = (
            OrderState.REJECTED if fault is Fault.REJECTED else OrderState.WORKING
        )
        self._match()
        if fault is Fault.LOST_AFTER:
            self.connected = False
            raise ConnectionError("lost")

    def cancel(self, order_id: str) -> None:
        self._check_connection()
        self._match()
        if self._states.get(order_id) is OrderState.WORKING:
            self._states[order_id] = OrderState.CANCELLED

    def status(self, order_id: str) -> OrderStatus | None:
        self._check_connection()
        self._match()
        if order_id not in self._states:
            return None
        fills = self._fills[order_id] * (2 if self.repeat_fills else 1)
        return OrderStatus(self._states[order_id], fills)

    def open_orders(self) -> list[str]:
        self._check_connection()
        self._match()
        return [name for name, state in self._states.items() if state is OrderState.WORKING]

    def positions(self) -> Mapping[str, int]:
        self._check_connection()
        return {name: shares for name, shares in self.holdings.items() if shares}

    def cash(self) -> Decimal:
        self._check_connection()
        return self.balance

    def _check_connection(self) -> None:
        if not self.connected:
            raise ConnectionError("the simulated broker is disconnected")

    def _match(self) -> None:
        for order in self.received:
            if self._states[order.order_id] is not OrderState.WORKING:
                continue
            if self._clock() >= order.expires_at:
                self._states[order.order_id] = OrderState.CANCELLED
            else:
                self._try_to_fill(order)

    def _try_to_fill(self, order: Order) -> None:
        price = self._prices.get(order.instrument)
        if price is None or self._fills[order.order_id]:
            return
        buying = order.quantity > 0
        limit = order.limit_price
        if limit is not None and (price > limit if buying else price < limit):
            return
        shares = abs(order.quantity)
        if self.fill_at_most is not None:
            shares = min(shares, self.fill_at_most)
        if shares == 0:
            return
        quantity = shares if buying else -shares
        cost = self._cost(shares * price)
        self._fills[order.order_id].append(
            Fill(f"{order.order_id}-1", order.order_id, order.instrument, quantity, price, cost)
        )
        self.holdings[order.instrument] += quantity
        self.balance -= quantity * price + cost
        if quantity == order.quantity:
            self._states[order.order_id] = OrderState.FILLED
