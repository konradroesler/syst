import random
from datetime import date, timedelta

import pytest

from trading.data.leverage import AMUNDI_USA_2X
from trading.data.series import Observation
from trading.research.simulation import FIT_END, TEST_END, Inputs, evaluate, format_report, simulate

START = date(2012, 1, 2)
DAYS = [
    day
    for i in range((TEST_END - START).days + 1)
    if (day := START + timedelta(days=i)).weekday() < 5
]


def invented(*, spread: float, yearly_drift_after_fit: float = 0.0) -> Inputs:
    """An index and a "real" ETF that is itself simulated with a known spread."""
    rng = random.Random(1)
    level = 100.0
    index = []
    for day in DAYS:
        index.append(Observation(day, level))
        level *= 1 + rng.gauss(0.0004, 0.01)
    base = Inputs(index, [Observation(START, 1.0)], [Observation(START, 1.25)], [])
    real = [
        Observation(
            row.day,
            row.close * (1 + yearly_drift_after_fit) ** (max((row.day - FIT_END).days, 0) / 365.25),
        )
        for row in simulate(base, spread, AMUNDI_USA_2X)
    ]
    return Inputs(base.index, base.overnight_percent, base.usd_per_eur, real)


def test_known_spread_is_recovered() -> None:
    report = evaluate(invented(spread=0.012), AMUNDI_USA_2X)
    assert report.spread == pytest.approx(0.012, abs=1e-6)
    assert report.fit.gap == pytest.approx(0, abs=1e-6)
    assert report.test.gap == pytest.approx(0, abs=1e-6)
    assert report.passed
    assert report.years[0].label == "2013"
    assert "PASS" in format_report(report, "id")


@pytest.mark.parametrize("drift", [0.02, -0.02])
def test_a_later_gap_fails_and_does_not_change_the_fit(drift: float) -> None:
    report = evaluate(invented(spread=0.012, yearly_drift_after_fit=drift), AMUNDI_USA_2X)
    assert report.spread == pytest.approx(0.012, abs=1e-6)
    assert not report.passed
    assert "FAIL" in format_report(report, "id")


def test_impossible_spread_is_an_error() -> None:
    with pytest.raises(ValueError, match="no spread"):
        evaluate(invented(spread=0.5), AMUNDI_USA_2X)
