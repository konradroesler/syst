"""Texts sent to the user. Each alert has a section with the same title in docs/runbook.md."""

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from enum import Enum

from trading.approval.rules import BERLIN
from trading.ledger.events import Proposal
from trading.ledger.state import LedgerState


class Alert(Enum):
    DATA_CHECK = "Data check failed"
    MISMATCH = "Ledger and broker disagree"
    ORDER_UNKNOWN = "Order status unknown"
    SOFTWARE_ERROR = "Software error"
    STOPPED = "Stopped by you"
    DRAWDOWN = "Drawdown limit hit"
    DAILY_LOSS = "Daily loss limit hit"
    RISK_CHECK = "Order refused before sending"
    REJECTED = "Order rejected by the broker"
    EXIT_UNFILLED = "Exit not completed"
    BROKER_UNREACHABLE = "Broker unreachable"
    CHAT_UNREACHABLE = "Telegram was unreachable"
    DAY_MISSED = "Trading day missed"


def alert_text(alert: Alert, detail: str) -> str:
    return f"ALERT: {alert.value}\n{detail}"


def proposal_text(
    proposal: Proposal,
    *,
    equity: Decimal,
    leverage: Decimal,
    cost: Callable[[Decimal], Decimal],
    order_time: str,
) -> str:
    value = abs(proposal.quantity) * proposal.last_close

    def exposure(shares: int) -> str:
        return f"{shares * proposal.last_close * leverage / equity:.0%}" if equity > 0 else "?"

    if not proposal.can_reject:
        ending = f"Goes out at {order_time}. Only /stop prevents it."
    elif proposal.is_entry:
        ending = f"Expires at {order_time} without your approval."
    else:
        ending = f"Goes out at {order_time} unless you reject it."
    return "\n".join(
        [
            order_line(proposal),
            f"Reason: {proposal.reason}",
            f"Value about {value:.2f} EUR, expected cost {cost(value)} EUR",
            f"Exposure {exposure(proposal.held)} -> {exposure(proposal.held + proposal.quantity)}",
            ending,
        ]
    )


def order_line(proposal: Proposal) -> str:
    kind = "ENTRY" if proposal.is_entry else "EXIT"
    side = "buy" if proposal.quantity > 0 else "sell"
    return (
        f"{kind}: {side} {abs(proposal.quantity)} {proposal.instrument},"
        f" limit {proposal.limit_price} EUR"
    )


def summary_text(state: LedgerState, day: date, cap: Decimal) -> str:
    lines = [f"Summary {day}"]
    if state.frozen:
        lines.append(f"FROZEN: {state.frozen.reason}")
    if state.drawdown_hit:
        lines.append("Entries are blocked until you reset the drawdown limit.")
    decision = state.decisions.get(day)
    if decision:
        lines.append(f"Decision: {decision.reason}; risk: {decision.rule}")
    else:
        lines.append("No decision was made today.")
    for entry in state.proposals.values():
        if entry.proposal.day == day:
            lines.append(f"{order_line(entry.proposal)}: {entry.result or 'not finished'}")
    for fills in state.fills.values():
        for fill in fills:
            if state.fill_times[fill.fill_id].astimezone(BERLIN).date() == day:
                lines.append(
                    f"Filled {fill.quantity:+} {fill.instrument} at {fill.price},"
                    f" cost {fill.cost_eur} EUR"
                )
    positions = ", ".join(f"{shares} {name}" for name, shares in state.positions.items())
    lines.append(f"Holding {positions or 'nothing'}, cash {state.cash(cap)} EUR")
    if state.valuations:
        lines.append(f"Equity at the last close: {state.valuations[-1].equity_eur} EUR")
    if state.missed:
        lines.append(f"Trading days missed so far: {len(state.missed)}")
    return "\n".join(lines)
