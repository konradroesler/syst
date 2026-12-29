from decimal import Decimal

import pytest

from trading.risk.check import Outcome, Restrictions, RiskLimits, check_targets
from trading.risk.losses import AccountValue, Losses, measure_losses, restrictions


def values(*items: tuple[int, int]) -> list[AccountValue]:
    return [AccountValue(Decimal(equity), Decimal(paid_in)) for equity, paid_in in items]


def test_drawdown_is_measured_from_the_highest_value() -> None:
    losses = measure_losses(values((1000, 0), (1250, 0), (1100, 0), (1000, 0)))
    assert losses.drawdown == Decimal("0.2")
    assert losses.last_day == pytest.approx(Decimal(1) / 11)


def test_deposit_cannot_hide_a_loss() -> None:
    # Falls from 1000 to 800, while 500 are paid in.
    assert measure_losses(values((1000, 0), (1300, 500))) == Losses(Decimal("0.2"), Decimal("0.2"))


def test_withdrawal_is_not_a_loss() -> None:
    assert measure_losses(values((1000, 0), (700, -300))) == Losses(Decimal(0), Decimal(0))


def test_gain_is_not_a_negative_loss() -> None:
    assert measure_losses(values((1000, 0), (1100, 0))) == Losses(Decimal(0), Decimal(0))


def test_first_day_has_no_loss() -> None:
    assert measure_losses(values((1000, 0))) == Losses(Decimal(0), Decimal(0))
    assert measure_losses([]) == Losses(Decimal(0), Decimal(0))


LIMITS = RiskLimits(
    allow_short=False,
    max_gross_weight=Decimal(1),
    max_effective_exposure=Decimal(2),
    min_order_eur=Decimal(400),
    max_drawdown=Decimal("0.2"),
    daily_loss_block=Decimal("0.05"),
)


@pytest.mark.parametrize(
    ("drawdown", "last_day", "already_hit", "expected"),
    [
        ("0.19", "0.04", False, Restrictions()),
        ("0.20", "0.00", False, Restrictions(exit_all=True)),
        ("0.00", "0.00", True, Restrictions(exit_all=True)),  # until it is reset by hand
        ("0.10", "0.05", False, Restrictions(block_entries="daily_loss_block")),
        ("0.20", "0.05", False, Restrictions(exit_all=True)),
    ],
)
def test_limits_become_restrictions(
    drawdown: str, last_day: str, already_hit: bool, expected: Restrictions
) -> None:
    losses = Losses(Decimal(drawdown), Decimal(last_day))
    assert restrictions(losses, LIMITS, drawdown_already_hit=already_hit) == expected


def check(target: int, held: int, restricted: Restrictions) -> tuple[int, Outcome, str]:
    decision = check_targets(
        targets={"ETF": target},
        current={"ETF": held},
        prices={"ETF": Decimal(10)},
        leverage={"ETF": Decimal(1)},
        equity=Decimal(1000),
        limits=LIMITS,
        restricted=restricted,
    )["ETF"]
    return decision.shares, decision.outcome, decision.rule


def test_drawdown_exits_everything_whatever_the_strategy_wants() -> None:
    exit_all = Restrictions(exit_all=True)
    assert check(80, 80, exit_all) == (0, Outcome.REDUCED, "max_drawdown")
    assert check(80, 0, exit_all) == (0, Outcome.BLOCKED, "max_drawdown")
    assert check(0, 0, exit_all) == (0, Outcome.APPROVED, "within limits")


def test_blocked_entries_still_allow_exits() -> None:
    blocked = Restrictions(block_entries="daily_loss_block")
    assert check(80, 0, blocked) == (0, Outcome.BLOCKED, "daily_loss_block")
    assert check(90, 40, blocked) == (40, Outcome.BLOCKED, "daily_loss_block")
    assert check(40, 40, blocked) == (40, Outcome.APPROVED, "within limits")
    assert check(0, 40, blocked) == (0, Outcome.APPROVED, "within limits")
