"""Turn a target weight into a whole-share position."""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class SizingRules:
    """How a strategy's weights become orders. Comes from the strategy's settings file."""

    vol_target: float | None  # yearly; None switches the volatility target off
    vol_window_days: int
    resize_open_positions: bool
    entry_limit_offset: Decimal  # fraction above the last close
    exit_limit_offset: Decimal = Decimal("0.03")  # fraction below; no effect in a backtest


def whole_share_target(
    weight: float, *, price: Decimal, equity: Decimal, held: int, resize: bool = True
) -> int:
    """Signed whole shares, cut towards zero so that rounding never adds exposure."""
    if not resize and held * weight > 0:
        return held
    return int(Decimal(str(weight)) * equity / price)


def affordable_shares(cash: Decimal, price: Decimal, cost: Callable[[Decimal], Decimal]) -> int:
    """Most shares that `cash` can pay for at `price`, including the cost of the order."""
    shares = max(int(cash / price), 0)
    while shares > 0 and shares * price + cost(shares * price) > cash:
        excess = shares * price + cost(shares * price) - cash
        shares -= max(int(excess / price), 1)
    return max(shares, 0)
