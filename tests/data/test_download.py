from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pytest

from trading.config.settings import SystemSettings, load
from trading.data.checks import CheckLimits, CheckName, expected_days
from trading.data.download import DownloadResult, download, format_result
from trading.data.review import Accepted, Review
from trading.data.series import SERIES, SP500, SeriesSpec, Source
from trading.data.store import Store

NOW = datetime(2020, 1, 1, tzinfo=UTC)
END = date(2015, 1, 30)
SPEC = replace(SERIES[SP500], start=date(2015, 1, 2))
LIMITS = CheckLimits(max_daily_move=0.15, max_unchanged_closes=5, max_history_change=0.0001)


def run(
    root: Path, *, jump: float = 1.0, review: Review | None = None, day: int = 0
) -> DownloadResult:
    def fetch(spec: SeriesSpec, end: date) -> pa.Table:
        days = expected_days(spec, end)
        closes = [100.0 + i % 2 for i in range(len(days))]
        closes[5] *= jump
        return pa.table({"day": days, "open": closes, "close": closes})

    return download(
        store=Store(root),
        specs=[SPEC],
        fetchers={Source.YAHOO: fetch},
        limits=LIMITS,
        review=review or Review(),
        now=NOW + timedelta(days=day),
        end=END,
    )


def test_good_data_gets_a_snapshot(tmp_path: Path) -> None:
    result = run(tmp_path)
    assert result.snapshot_id == Store(tmp_path).latest_snapshot()
    assert "ok" in format_result(result)


def test_bad_data_is_kept_but_gets_no_snapshot(tmp_path: Path) -> None:
    result = run(tmp_path, jump=2.0)
    assert result.snapshot_id is None
    assert Store(tmp_path).latest_snapshot() is None
    assert len(list(tmp_path.glob("raw/*/*.parquet"))) == 1
    assert "FAILED" in format_result(result)


def test_reviewed_exceptions_let_it_pass(tmp_path: Path) -> None:
    accepted = Accepted(SP500, CheckName.DAILY_MOVE, SPEC.start, END, 2, "invented")
    result = run(tmp_path, jump=2.0, review=Review(accepted=(accepted,)))
    assert result.snapshot_id
    assert result.series[0].accepted == 2


def test_history_is_compared_with_the_last_snapshot(tmp_path: Path) -> None:
    assert run(tmp_path).snapshot_id
    assert run(tmp_path, day=1).snapshot_id
    result = run(tmp_path, day=2, jump=1.01)
    assert [p.check for p in result.series[0].open_problems] == [CheckName.CHANGED_HISTORY]


def test_days_after_the_end_are_refused(tmp_path: Path) -> None:
    late = pa.table({"day": [END + timedelta(days=1)], "open": [1.0], "close": [1.0]})
    with pytest.raises(ValueError, match="after"):
        download(
            store=Store(tmp_path),
            specs=[SPEC],
            fetchers={Source.YAHOO: lambda spec, end: late},
            limits=LIMITS,
            review=Review(),
            now=NOW,
            end=END,
        )
    assert not list(tmp_path.glob("raw/*/*"))


def test_checked_in_files_load() -> None:
    config = Path(__file__).parents[2] / "config"
    load(config / "data_review.toml", Review)
    load(config / "system.toml", SystemSettings).check_limits()
