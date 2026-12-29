"""One day's decision: strategy, sizing and risk check. The same in every mode."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_DOWN, ROUND_UP, Decimal

from trading.risk.check import Outcome, Restrictions, RiskDecision, RiskLimits, check_targets
from trading.sizing.volatility import scale_weight, yearly_volatility
from trading.sizing.whole_shares import SizingRules, affordable_shares, whole_share_target
from trading.strategy.base import Strategy


@dataclass(frozen=True)
class Rules:
    """Everything that stays the same from day to day."""

    strategy: Strategy
    sizing: SizingRules
    limits: RiskLimits
    cost: Callable[[Decimal], Decimal]  # order value -> cost, in EUR
    traded: str
    leverage: Decimal
    price_decimals: int


@dataclass(frozen=True)
class DayDecision:
    """`quantity` is signed: positive buys, negative sells, zero means no order."""

    quantity: int
    held: int
    is_entry: bool
    limit_price: Decimal
    last_close: Decimal
    reason: str
    rule: str
    outcome: Outcome


def decide_day(
    rules: Rules,
    closes: Mapping[str, Sequence[float]],
    *,
    held: int,
    cash: Decimal,
    restricted: Restrictions,
) -> DayDecision:
    """Decide on completed days only. `closes` has the traded instrument and all signals."""
    name = rules.traded
    close = Decimal(str(closes[name][-1]))
    equity = cash + held * close
    entry_limit = _limit(close, rules.sizing.entry_limit_offset, rules.price_decimals)

    decision = rules.strategy.decide(closes, {name: held})
    unknown = set(decision.weights) - {name}
    if unknown:
        raise ValueError(f"the strategy wants to hold {unknown}, but only {name} is traded")
    target = _size(
        rules, closes[name], decision.weights.get(name, 0.0), held, cash, equity, entry_limit
    )
    result = check_order(rules, target, held=held, close=close, cash=cash, restricted=restricted)
    is_entry = abs(result.shares) > abs(held)
    exit_limit = _limit(close, -rules.sizing.exit_limit_offset, rules.price_decimals)
    return DayDecision(
        quantity=result.shares - held,
        held=held,
        is_entry=is_entry,
        limit_price=entry_limit if is_entry else exit_limit,
        last_close=close,
        reason=decision.reason,
        rule=result.rule,
        outcome=result.outcome,
    )


def check_order(
    rules: Rules, target: int, *, held: int, close: Decimal, cash: Decimal, restricted: Restrictions
) -> RiskDecision:
    """The risk check for one target. Also run a second time just before an order is sent."""
    name = rules.traded
    return check_targets(
        targets={name: target},
        current={name: held},
        prices={name: close},
        leverage={name: rules.leverage},
        equity=cash + held * close,
        limits=rules.limits,
        restricted=restricted,
    )[name]


def _size(
    rules: Rules,
    closes: Sequence[float],
    weight: float,
    held: int,
    cash: Decimal,
    equity: Decimal,
    limit: Decimal,
) -> int:
    sizing = rules.sizing
    if sizing.vol_target is not None and (held == 0 or sizing.resize_open_positions):
        volatility = yearly_volatility(closes, sizing.vol_window_days)
        weight = scale_weight(weight, volatility, target=sizing.vol_target)
    # A purchase may cost up to its limit, so that is the price to size with.
    target = whole_share_target(
        weight, price=limit, equity=equity, held=held, resize=sizing.resize_open_positions
    )
    if target > max(held, 0):
        target = min(target, held + affordable_shares(cash, limit, rules.cost))
    return target


def _limit(close: Decimal, offset: Decimal, decimals: int) -> Decimal:
    """Rounded towards the close, so that the offset is never exceeded."""
    tick = Decimal(1).scaleb(-decimals)
    return (close * (1 + offset)).quantize(tick, rounding=ROUND_DOWN if offset >= 0 else ROUND_UP)
