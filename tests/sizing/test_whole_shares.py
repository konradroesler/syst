from decimal import Decimal

import pytest

from trading.sizing.whole_shares import affordable_shares, whole_share_target


@pytest.mark.parametrize(
    ("weight", "shares"), [(1.0, 33), (0.5, 16), (0.0, 0), (-0.5, -16), (0.02, 0)]
)
def test_shares_are_cut_towards_zero(weight: float, shares: int) -> None:
    target = whole_share_target(weight, price=Decimal(30), equity=Decimal(1000), held=0)
    assert target == shares


def test_binary_float_error_does_not_lose_a_share() -> None:
    # 0.29 * 100 is 28.999999999999996 in floating point.
    assert whole_share_target(0.29, price=Decimal(1), equity=Decimal(100), held=0) == 29


@pytest.mark.parametrize(("weight", "shares"), [(0.5, 20), (0.1, 20), (0.0, 0), (-0.5, -50)])
def test_open_position_keeps_its_size_when_resizing_is_off(weight: float, shares: int) -> None:
    target = whole_share_target(
        weight, price=Decimal(10), equity=Decimal(1000), held=20, resize=False
    )
    assert target == shares


def test_affordable_shares_leave_room_for_the_cost() -> None:
    def cost(value: Decimal) -> Decimal:
        return Decimal(2) + value / 100

    # 9 x 100 + 2 + 9 = 911, but 10 x 100 + 12 is more than 1000.
    assert affordable_shares(Decimal(1000), Decimal(100), cost) == 9
    assert affordable_shares(Decimal(1012), Decimal(100), cost) == 10
    assert affordable_shares(Decimal(1), Decimal(100), cost) == 0
