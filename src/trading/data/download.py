"""Command line: download all series, check them, and name a snapshot if they pass."""

import argparse
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from nautilus_trader.common.component import LiveClock

from trading.config.settings import SystemSettings, load
from trading.data.checks import CheckLimits, Problem, check_series
from trading.data.research import LAST_OPEN_DAY
from trading.data.review import Review
from trading.data.series import SERIES, SeriesSpec, Source
from trading.data.sources import FETCHERS, Fetch
from trading.data.store import Store

_SHOWN_PROBLEMS = 10


@dataclass(frozen=True)
class SeriesResult:
    name: str
    days: int
    first: date | None
    last: date | None
    accepted: int
    open_problems: list[Problem]


@dataclass(frozen=True)
class DownloadResult:
    series: list[SeriesResult]
    snapshot_id: str | None  # None if any check failed


def download(
    *,
    store: Store,
    specs: Iterable[SeriesSpec],
    fetchers: Mapping[Source, Fetch],
    limits: CheckLimits,
    review: Review,
    now: datetime,
    end: date,
) -> DownloadResult:
    """Fetch everything up to `end`. Raw files are kept even when a check fails."""
    latest = store.latest_snapshot()
    earlier = store.snapshot_files(latest) if latest else {}
    files, results = {}, []
    for spec in specs:
        table = fetchers[spec.source](spec, end)
        if max(table["day"].to_pylist()) > end:
            raise ValueError(f"{spec.name}: the source sent days after {end}")
        files[spec.name] = file = store.save_raw(spec, table, now)
        rows = review.correct(spec.name, store.read(file, until=end))
        previous = store.read(earlier[spec.name], until=end) if spec.name in earlier else []
        problems = check_series(
            spec, rows, end=end, limits=limits, previous=review.correct(spec.name, previous)
        )
        remaining = review.open_problems(spec.name, problems)
        results.append(
            SeriesResult(
                name=spec.name,
                days=len(rows),
                first=rows[0].day if rows else None,
                last=rows[-1].day if rows else None,
                accepted=len(problems) - len(remaining),
                open_problems=remaining,
            )
        )
    passed = not any(result.open_problems for result in results)
    return DownloadResult(results, store.create_snapshot(files, now) if passed else None)


def format_result(result: DownloadResult) -> str:
    lines = []
    for series in result.series:
        state = "FAILED" if series.open_problems else "ok"
        lines.append(
            f"{series.name:20} {state:7} {series.days:6} days  {series.first} to {series.last}"
            f"  ({series.accepted} reviewed exceptions)"
        )
        for problem in series.open_problems[:_SHOWN_PROBLEMS]:
            lines.append(f"    {problem.day} {problem.check.value}: {problem.detail}")
        hidden = len(series.open_problems) - _SHOWN_PROBLEMS
        if hidden > 0:
            lines.append(f"    ... and {hidden} more")
    lines.append(
        f"Snapshot: {result.snapshot_id}"
        if result.snapshot_id
        else "No snapshot: see docs/runbook.md, 'Data check failed'"
    )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="just download", description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config"), help="settings directory")
    parser.add_argument("--data", type=Path, default=Path("data"), help="data directory")
    parser.add_argument(
        "--include-locked",
        action="store_true",
        help=f"also download days after {LAST_OPEN_DAY}, which research may not use",
    )
    args = parser.parse_args(argv)

    now: datetime = LiveClock().utc_now()
    # Yesterday is the last day that is complete on every exchange.
    yesterday = now.astimezone(ZoneInfo("Europe/Berlin")).date() - timedelta(days=1)
    result = download(
        store=Store(args.data),
        specs=SERIES.values(),
        fetchers=FETCHERS,
        limits=load(args.config / "system.toml", SystemSettings).check_limits(),
        review=load(args.config / "data_review.toml", Review),
        now=now,
        end=yesterday if args.include_locked else LAST_OPEN_DAY,
    )
    print(format_result(result))
    if result.snapshot_id is None:
        sys.exit(1)


if __name__ == "__main__":
    main()
