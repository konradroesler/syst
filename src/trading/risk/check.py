"""Risk check: the only path from a target position to an order.

Limits are applied in a fixed order. Each one can only move a target towards zero or keep the
current position, never enlarge it.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum


class Outcome(Enum):
    APPROVED = "approved"
    REDUCED = "reduced"
    BLOCKED = "blocked"


@dataclass(frozen=True)
class RiskLimits:
    allow_short: bool
    max_gross_weight: Decimal
    max_effective_exposure: Decimal
    min_order_eur: Decimal
    max_drawdown: Decimal
    daily_loss_block: Decimal


@dataclass(frozen=True)
class Restrictions:
    """What is forbidden today, whatever the strategy wants."""

    exit_all: bool = False  # the drawdown limit was hit
    block_entries: str | None = None  # the rule that blocks them


@dataclass(frozen=True)
class RiskDecision:
    """The position the system may hold, and the rule that decided it."""

    shares: int
    outcome: Outcome
    rule: str


NO_RESTRICTIONS = Restrictions()


def check_targets(
    *,
    targets: Mapping[str, int],
    current: Mapping[str, int],
    prices: Mapping[str, Decimal],
    leverage: Mapping[str, Decimal],
    equity: Decimal,
    limits: RiskLimits,
    restricted: Restrictions = NO_RESTRICTIONS,
) -> dict[str, RiskDecision]:
    """Check target positions (whole shares, signed) for the whole portfolio at once."""
    missing = [name for name, shares in current.items() if shares != 0 and name not in targets]
    if missing:
        raise ValueError(f"held positions without a target: {missing}")
    for name in targets:
        if not (prices[name].is_finite() and prices[name] > 0):
            raise ValueError(f"unusable price for {name}: {prices[name]}")

    shares = dict(targets)
    rules = dict.fromkeys(targets, "within limits")

    for name, target in targets.items():
        allowed_shares = _restrict(target, current.get(name, 0), restricted)
        if allowed_shares != target:
            shares[name] = allowed_shares
            rules[name] = restricted.block_entries or "max_drawdown"

    if not limits.allow_short:
        for name, target in shares.items():
            if target < 0:
                shares[name] = 0
                rules[name] = "allow_short"

    usable_equity = max(equity, Decimal(0))
    ones = dict.fromkeys(targets, Decimal(1))
    for rule, factors, limit in (
        ("max_gross_weight", ones, limits.max_gross_weight),
        ("max_effective_exposure", leverage, limits.max_effective_exposure),
    ):
        exposure = sum(
            (abs(shares[name] * prices[name] * factors[name]) for name in shares), Decimal(0)
        )
        allowed = limit * usable_equity
        if exposure > allowed:
            for name, target in shares.items():
                # Multiply before dividing: a rounded ratio could lose a whole share.
                # int() cuts towards zero, so rounding never adds exposure.
                shares[name] = int(target * allowed / exposure)
                if shares[name] != target:
                    rules[name] = rule

    for name, target in shares.items():
        held = current.get(name, 0)
        base = _kept(target, held)
        added = abs(target) - abs(base)
        if added > 0 and added * prices[name] < limits.min_order_eur:
            shares[name] = base
            rules[name] = "min_order_eur"

    return {
        name: RiskDecision(
            shares=shares[name],
            outcome=_outcome(targets[name], shares[name], current.get(name, 0)),
            rule=rules[name],
        )
        for name in targets
    }


def _restrict(target: int, held: int, restricted: Restrictions) -> int:
    if restricted.exit_all:
        return 0
    if restricted.block_entries and abs(target) > abs(_kept(target, held)):
        return _kept(target, held)
    return target


def _kept(target: int, held: int) -> int:
    """What remains after the exit part of an order. Changing sides closes to zero first."""
    return held if held * target > 0 else 0


def _outcome(requested: int, allowed: int, held: int) -> Outcome:
    if allowed == requested:
        return Outcome.APPROVED
    return Outcome.BLOCKED if allowed == held else Outcome.REDUCED
