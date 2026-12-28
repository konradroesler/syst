from datetime import date
from decimal import Decimal

import pytest

from trading.data.daily_prices import DailyPrice, to_daily_prices
from trading.data.series import Observation

DAY = date(2015, 1, 5)


def test_float_noise_is_rounded_away() -> None:
    rows = [Observation(DAY, close=1.1281000375747, open=1.13)]
    assert to_daily_prices(rows, decimals=4) == [
        DailyPrice(DAY, open=Decimal("1.1300"), close=Decimal("1.1281"))
    ]


def test_missing_open_is_an_error() -> None:
    with pytest.raises(ValueError, match="no opening price"):
        to_daily_prices([Observation(DAY, 1.0)], decimals=2)
