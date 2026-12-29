"""Everything the ledger can record. Positions, cash and all other state follow from these.

Old events stay in the ledger forever: never rename or remove a field, only add new ones with a
default.
"""

from datetime import date, datetime
from decimal import Decimal

import msgspec

from trading.execution.broker import Fill, Order, OrderState


class Event(msgspec.Struct, frozen=True, tag=True, forbid_unknown_fields=True):
    @property
    def key(self) -> str | None:
        """Two events with the same key cannot both be stored."""
        return None


class DayStarted(Event, frozen=True):
    day: date

    @property
    def key(self) -> str:
        return f"started:{self.day}"


class DayMissed(Event, frozen=True):
    """A trading day on which the system did not run."""

    day: date

    @property
    def key(self) -> str:
        return f"missed:{self.day}"


class DayFinished(Event, frozen=True):
    day: date

    @property
    def key(self) -> str:
        return f"finished:{self.day}"


class MoneyMoved(Event, frozen=True):
    """A deposit (positive) or withdrawal (negative), recorded by the user."""

    amount_eur: Decimal
    note: str


class Reconciled(Event, frozen=True):
    """Ledger and broker agreed."""

    day: date


class AccountValued(Event, frozen=True):
    day: date
    equity_eur: Decimal
    capital_eur: Decimal  # money put in so far, up to `capital_cap_eur`


class DrawdownHit(Event, frozen=True):
    day: date


class DrawdownReset(Event, frozen=True):
    """The user allows entries again. Losses are measured afresh from here."""


class Decided(Event, frozen=True):
    day: date
    data_id: str
    instrument: str
    held: int
    quantity: int
    reason: str
    rule: str
    outcome: str
    blocked_by: str | None  # the rule that blocks entries today

    @property
    def key(self) -> str:
        return f"decided:{self.day}"


class Proposal(msgspec.Struct, frozen=True):
    """One order exactly as shown to the user."""

    day: date
    instrument: str
    quantity: int  # signed
    held: int
    is_entry: bool
    can_reject: bool
    limit_price: Decimal
    last_close: Decimal
    reason: str


class Proposed(Event, frozen=True):
    proposal_id: str
    proposal: Proposal

    @property
    def key(self) -> str:
        return f"proposed:{self.proposal_id}"


class Reminded(Event, frozen=True):
    proposal_id: str
    number: int

    @property
    def key(self) -> str:
        return f"reminded:{self.proposal_id}:{self.number}"


class Answered(Event, frozen=True):
    proposal_id: str
    approved: bool

    @property
    def key(self) -> str:
        return f"answered:{self.proposal_id}"


class ProposalClosed(Event, frozen=True):
    """Nothing more will be sent for this proposal."""

    proposal_id: str
    result: str

    @property
    def key(self) -> str:
        return f"proposal-closed:{self.proposal_id}"


class OrderIntended(Event, frozen=True):
    """Written before the order is sent, so that a crash cannot hide it."""

    order: Order
    proposal_id: str

    @property
    def key(self) -> str:
        return f"order:{self.order.order_id}"


class OrderClosed(Event, frozen=True):
    order_id: str
    state: OrderState

    @property
    def key(self) -> str:
        return f"order-closed:{self.order_id}"


class Filled(Event, frozen=True):
    fill: Fill

    @property
    def key(self) -> str:
        return f"fill:{self.fill.fill_id}"


class Frozen(Event, frozen=True):
    reason: str
    by_user: bool = False


class Unfrozen(Event, frozen=True):
    pass


class MessageQueued(Event, frozen=True):
    """A message to the user. It stays queued until Telegram has accepted it."""

    text: str
    alert: str | None = None
    proposal_id: str | None = None  # shows the approval buttons


class MessageSent(Event, frozen=True):
    queued_id: int

    @property
    def key(self) -> str:
        return f"sent:{self.queued_id}"


class UpdateHandled(Event, frozen=True):
    """An incoming Telegram update that must not be handled twice."""

    update_id: int

    @property
    def key(self) -> str:
        return f"update:{self.update_id}"


class ChatFailed(Event, frozen=True):
    error: str


class ChatRecovered(Event, frozen=True):
    pass


AnyEvent = (
    DayStarted
    | DayMissed
    | DayFinished
    | MoneyMoved
    | Reconciled
    | AccountValued
    | DrawdownHit
    | DrawdownReset
    | Decided
    | Proposed
    | Reminded
    | Answered
    | ProposalClosed
    | OrderIntended
    | OrderClosed
    | Filled
    | Frozen
    | Unfrozen
    | MessageQueued
    | MessageSent
    | UpdateHandled
    | ChatFailed
    | ChatRecovered
)


class Entry(msgspec.Struct, frozen=True):
    """An event with its number and the time it was stored."""

    id: int
    time: datetime
    event: AnyEvent
