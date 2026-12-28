from decimal import Decimal
from pathlib import Path

import msgspec
import pytest

from trading.config.settings import SystemSettings, load
from trading.execution.costs import order_cost_eur

SETTINGS = msgspec.structs.replace(
    load(Path(__file__).parents[2] / "config" / "system.toml", SystemSettings),
    commission_rate=0.0005,
    commission_min_eur=1.25,
    exchange_fee_eur=0.2,
    slippage_rate=0.001,
)


@pytest.mark.parametrize(
    ("notional", "cost"),
    [
        ("1000", "2.45"),  # minimum 1.25 + fee 0.20 + slippage 1.00
        ("10000", "15.20"),  # rate 5.00 + fee 0.20 + slippage 10.00
        ("1001", "2.46"),  # 2.451 is rounded up
    ],
)
def test_order_cost(notional: str, cost: str) -> None:
    assert order_cost_eur(Decimal(notional), SETTINGS) == Decimal(cost)
