"""The only way research code may read stored data. It refuses the locked years."""

from datetime import date
from typing import Self

from trading.config.settings import SystemSettings
from trading.data.review import Review
from trading.data.series import Observation
from trading.data.store import Store

# The spec locks 2024-2026 until one variant is chosen. Not a setting, because it is a promise:
# only `research_unlocked` can lift it, and only the user changes that.
LAST_OPEN_DAY = date(2023, 12, 31)
LAST_LOCKED_DAY = date(2026, 12, 31)


class LockedDataError(Exception):
    pass


class ResearchData:
    def __init__(self, store: Store, snapshot_id: str, review: Review, *, unlocked: bool) -> None:
        self.snapshot_id = snapshot_id
        self._store = store
        self._files = store.snapshot_files(snapshot_id)
        self._review = review
        self._unlocked = unlocked

    @classmethod
    def latest(cls, store: Store, review: Review, system: SystemSettings) -> Self:
        snapshot_id = store.latest_snapshot()
        if snapshot_id is None:
            raise ValueError("no data yet: run `just download` first")
        return cls(store, snapshot_id, review, unlocked=system.research_unlocked)

    def last_day(self, name: str) -> date | None:
        """Newest stored day. Safe for locked data, because it reveals no price."""
        return self._store.last_day(self._files[name])

    def series(self, name: str, *, until: date = LAST_OPEN_DAY) -> list[Observation]:
        """Corrected values up to `until`. Later rows are not even read from disk."""
        if until > LAST_OPEN_DAY and not self._unlocked:
            raise LockedDataError(f"data after {LAST_OPEN_DAY} is locked, asked for {until}")
        return self._review.correct(name, self._store.read(self._files[name], until=until))
