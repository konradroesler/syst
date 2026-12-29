import math
from datetime import date, timedelta

import pytest

from trading.data.series import Observation
from trading.research.metrics import (
    deflated_sharpe,
    excess_returns,
    expected_best_sharpe,
    growth,
    max_drawdown,
    probabilistic_sharpe,
    sharpe,
    yearly_sharpe,
)

MON = date(2015, 1, 5)


def test_sharpe_by_hand() -> None:
    # Mean 1%, sample standard deviation 1%.
    assert sharpe([0.0, 0.01, 0.02]) == pytest.approx(1.0)
    assert yearly_sharpe([0.0, 0.01, 0.02]) == pytest.approx(math.sqrt(252))


def test_constant_returns_have_no_sharpe() -> None:
    assert sharpe([0.0, 0.0, 0.0]) == 0.0


def test_cash_is_compared_with_the_overnight_rate_over_calendar_days() -> None:
    returns = [(MON, 0.0), (MON + timedelta(days=1), 0.01), (MON + timedelta(days=4), 0.0)]
    rate = [Observation(MON, 3.6), Observation(MON + timedelta(days=1), 7.2)]
    # The first day has no earlier day, so it counts as one night.
    assert excess_returns(returns, rate) == pytest.approx([-0.0001, 0.0099, -0.0006])


def test_growth_and_drawdown() -> None:
    returns = [0.1, -0.5, 0.2]
    assert growth(returns) == pytest.approx(1.1 * 0.5 * 1.2)
    assert max_drawdown(returns) == pytest.approx(0.5)
    assert max_drawdown([-0.1, 0.05]) == pytest.approx(0.1)  # against the starting value


def test_published_example_of_the_deflated_sharpe() -> None:
    """Bailey and Lopez de Prado (2014), "The Deflated Sharpe Ratio", numerical example.

    100 trials with yearly variance 1/2, 1250 days of 250 a year, yearly Sharpe 2.5,
    skewness -3, kurtosis 10: threshold 0.1132 a day, Deflated Sharpe 0.9004.
    """
    threshold = expected_best_sharpe(variance=0.5 / 250, trials=100)
    assert threshold == pytest.approx(0.1132, abs=5e-5)
    observed = 2.5 / math.sqrt(250)
    result = probabilistic_sharpe(observed, threshold, days=1250, skewness=-3, kurtosis=10)
    assert result == pytest.approx(0.9004, abs=5e-5)


def test_deflated_sharpe_falls_with_more_trials() -> None:
    returns = [0.001 + 0.01 * (-1) ** i for i in range(1000)]
    others = [0.0, 0.02, 0.04]
    few = deflated_sharpe(returns, others, trials=3)
    many = deflated_sharpe(returns, others, trials=100)
    assert 0 < many < few < 1


def test_a_single_trial_needs_no_deflation() -> None:
    assert expected_best_sharpe(variance=1.0, trials=1) == 0.0
