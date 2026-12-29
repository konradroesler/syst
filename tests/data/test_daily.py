from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import pyarrow as pa
import pytest

from trading.data.checks import CheckLimits, expected_days
from trading.data.daily import DownloadedFeed
from trading.data.review import Review
from trading.data.series import SERIES, SP500, SeriesSpec, Source
from trading.data.store import Store

SPEC = replace(SERIES[SP500], start=date(2015, 1, 2))
DAY = date(2015, 2, 3)


class Yahoo:
    """An invented source that can fail."""

    def __init__(self) -> None:
        self.error: Exception | None = None
        self.jump = 1.0

    def __call__(self, spec: SeriesSpec, end: date) -> pa.Table:
        if self.error:
            raise self.error
        days = expected_days(spec, end)
        closes = [100.0 + i % 2 for i in range(len(days))]
        closes[-1] *= self.jump
        return pa.table({"day": days, "open": closes, "close": closes})


@pytest.fixture
def yahoo() -> Yahoo:
    return Yahoo()


@pytest.fixture
def feed(tmp_path: Path, yahoo: Yahoo) -> DownloadedFeed:
    times = iter(datetime(2020, 1, day, tzinfo=UTC) for day in range(1, 28))
    return DownloadedFeed(
        store=Store(tmp_path),
        specs=[SPEC],
        fetchers={Source.YAHOO: yahoo},
        limits=CheckLimits(max_daily_move=0.15, max_unchanged_closes=5, max_history_change=0.0001),
        review=Review(),
        clock=lambda: next(times),
    )


def test_only_days_before_today_are_given(feed: DownloadedFeed) -> None:
    result = feed.closes(DAY)
    assert result.problems == []
    assert len(result.closes[SP500]) == len(expected_days(SPEC, date(2015, 2, 2)))


def test_failed_check_or_download_falls_back_to_the_last_good_data(
    feed: DownloadedFeed, yahoo: Yahoo
) -> None:
    good = feed.closes(DAY)
    yahoo.jump = 2.0
    failed = feed.closes(DAY)
    assert any("daily_move" in problem for problem in failed.problems)
    yahoo.error = OSError("no network")
    offline = feed.closes(DAY)
    assert "no network" in offline.problems[0]
    assert good.closes == failed.closes == offline.closes
    assert good.data_id == offline.data_id


def test_without_any_good_data_there_is_no_decision(feed: DownloadedFeed, yahoo: Yahoo) -> None:
    yahoo.error = OSError("no network")
    with pytest.raises(ValueError, match="no usable data"):
        feed.closes(DAY)
