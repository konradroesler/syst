from datetime import date

import pytest

from trading.data.leverage import (
    LeveragedEtf,
    daily_return,
    simulate_usd,
    to_eur,
    yearly_return,
)
from trading.data.series import Observation

ETF = LeveragedEtf(leverage=2.0, yearly_fee=0.00504)
MON, TUE, WED = date(2015, 1, 5), date(2015, 1, 6), date(2015, 1, 7)


def test_daily_return_by_hand() -> None:
    # 2 x 1% - (2.52% + 2.52%) / 252 - 0.504% / 252 = 2% - 0.02% - 0.002%
    assert daily_return(0.01, 0.0252, 0.0252, ETF) == pytest.approx(0.01978)


def test_without_leverage_or_fee_the_index_is_reproduced() -> None:
    plain = LeveragedEtf(leverage=1.0, yearly_fee=0.0)
    assert daily_return(0.01, 0.05, 0.01, plain) == pytest.approx(0.01)


def test_leverage_is_reset_every_day() -> None:
    free = LeveragedEtf(leverage=2.0, yearly_fee=0.0)
    index = [Observation(MON, 100), Observation(TUE, 110), Observation(WED, 99)]
    levels = simulate_usd(index, [Observation(MON, 0.0)], 0.0, free)
    # +10% then -10%: the index loses 1%, the 2x product 1.2 x 0.8 = 0.96.
    assert [row.close for row in levels] == pytest.approx([1.0, 1.2, 0.96])


def test_overnight_rate_is_read_as_percent() -> None:
    free = LeveragedEtf(leverage=2.0, yearly_fee=0.0)
    index = [Observation(MON, 100), Observation(TUE, 100)]
    levels = simulate_usd(index, [Observation(MON, 2.52)], 0.0, free)
    assert levels[1].close == pytest.approx(1 - 0.0001)


def test_eur_conversion_uses_the_latest_known_rate() -> None:
    usd = [Observation(MON, 1.0), Observation(TUE, 1.0), Observation(WED, 1.0)]
    rates = [Observation(TUE, 1.25), Observation(date(2015, 1, 8), 2.0)]
    assert to_eur(usd, rates) == [Observation(TUE, 0.8), Observation(WED, 0.8)]


def test_yearly_return() -> None:
    levels = [Observation(date(2015, 1, 1), 1.0), Observation(date(2019, 1, 1), 16.0)]
    assert yearly_return(levels, date(2015, 1, 1), date(2019, 1, 1)) == pytest.approx(1.0)
    with pytest.raises(ValueError, match="first is"):
        yearly_return(levels, date(2014, 1, 1), date(2019, 1, 1))
