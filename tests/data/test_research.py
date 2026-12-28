from datetime import UTC, date, datetime
from pathlib import Path

import pyarrow as pa
import pytest

from trading.data.research import LAST_OPEN_DAY, LockedDataError, ResearchData
from trading.data.review import Review
from trading.data.series import SERIES, SP500
from trading.data.store import Store

NOW = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture
def snapshot(tmp_path: Path) -> tuple[Store, str]:
    """Invented values on both sides of the lock."""
    store = Store(tmp_path)
    table = pa.table(
        {
            "day": [date(2023, 12, 29), date(2024, 1, 2)],
            "open": [1.0, 2.0],
            "close": [1.0, 2.0],
        }
    )
    file = store.save_raw(SERIES[SP500], table, NOW)
    return store, store.create_snapshot({SP500: file}, NOW)


def test_locked_years_are_left_out_by_default(snapshot: tuple[Store, str]) -> None:
    data = ResearchData(*snapshot, Review(), unlocked=False)
    assert [row.day for row in data.series(SP500)] == [date(2023, 12, 29)]


def test_asking_for_locked_years_is_refused(snapshot: tuple[Store, str]) -> None:
    data = ResearchData(*snapshot, Review(), unlocked=False)
    with pytest.raises(LockedDataError):
        data.series(SP500, until=date(2024, 1, 1))


def test_unlocked_data_must_still_be_asked_for(snapshot: tuple[Store, str]) -> None:
    data = ResearchData(*snapshot, Review(), unlocked=True)
    assert len(data.series(SP500)) == 1
    assert len(data.series(SP500, until=date(2024, 12, 31))) == 2


def test_lock_starts_where_the_spec_says() -> None:
    assert date(2023, 12, 31) == LAST_OPEN_DAY
