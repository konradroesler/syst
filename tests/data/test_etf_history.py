from datetime import date

import pytest

from trading.data.etf_history import before_real_prices, simulate_prices
from trading.data.leverage import LeveragedEtf, simulate
from trading.data.series import Observation

MON, TUE, WED = date(2015, 1, 5), date(2015, 1, 6), date(2015, 1, 7)
FREE_2X = LeveragedEtf(leverage=2.0, yearly_fee=0.0)
NO_INTEREST = [Observation(MON, 0.0)]


def test_open_contains_only_the_overnight_part_of_the_day() -> None:
    index = [Observation(MON, 100.0), Observation(TUE, 121.0)]
    spy = [Observation(TUE, close=11.0, open=10.0)]  # +10% during the day, so +10% overnight
    (price,) = simulate_prices(index, spy, NO_INTEREST, 0.0, FREE_2X)
    assert price.open == pytest.approx(1.2)
    assert price.close == pytest.approx(1.42)


def test_closes_are_those_of_the_tested_simulation() -> None:
    etf = LeveragedEtf(leverage=2.0, yearly_fee=0.005)
    index = [Observation(MON, 100.0), Observation(TUE, 103.0), Observation(WED, 99.0)]
    spy = [Observation(TUE, 10.0, 9.9), Observation(WED, 10.0, 10.1)]
    prices = simulate_prices(index, spy, [Observation(MON, 3.0)], 0.01, etf)
    expected = simulate(index, [Observation(MON, 3.0)], 0.01, etf)
    assert [p.close for p in prices] == pytest.approx([p.close for p in expected[1:]])


def test_missing_spy_day_is_an_error() -> None:
    index = [Observation(MON, 100.0), Observation(TUE, 121.0)]
    with pytest.raises(KeyError):
        simulate_prices(index, [], NO_INTEREST, 0.0, FREE_2X)


def test_simulated_prices_are_scaled_to_meet_the_first_real_one() -> None:
    simulated = [Observation(MON, 1.0, 0.9), Observation(TUE, 2.0, 1.5), Observation(WED, 3.0, 3.0)]
    real = [Observation(TUE, 20.0, 19.0), Observation(WED, 50.0, 50.0)]
    assert before_real_prices(simulated, real) == [Observation(MON, 10.0, 9.0)]
