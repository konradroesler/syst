"""Checks on downloaded data. Each returns what is wrong; nothing is repaired here."""

import math
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum
from itertools import pairwise

import exchange_calendars

from trading.data.series import Observation, SeriesSpec


class CheckName(Enum):
    MISSING_DAY = "missing_day"
    DUPLICATE_DAY = "duplicate_day"
    BAD_PRICE = "bad_price"
    DAILY_MOVE = "daily_move"
    STALE = "stale"
    CHANGED_HISTORY = "changed_history"


@dataclass(frozen=True)
class Problem:
    check: CheckName
    day: date
    detail: str


@dataclass(frozen=True)
class CheckLimits:
    max_daily_move: float
    max_unchanged_closes: int
    max_history_change: float


def expected_days(spec: SeriesSpec, end: date) -> list[date]:
    """Days that must have a value, from the start of the series to `end`."""
    last = end - timedelta(days=spec.publish_lag_days)
    if last < spec.start:
        return []
    if spec.calendar is None:
        return [spec.start + timedelta(days=i) for i in range((last - spec.start).days + 1)]
    # A calendar must be longer than a few days, so ask for some extra and cut it.
    calendar = exchange_calendars.get_calendar(
        spec.calendar, start=spec.start - timedelta(days=30), end=last + timedelta(days=30)
    )
    days = [session.date() for session in calendar.sessions]
    return [day for day in days if spec.start <= day <= last]


def check_series(
    spec: SeriesSpec,
    rows: Sequence[Observation],
    *,
    end: date,
    limits: CheckLimits,
    previous: Sequence[Observation] = (),
) -> list[Problem]:
    """All problems in one series, in the order of its days.

    `previous` is the same series from the last accepted snapshot.
    """
    problems = [
        *_missing(rows, expected_days(spec, end)),
        *_duplicates(rows),
        *_bad_prices(rows, must_be_positive=spec.is_price),
        *_changed(rows, [row for row in previous if row.day <= end], limits.max_history_change),
    ]
    if spec.is_price:
        problems += _moves(rows, limits.max_daily_move)
        problems += _unchanged(rows, limits.max_unchanged_closes)
    return sorted(problems, key=lambda problem: problem.day)


def _missing(rows: Sequence[Observation], expected: Sequence[date]) -> list[Problem]:
    present = {row.day for row in rows}
    return [
        Problem(CheckName.MISSING_DAY, day, "no value on a trading day")
        for day in expected
        if day not in present
    ]


def _duplicates(rows: Sequence[Observation]) -> list[Problem]:
    counts = Counter(row.day for row in rows)
    return [
        Problem(CheckName.DUPLICATE_DAY, day, f"{count} values")
        for day, count in counts.items()
        if count > 1
    ]


def _bad_prices(rows: Sequence[Observation], *, must_be_positive: bool) -> list[Problem]:
    ok: Callable[[float], bool] = (
        (lambda value: math.isfinite(value) and value > 0) if must_be_positive else math.isfinite
    )
    return [
        Problem(CheckName.BAD_PRICE, row.day, "zero, negative or not a number")
        for row in rows
        if not ok(row.close) or (row.open is not None and not ok(row.open))
    ]


def _moves(rows: Sequence[Observation], limit: float) -> list[Problem]:
    return [
        Problem(CheckName.DAILY_MOVE, new.day, f"{new.close / old.close - 1:+.1%} in one day")
        for old, new in pairwise(rows)
        if old.close > 0 and abs(new.close / old.close - 1) > limit
    ]


def _unchanged(rows: Sequence[Observation], limit: int) -> list[Problem]:
    problems = []
    run = 1
    for old, new in pairwise(rows):
        run = run + 1 if new.close == old.close else 1
        if run == limit + 1:
            problems.append(
                Problem(CheckName.STALE, new.day, f"same close on more than {limit} days")
            )
    return problems


def _changed(
    rows: Sequence[Observation], previous: Sequence[Observation], limit: float
) -> list[Problem]:
    now = {row.day: row for row in rows}
    problems = []
    for old in previous:
        new = now.get(old.day)
        if new is None:
            detail = "stored earlier, now gone"
        elif _differs(old.close, new.close, limit) or _differs(old.open, new.open, limit):
            detail = "differs from the stored value"
        else:
            continue
        problems.append(Problem(CheckName.CHANGED_HISTORY, old.day, detail))
    return problems


def _differs(old: float | None, new: float | None, limit: float) -> bool:
    if old is None or new is None:
        return old is not new
    # Written as "not within", so that nan counts as different.
    return not abs(new - old) <= limit * abs(old)
