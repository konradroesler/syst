from pathlib import Path

import msgspec
import pytest

from trading.config.settings import ExampleStrategySettings, load
from trading.strategy.example import ExampleStrategy

SETTINGS = load(
    Path(__file__).parents[2] / "config" / "strategies" / "example.toml", ExampleStrategySettings
)
STRATEGY = ExampleStrategy(msgspec.structs.replace(SETTINGS, average_days=3, target_weight=0.9))


@pytest.mark.parametrize(
    ("closes", "weight"),
    [
        ([1.0, 9.0], 0.0),  # not enough history
        ([1.0, 1.0, 2.0], 0.9),  # above the average
        ([2.0, 2.0, 1.0], 0.0),  # below
        ([2.0, 2.0, 2.0], 0.0),  # equal is not above
        ([99.0, 1.0, 1.0, 2.0], 0.9),  # only the last three days count
    ],
)
def test_holds_only_above_the_average(closes: list[float], weight: float) -> None:
    decision = STRATEGY.decide({"ETF": closes}, {})
    assert decision.weights == {"ETF": weight}
    assert decision.reason
