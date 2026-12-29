from datetime import date

import pytest

from trading.data.leverage import (
    LeveragedEtf,
    euro_overnight,
    period_return,
    simulate,
    to_eur,
    yearly_return,
)
from trading.data.series import Observation

ETF = LeveragedEtf(leverage=2.0, yearly_fee=0.00365)
FREE = LeveragedEtf(leverage=2.0, yearly_fee=0.0)
MON, TUE, WED = date(2015, 1, 5), date(2015, 1, 6), date(2015, 1, 7)


def test_period_return_by_hand() -> None:
    # 2 x 1% - (1.8% + 1.8%) x 1/360 - 0.365% x 1/365 = 2% - 0.01% - 0.001%
    assert period_return(0.01, 0.018, 0.018, 1, ETF) == pytest.approx(0.01989)
    # Three days over a weekend cost three times as much.
    assert period_return(0.01, 0.018, 0.018, 3, ETF) == pytest.approx(0.01967)


def test_without_leverage_or_fee_the_index_is_reproduced() -> None:
    plain = LeveragedEtf(leverage=1.0, yearly_fee=0.0)
    assert period_return(0.01, 0.05, 0.01, 3, plain) == pytest.approx(0.01)


def test_leverage_is_reset_every_day() -> None:
    index = [Observation(MON, 100), Observation(TUE, 110), Observation(WED, 99)]
    levels = simulate(index, [Observation(MON, 0.0)], 0.0, FREE)
    # +10% then -10%: the index loses 1%, the 2x product 1.2 x 0.8 = 0.96.
    assert [row.close for row in levels] == pytest.approx([1.0, 1.2, 0.96])


def test_financing_uses_the_earlier_rate_in_percent() -> None:
    index = [Observation(MON, 100), Observation(TUE, 100)]
    levels = simulate(index, [Observation(MON, 3.6), Observation(TUE, 99.0)], 0.0, FREE)
    assert levels[1].close == pytest.approx(1 - 0.0001)


def test_currency_moves_are_leveraged() -> None:
    # A flat USD index while the dollar gains 10% against the euro.
    usd = [Observation(MON, 100), Observation(TUE, 100)]
    index_eur = to_eur(usd, [Observation(MON, 1.1), Observation(TUE, 1.0)])
    levels = simulate(index_eur, [Observation(MON, 0.0)], 0.0, FREE)
    assert levels[1].close == pytest.approx(1.2)


def test_overnight_rate_changes_series_in_september_2021() -> None:
    days = [date(2021, 8, 31), date(2021, 9, 1)]
    eonia, estr = ([Observation(day, rate) for day in days] for rate in (1.0, 2.0))
    combined = euro_overnight(eonia, estr)
    assert combined == [Observation(days[0], 1.0), Observation(days[1], 2.0)]


def test_eur_conversion_uses_the_latest_known_rate() -> None:
    usd = [Observation(MON, 1.0), Observation(TUE, 1.0), Observation(WED, 1.0)]
    rates = [Observation(TUE, 1.25), Observation(date(2015, 1, 8), 2.0)]
    assert to_eur(usd, rates) == [Observation(TUE, 0.8), Observation(WED, 0.8)]


def test_yearly_return() -> None:
    levels = [Observation(date(2015, 1, 1), 1.0), Observation(date(2019, 1, 1), 16.0)]
    assert yearly_return(levels, date(2015, 1, 1), date(2019, 1, 1)) == pytest.approx(1.0)
    with pytest.raises(ValueError, match="first is"):
        yearly_return(levels, date(2014, 1, 1), date(2019, 1, 1))
