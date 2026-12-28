"""Approval stage between the risk check and execution."""

from dataclasses import dataclass
from enum import Enum
from typing import Protocol


class Answer(Enum):
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"


@dataclass(frozen=True)
class ProposedOrder:
    """A risk-checked order. `quantity` is signed: positive buys, negative sells."""

    instrument: str
    quantity: int
    reason: str


class Approver(Protocol):
    def ask(self, order: ProposedOrder) -> Answer: ...


class BacktestApprover:
    """Approves everything. Only the backtest may use it: no real order is behind it."""

    def ask(self, order: ProposedOrder) -> Answer:
        return Answer.APPROVED
