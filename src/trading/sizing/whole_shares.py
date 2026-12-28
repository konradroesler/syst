"""Turn target weights into whole-share positions."""

from collections.abc import Mapping
from decimal import Decimal


def whole_share_targets(
    weights: Mapping[str, float], prices: Mapping[str, Decimal], equity: Decimal
) -> dict[str, int]:
    """Signed whole shares, cut towards zero so that rounding never adds exposure."""
    return {
        name: int(Decimal(str(weight)) * equity / prices[name]) for name, weight in weights.items()
    }
