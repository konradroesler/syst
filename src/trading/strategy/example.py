"""Harmless public example: hold while the last close is above its moving average."""

from collections.abc import Mapping, Sequence
from statistics import fmean

from trading.config.settings import ExampleStrategySettings
from trading.strategy.base import Decision


class ExampleStrategy:
    def __init__(self, settings: ExampleStrategySettings) -> None:
        self._settings = settings

    def decide(
        self, closes: Mapping[str, Sequence[float]], positions: Mapping[str, int]
    ) -> Decision:
        days = self._settings.average_days
        if any(len(history) < days for history in closes.values()):
            return Decision(dict.fromkeys(closes, 0.0), f"fewer than {days} closes")
        above = {name: history[-1] > fmean(history[-days:]) for name, history in closes.items()}
        # Split the weight, so the total stays the same however many instruments there are.
        share = self._settings.target_weight / len(closes)
        weights = {name: share if is_above else 0.0 for name, is_above in above.items()}
        states = ", ".join(f"{name} {'above' if up else 'not above'}" for name, up in above.items())
        return Decision(weights, f"{days}-day average: {states}")
