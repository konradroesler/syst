"""Completed closes for the daily run. Trading reads them here, never through ResearchData."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Protocol

import yfinance

from trading.data.checks import CheckLimits
from trading.data.download import download
from trading.data.review import Review
from trading.data.series import SeriesSpec, Source
from trading.data.sources import Fetch
from trading.data.store import Store


@dataclass(frozen=True)
class DailyCloses:
    """`problems` is empty if everything passed. Otherwise the closes may be old."""

    data_id: str
    closes: Mapping[str, Sequence[float]]
    problems: Sequence[str] = ()


class Feed(Protocol):
    def closes(self, day: date) -> DailyCloses:
        """Closes of all days before `day`."""
        ...


class DownloadedFeed:
    """Downloads and checks the series, and falls back to the last good snapshot.

    Give it a store of its own: a snapshot holds only these series, and their newest days are
    locked for research.
    """

    def __init__(
        self,
        *,
        store: Store,
        specs: Sequence[SeriesSpec],
        fetchers: Mapping[Source, Fetch],
        limits: CheckLimits,
        review: Review,
        clock: Callable[[], datetime],
    ) -> None:
        self._store = store
        self._specs = specs
        self._fetchers = fetchers
        self._limits = limits
        self._review = review
        self._clock = clock

    def closes(self, day: date) -> DailyCloses:
        end = day - timedelta(days=1)
        problems = self._download(end)
        snapshot_id = self._store.latest_snapshot()
        if snapshot_id is None:
            raise ValueError(f"no usable data at all: {'; '.join(problems)}")
        files = self._store.snapshot_files(snapshot_id)
        closes = {
            spec.name: [
                row.close
                for row in self._review.correct(
                    spec.name, self._store.read(files[spec.name], until=end)
                )
            ]
            for spec in self._specs
        }
        return DailyCloses(snapshot_id, closes, problems)

    def _download(self, end: date) -> list[str]:
        try:
            result = download(
                store=self._store,
                specs=self._specs,
                fetchers=self._fetchers,
                limits=self._limits,
                review=self._review,
                now=self._clock(),
                end=end,
            )
        except (OSError, ValueError, yfinance.exceptions.YFException) as error:
            return [f"download failed: {type(error).__name__}: {error}"]
        return [
            f"{series.name} {problem.day} {problem.check.value}: {problem.detail}"
            for series in result.series
            for problem in series.open_problems
        ]
