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


@dataclass(frozen=True)
class RiskDecision:
    """The position the system may hold, and the rule that decided it."""

    shares: int
    outcome: Outcome
    rule: str


def check_targets(
    *,
    targets: Mapping[str, int],
    current: Mapping[str, int],
    prices: Mapping[str, Decimal],
    leverage: Mapping[str, Decimal],
    equity: Decimal,
    limits: RiskLimits,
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
        # What remains after the exit part of the order. Changing sides closes to zero first.
        base = held if held * target > 0 else 0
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


def _outcome(requested: int, allowed: int, held: int) -> Outcome:
    if allowed == requested:
        return Outcome.APPROVED
    return Outcome.BLOCKED if allowed == held else Outcome.REDUCED
