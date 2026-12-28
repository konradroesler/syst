"""The interface every strategy implements."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Decision:
    """What a strategy wants to hold: signed fractions of equity (+1.0 is fully long)."""

    weights: Mapping[str, float]
    reason: str


class Strategy(Protocol):
    def decide(
        self, closes: Mapping[str, Sequence[float]], positions: Mapping[str, int]
    ) -> Decision:
        """Return target weights.

        `closes` holds completed days only, oldest first. `positions` are current whole shares.
        A strategy must give the same answer for the same input and must not know its mode.
        """
        ...
