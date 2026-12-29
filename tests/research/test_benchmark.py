from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from trading.config.settings import AccountSettings, SystemSettings, load
from trading.data.daily_prices import DailyPrice
from trading.research.benchmark import buy_and_hold

CONFIG = Path(__file__).parents[2] / "config"
ACCOUNT = load(CONFIG / "account.toml", AccountSettings)
SYSTEM = load(CONFIG / "system.toml", SystemSettings)
MON, TUE = date(2015, 1, 5), date(2015, 1, 6)


def test_buys_once_at_the_first_open_with_costs() -> None:
    prices = [
        DailyPrice(MON, Decimal(100), Decimal(110)),
        DailyPrice(TUE, Decimal(1), Decimal(121)),
    ]
    returns = buy_and_hold(prices, ACCOUNT, SYSTEM)
    # 9 shares: 10 would leave nothing for the cost of 1.25 + 0.20 + 0.90 = 2.35.
    monday = 1000 - 900 - 2.35 + 9 * 110
    assert [day for day, _ in returns] == [MON, TUE]
    assert [value for _, value in returns] == pytest.approx(
        [monday / 1000 - 1, (monday + 9 * 11) / monday - 1]
    )


def test_too_expensive_share_is_an_error() -> None:
    with pytest.raises(ValueError, match="single share"):
        buy_and_hold([DailyPrice(MON, Decimal(2000), Decimal(2000))], ACCOUNT, SYSTEM)
