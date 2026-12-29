from collections.abc import Callable
from dataclasses import replace
from datetime import date

import pytest

from trading.data.checks import CheckLimits, CheckName, Problem, check_series, expected_days
from trading.data.review import Accepted, Review, Split
from trading.data.series import EONIA, ESTR, EURUSD, SERIES, SP500, Observation, SeriesSpec

LIMITS = CheckLimits(max_daily_move=0.15, max_unchanged_closes=3, max_history_change=0.0001)
SPEC: SeriesSpec = replace(SERIES[SP500], start=date(2015, 1, 2))
END = date(2015, 1, 30)
DAYS = expected_days(SPEC, END)
GOOD = [Observation(day, 100.0 + i % 2, 100.0) for i, day in enumerate(DAYS)]

Rows = list[Observation]


def set_close(index: int, close: float) -> Callable[[Rows], Rows]:
    return lambda rows: [*rows[:index], replace(rows[index], close=close), *rows[index + 1 :]]


def test_clean_data_passes() -> None:
    assert check_series(SPEC, GOOD, end=END, limits=LIMITS, previous=GOOD) == []


# The corrupted data of the milestone 2 acceptance test.
@pytest.mark.parametrize(
    ("corrupt", "check", "day"),
    [
        pytest.param(lambda r: r[:5] + r[6:], CheckName.MISSING_DAY, DAYS[5], id="missing day"),
        pytest.param(lambda r: r[:-1], CheckName.MISSING_DAY, DAYS[-1], id="outdated"),
        pytest.param(lambda r: [], CheckName.MISSING_DAY, DAYS[0], id="empty"),
        pytest.param(lambda r: r[:5] + r[4:], CheckName.DUPLICATE_DAY, DAYS[4], id="duplicate day"),
        pytest.param(set_close(5, 0.0), CheckName.BAD_PRICE, DAYS[5], id="zero"),
        pytest.param(set_close(5, -100.0), CheckName.BAD_PRICE, DAYS[5], id="negative"),
        pytest.param(set_close(5, float("nan")), CheckName.BAD_PRICE, DAYS[5], id="nan"),
        pytest.param(
            lambda r: [*r[:5], replace(r[5], open=0.0), *r[6:]],
            CheckName.BAD_PRICE,
            DAYS[5],
            id="zero open",
        ),
        pytest.param(set_close(5, 120.0), CheckName.DAILY_MOVE, DAYS[5], id="jump"),
        pytest.param(set_close(5, 80.0), CheckName.DAILY_MOVE, DAYS[5], id="fall"),
        pytest.param(
            lambda r: [*r[:4], *(replace(x, close=100.0) for x in r[4:8]), *r[8:]],
            CheckName.STALE,
            DAYS[7],
            id="stale",
        ),
        pytest.param(set_close(5, 101.1), CheckName.CHANGED_HISTORY, DAYS[5], id="rewritten"),
    ],
)
def test_corrupted_data_is_rejected(
    corrupt: Callable[[Rows], Rows], check: CheckName, day: date
) -> None:
    problems = check_series(SPEC, corrupt(GOOD), end=END, limits=LIMITS, previous=GOOD)
    assert (check, day) in {(p.check, p.day) for p in problems}


def test_rounding_by_the_source_is_not_changed_history() -> None:
    rows = set_close(5, 101.0 * 1.00005)(GOOD)
    assert check_series(SPEC, rows, end=END, limits=LIMITS, previous=GOOD) == []


def test_rates_may_be_flat_zero_or_negative_but_not_missing() -> None:
    spec = replace(SERIES[ESTR], start=date(2015, 1, 2))
    days = expected_days(spec, END)
    assert days[-1] == date(2015, 1, 23)  # five days of publication lag, then a weekend
    rows = [Observation(day, 0.0) for day in days]
    rows[-1] = replace(rows[-1], close=-0.1)
    assert check_series(spec, rows, end=END, limits=LIMITS) == []
    assert check_series(spec, rows[1:], end=END, limits=LIMITS)[0].check is CheckName.MISSING_DAY


def test_nothing_is_expected_after_a_series_ended() -> None:
    assert expected_days(SERIES[EONIA], date(2023, 12, 31))[-1] == date(2021, 12, 30)


def test_expected_days_skip_weekends_and_holidays() -> None:
    assert date(2015, 1, 19) not in DAYS  # Martin Luther King Day in New York
    assert date(2015, 1, 19) in expected_days(SERIES[EURUSD], END)
    assert all(day.weekday() < 5 for day in DAYS)


def test_split_correction_changes_only_earlier_prices() -> None:
    split = Split(series=SP500, before=DAYS[1], divide_by=4.0, reason="test")
    first, second, *_ = Review(split=(split,)).correct(SP500, GOOD)
    assert first == Observation(DAYS[0], 25.0, 25.0)
    assert second == GOOD[1]
    assert Review(split=(split,)).correct(EURUSD, GOOD) == GOOD


def test_exception_covers_only_what_was_reviewed() -> None:
    entry = Accepted(
        series=SP500,
        check=CheckName.DAILY_MOVE,
        first=DAYS[0],
        last=DAYS[5],
        count=1,
        reason="test",
    )
    review = Review(accepted=(entry,))
    known = Problem(CheckName.DAILY_MOVE, DAYS[3], "")
    assert review.open_problems(SP500, [known]) == []
    assert review.open_problems(EURUSD, [known]) == [known]
    for other in (
        Problem(CheckName.STALE, DAYS[3], ""),
        Problem(CheckName.DAILY_MOVE, DAYS[6], ""),
    ):
        assert review.open_problems(SP500, [known, other]) == [other]
    second = Problem(CheckName.DAILY_MOVE, DAYS[4], "")
    assert review.open_problems(SP500, [known, second]) == [known, second]
