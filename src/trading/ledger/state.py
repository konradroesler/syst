"""The present, derived from the events of the ledger."""

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from trading.execution.broker import Fill, Order, OrderState
from trading.ledger.events import (
    AccountValued,
    Answered,
    ChatFailed,
    ChatRecovered,
    DayFinished,
    DayMissed,
    DayStarted,
    Decided,
    DrawdownHit,
    DrawdownReset,
    Entry,
    Filled,
    Frozen,
    MessageQueued,
    MessageSent,
    MoneyMoved,
    OrderClosed,
    OrderIntended,
    Proposal,
    ProposalClosed,
    Proposed,
    Reconciled,
    Reminded,
    Unfrozen,
    UpdateHandled,
)


class LedgerError(Exception):
    """The ledger would contradict itself."""


@dataclass(frozen=True)
class FrozenSince:
    time: datetime
    reason: str
    by_konrad: bool


@dataclass
class ProposalState:
    proposal: Proposal
    approved: bool | None = None  # None: no answer
    result: str | None = None  # None: still active
    reminders: int = 0
    order_ids: list[str] = field(default_factory=list)


@dataclass
class LedgerState:
    deposits: Decimal = Decimal(0)
    traded_cash: Decimal = Decimal(0)  # from purchases, sales and costs
    holdings: Counter[str] = field(default_factory=Counter)
    orders: dict[str, Order] = field(default_factory=dict)
    fills: dict[str, list[Fill]] = field(default_factory=dict)
    fill_times: dict[str, datetime] = field(default_factory=dict)
    closed_orders: dict[str, OrderState] = field(default_factory=dict)
    proposals: dict[str, ProposalState] = field(default_factory=dict)
    decisions: dict[date, Decided] = field(default_factory=dict)
    valuations: list[AccountValued] = field(default_factory=list)  # since the last reset
    drawdown_hit: bool = False
    frozen: FrozenSince | None = None
    started: list[date] = field(default_factory=list)
    finished: set[date] = field(default_factory=set)
    missed: list[date] = field(default_factory=list)
    reconciled: set[date] = field(default_factory=set)
    unsent: dict[int, MessageQueued] = field(default_factory=dict)
    alerts: list[tuple[datetime, str]] = field(default_factory=list)
    last_update: int | None = None
    chat_failed_since: datetime | None = None

    @property
    def positions(self) -> Mapping[str, int]:
        return {name: shares for name, shares in self.holdings.items() if shares}

    @property
    def open_orders(self) -> dict[str, Order]:
        return {name: o for name, o in self.orders.items() if name not in self.closed_orders}

    @property
    def broker_cash(self) -> Decimal:
        """What the broker account should contain."""
        return self.deposits + self.traded_cash

    def capital(self, cap: Decimal) -> Decimal:
        return min(self.deposits, cap)

    def cash(self, cap: Decimal) -> Decimal:
        """What the system may use. Deposits above the cap are ignored, profits are kept."""
        return self.capital(cap) + self.traded_cash

    def filled(self, order_id: str) -> int:
        return sum(fill.quantity for fill in self.fills.get(order_id, []))


def derive(entries: Iterable[Entry]) -> LedgerState:
    state = LedgerState()
    for entry in entries:
        apply(state, entry)
    return state


def apply(state: LedgerState, entry: Entry) -> None:
    match entry.event:
        case MoneyMoved(amount_eur=amount):
            state.deposits += amount
        case OrderIntended(order=order, proposal_id=proposal_id):
            if state.frozen:
                raise LedgerError(f"order {order.order_id} was recorded while frozen")
            state.orders[order.order_id] = order
            if proposal_id in state.proposals:
                state.proposals[proposal_id].order_ids.append(order.order_id)
        case Filled(fill=fill):
            _apply_fill(state, fill, entry.time)
        case OrderClosed(order_id=order_id, state=closed):
            if order_id not in state.orders:
                raise LedgerError(f"order {order_id} was closed but never intended")
            state.closed_orders[order_id] = closed
        case Proposed(proposal_id=proposal_id, proposal=proposal):
            state.proposals[proposal_id] = ProposalState(proposal)
        case Answered(proposal_id=proposal_id, approved=approved):
            state.proposals[proposal_id].approved = approved
        case Reminded(proposal_id=proposal_id, number=number):
            state.proposals[proposal_id].reminders = number
        case ProposalClosed(proposal_id=proposal_id, result=result):
            state.proposals[proposal_id].result = result
        case Decided() as decided:
            state.decisions[decided.day] = decided
        case AccountValued() as valued:
            state.valuations.append(valued)
        case DrawdownHit():
            state.drawdown_hit = True
        case DrawdownReset():
            state.drawdown_hit = False
            state.valuations.clear()
        case Frozen(reason=reason, by_konrad=by_konrad):
            state.frozen = FrozenSince(entry.time, reason, by_konrad)
        case Unfrozen():
            state.frozen = None
        case DayStarted(day=day):
            state.started.append(day)
        case DayMissed(day=day):
            state.missed.append(day)
        case DayFinished(day=day):
            state.finished.add(day)
        case Reconciled(day=day):
            state.reconciled.add(day)
        case MessageQueued() as message:
            state.unsent[entry.id] = message
            if message.alert:
                state.alerts.append((entry.time, message.alert))
        case MessageSent(queued_id=queued_id):
            del state.unsent[queued_id]
        case UpdateHandled(update_id=update_id):
            state.last_update = max(update_id, state.last_update or 0)
        case ChatFailed():
            state.chat_failed_since = state.chat_failed_since or entry.time
        case ChatRecovered():
            state.chat_failed_since = None


def _apply_fill(state: LedgerState, fill: Fill, time: datetime) -> None:
    order = state.orders.get(fill.order_id)
    if order is None or order.instrument != fill.instrument:
        raise LedgerError(f"fill {fill.fill_id} does not belong to an order in the ledger")
    total = state.filled(fill.order_id) + fill.quantity
    if fill.quantity * order.quantity <= 0 or abs(total) > abs(order.quantity):
        raise LedgerError(f"fill {fill.fill_id} does not fit order {fill.order_id}")
    state.fills.setdefault(fill.order_id, []).append(fill)
    state.fill_times[fill.fill_id] = time
    state.holdings[fill.instrument] += fill.quantity
    state.traded_cash -= fill.quantity * fill.price + fill.cost_eur
