import math

import pytest

from trading.sizing.volatility import scale_weight, yearly_volatility


def test_volatility_by_hand() -> None:
    # Returns +10%, -10%: mean 0, sample variance (0.01 + 0.01) / 1.
    assert yearly_volatility([100, 110, 99], 2) == pytest.approx(math.sqrt(0.02 * 252))


def test_only_the_window_counts() -> None:
    assert yearly_volatility([1, 50, 100, 110, 99], 2) == yearly_volatility([100, 110, 99], 2)


def test_too_little_history_gives_no_volatility() -> None:
    assert yearly_volatility([100, 110], 2) is None


@pytest.mark.parametrize(
    ("volatility", "scaled"),
    [
        (0.4, 0.5),  # twice the target: half the weight
        (0.2, 1.0),
        (0.1, 1.0),  # calm markets never raise the weight
        (0.0, 1.0),
        (None, 0.0),  # unknown volatility: stay out
    ],
)
def test_weight_is_only_ever_reduced(volatility: float | None, scaled: float) -> None:
    assert scale_weight(1.0, volatility, target=0.2) == pytest.approx(scaled)
    assert scale_weight(-1.0, volatility, target=0.2) == pytest.approx(-scaled)
