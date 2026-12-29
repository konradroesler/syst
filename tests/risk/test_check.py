from decimal import Decimal

import pytest

from trading.risk.check import Outcome, RiskLimits, check_targets

LIMITS = RiskLimits(
    allow_short=False,
    max_gross_weight=Decimal("1.0"),
    max_effective_exposure=Decimal("2.0"),
    min_order_eur=Decimal("400"),
    max_drawdown=Decimal("0.2"),
    daily_loss_block=Decimal("0.05"),
)
EQUITY = Decimal(1000)


def check_one(
    target: int,
    *,
    current: int = 0,
    leverage: str = "1",
    equity: Decimal = EQUITY,
    limits: RiskLimits = LIMITS,
) -> tuple[int, Outcome, str]:
    decision = check_targets(
        targets={"ETF": target},
        current={"ETF": current},
        prices={"ETF": Decimal(10)},
        leverage={"ETF": Decimal(leverage)},
        equity=equity,
        limits=limits,
    )["ETF"]
    return decision.shares, decision.outcome, decision.rule


def test_target_within_all_limits_is_approved_unchanged() -> None:
    assert check_one(100) == (100, Outcome.APPROVED, "within limits")


def test_gross_weight_above_limit_is_reduced() -> None:
    assert check_one(150) == (100, Outcome.REDUCED, "max_gross_weight")


def test_effective_exposure_counts_the_leverage_factor() -> None:
    # Weight 1.0 is allowed, but 1.0 x 3 = 3.0 effective exposure is not.
    assert check_one(100, leverage="3") == (66, Outcome.REDUCED, "max_effective_exposure")


def test_inverse_instrument_counts_as_positive_exposure() -> None:
    assert check_one(100, leverage="-3") == (66, Outcome.REDUCED, "max_effective_exposure")


def test_limits_apply_to_the_whole_portfolio() -> None:
    decisions = check_targets(
        targets={"A": 80, "B": 80},
        current={},
        prices={"A": Decimal(10), "B": Decimal(10)},
        leverage={"A": Decimal(1), "B": Decimal(1)},
        equity=EQUITY,
        limits=LIMITS,
    )
    assert {name: d.shares for name, d in decisions.items()} == {"A": 50, "B": 50}


def test_short_target_is_cut_to_flat_when_shorting_is_off() -> None:
    assert check_one(-50, current=80) == (0, Outcome.REDUCED, "allow_short")
    assert check_one(-50) == (0, Outcome.BLOCKED, "allow_short")


def test_small_entry_is_blocked_and_keeps_the_current_position() -> None:
    assert check_one(39) == (0, Outcome.BLOCKED, "min_order_eur")
    assert check_one(80, current=60) == (60, Outcome.BLOCKED, "min_order_eur")


def test_minimum_order_never_blocks_an_exit() -> None:
    assert check_one(0, current=5) == (0, Outcome.APPROVED, "within limits")
    assert check_one(4, current=5) == (4, Outcome.APPROVED, "within limits")


@pytest.mark.parametrize("equity", [Decimal(0), Decimal(-100)])
def test_no_exposure_is_allowed_without_equity(equity: Decimal) -> None:
    assert check_one(50, current=50, equity=equity)[0] == 0


def test_held_position_missing_from_targets_is_an_error() -> None:
    with pytest.raises(ValueError, match="OLD"):
        check_targets(
            targets={"ETF": 1},
            current={"OLD": 5},
            prices={"ETF": Decimal(10)},
            leverage={"ETF": Decimal(1)},
            equity=EQUITY,
            limits=LIMITS,
        )


@pytest.mark.parametrize("price", [Decimal(0), Decimal(-1), Decimal("NaN")])
def test_unusable_price_is_an_error(price: Decimal) -> None:
    with pytest.raises(ValueError, match="price"):
        check_targets(
            targets={"ETF": 1},
            current={},
            prices={"ETF": price},
            leverage={"ETF": Decimal(1)},
            equity=EQUITY,
            limits=LIMITS,
        )


def test_changing_sides_still_closes_when_the_new_side_is_too_small() -> None:
    limits = RiskLimits(
        allow_short=True,
        max_gross_weight=Decimal(1),
        max_effective_exposure=Decimal(2),
        min_order_eur=Decimal(400),
        max_drawdown=Decimal("0.2"),
        daily_loss_block=Decimal("0.05"),
    )
    assert check_one(-5, current=50, limits=limits) == (0, Outcome.REDUCED, "min_order_eur")
