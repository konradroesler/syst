"""What the daily run needs from a broker. IBKR and the simulated broker both provide it."""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Protocol

import msgspec


class OrderState(Enum):
    WORKING = "working"
    FILLED = "filled"
    CANCELLED = "cancelled"  # by us, by its expiry or by the broker; may be partly filled
    REJECTED = "rejected"
    NEVER_ARRIVED = "never_arrived"  # only set by the user's /resume, never by the system


class Order(msgspec.Struct, frozen=True):
    """`quantity` is signed: positive buys, negative sells. Without a limit: a market order."""

    order_id: str
    instrument: str
    quantity: int
    limit_price: Decimal | None
    expires_at: datetime  # the broker cancels it then, even if the laptop is off


class Fill(msgspec.Struct, frozen=True):
    fill_id: str
    order_id: str
    instrument: str
    quantity: int  # signed
    price: Decimal
    cost_eur: Decimal


@dataclass(frozen=True)
class OrderStatus:
    state: OrderState
    fills: Sequence[Fill]


class Broker(Protocol):
    """Every method raises ConnectionError if the broker cannot be reached."""

    def submit(self, order: Order) -> None:
        """After a ConnectionError the order may or may not have arrived."""
        ...

    def cancel(self, order_id: str) -> None:
        """Ask for a cancellation. Only `status` tells whether it worked."""
        ...

    def status(self, order_id: str) -> OrderStatus | None:
        """None if the broker has no record of the order."""
        ...

    def open_orders(self) -> Collection[str]: ...

    def positions(self) -> Mapping[str, int]:
        """Whole shares, without instruments that are not held."""
        ...

    def cash(self) -> Decimal: ...
