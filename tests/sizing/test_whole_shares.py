from decimal import Decimal

import pytest

from trading.sizing.whole_shares import whole_share_targets


@pytest.mark.parametrize(
    ("weight", "shares"), [(1.0, 33), (0.5, 16), (0.0, 0), (-0.5, -16), (0.02, 0)]
)
def test_shares_are_cut_towards_zero(weight: float, shares: int) -> None:
    assert whole_share_targets({"A": weight}, {"A": Decimal(30)}, Decimal(1000)) == {"A": shares}


def test_binary_float_error_does_not_lose_a_share() -> None:
    # 0.29 * 100 is 28.999999999999996 in floating point.
    assert whole_share_targets({"A": 0.29}, {"A": Decimal(1)}, Decimal(100)) == {"A": 29}
