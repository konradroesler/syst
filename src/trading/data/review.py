"""Reviewed corrections and exceptions for downloaded data (config/data_review.toml).

Raw files stay as downloaded. Repairs are applied on reading, and a failed check only passes if
someone has looked at it and written down why.
"""

from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from typing import Annotated

from msgspec import Meta, Struct

from trading.data.checks import CheckName, Problem
from trading.data.series import Observation


class Split(Struct, frozen=True, forbid_unknown_fields=True):
    """Prices before a day that the source forgot to adjust for a share split."""

    series: str
    before: date
    divide_by: Annotated[float, Meta(gt=0)]
    reason: Annotated[str, Meta(min_length=1)]


class Accepted(Struct, frozen=True, forbid_unknown_fields=True):
    """Failures of one check that were looked at and are fine."""

    series: str
    check: CheckName
    first: date
    last: date
    # More failures than this in the period means something new: then none are accepted.
    count: Annotated[int, Meta(ge=1)]
    reason: Annotated[str, Meta(min_length=1)]


class Review(Struct, frozen=True, forbid_unknown_fields=True):
    split: tuple[Split, ...] = ()
    accepted: tuple[Accepted, ...] = ()

    def correct(self, series: str, rows: Sequence[Observation]) -> list[Observation]:
        corrected = list(rows)
        for split in self.split:
            if split.series == series:
                corrected = [
                    _divide(row, split.divide_by) if row.day < split.before else row
                    for row in corrected
                ]
        return corrected

    def open_problems(self, series: str, problems: Sequence[Problem]) -> list[Problem]:
        """Problems that nobody has accepted."""
        remaining = list(problems)
        for entry in self.accepted:
            if entry.series != series:
                continue
            matching = [
                p
                for p in remaining
                if p.check is entry.check and entry.first <= p.day <= entry.last
            ]
            if len(matching) <= entry.count:
                remaining = [p for p in remaining if p not in matching]
        return remaining


def _divide(row: Observation, by: float) -> Observation:
    opening = None if row.open is None else row.open / by
    return replace(row, close=row.close / by, open=opening)
