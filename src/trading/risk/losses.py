"""Drawdown and daily loss of the account, without the effect of deposits and withdrawals."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from itertools import pairwise

from trading.risk.check import Restrictions, RiskLimits


@dataclass(frozen=True)
class AccountValue:
    """Equity on one day, and the money paid in since the day before (negative: paid out)."""

    equity_eur: Decimal
    paid_in_eur: Decimal = Decimal(0)


@dataclass(frozen=True)
class Losses:
    """Positive fractions. Zero if there is no loss."""

    drawdown: Decimal
    last_day: Decimal


def measure_losses(values: Sequence[AccountValue]) -> Losses:
    """Losses at the last value, against the highest one and the one before."""
    level = peak = Decimal(1)
    change = Decimal(1)
    for old, new in pairwise(values):
        if old.equity_eur <= 0:
            raise ValueError("equity is not positive, so a loss cannot be measured")
        change = (new.equity_eur - new.paid_in_eur) / old.equity_eur
        level *= change
        peak = max(peak, level)
    return Losses(drawdown=1 - level / peak, last_day=max(1 - change, Decimal(0)))


def restrictions(losses: Losses, limits: RiskLimits, *, drawdown_already_hit: bool) -> Restrictions:
    """What the losses forbid today. A drawdown stays in force until it is reset by hand."""
    if drawdown_already_hit or losses.drawdown >= limits.max_drawdown:
        return Restrictions(exit_all=True)
    if losses.last_day >= limits.daily_loss_block:
        return Restrictions(block_entries="daily_loss_block")
    return Restrictions()
