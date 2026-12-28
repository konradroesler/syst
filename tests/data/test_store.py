from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from trading.data.series import EURUSD, SERIES, SP500, Observation
from trading.data.store import Store

NOW = datetime(2020, 1, 1, 7, tzinfo=UTC)
DAY = date(2015, 1, 5)
END = date(2015, 12, 31)


def table(*closes: float | None) -> pa.Table:
    days = [DAY + timedelta(days=i) for i in range(len(closes))]
    return pa.table(
        {"day": days, "open": pa.array(closes, pa.float64()), "close": pa.array(closes)}
    )


def test_download_is_read_back_with_its_origin(tmp_path: Path) -> None:
    store = Store(tmp_path)
    file = store.save_raw(SERIES[SP500], table(1.5, None, 2.5), NOW)
    assert store.read(file, until=END) == [
        Observation(DAY, 1.5, 1.5),
        Observation(DAY + timedelta(days=2), 2.5, 2.5),
    ]
    metadata = pq.read_schema(tmp_path / file.path).metadata
    assert metadata[b"source"] == b"yfinance"
    assert metadata[b"symbol"] == b"^GSPC"
    assert metadata[b"downloaded_at"] == b"2020-01-01T07:00:00+00:00"


def test_until_includes_that_day_and_nothing_later(tmp_path: Path) -> None:
    store = Store(tmp_path)
    file = store.save_raw(SERIES[SP500], table(1.0, 2.0, 3.0), NOW)
    assert [row.close for row in store.read(file, until=DAY + timedelta(days=1))] == [1.0, 2.0]


def test_nothing_is_overwritten(tmp_path: Path) -> None:
    store = Store(tmp_path)
    file = store.save_raw(SERIES[SP500], table(1.0), NOW)
    with pytest.raises(FileExistsError):
        store.save_raw(SERIES[SP500], table(1.0), NOW)
    store.create_snapshot({SP500: file}, NOW)
    with pytest.raises(FileExistsError):
        store.create_snapshot({SP500: file}, NOW)


def test_snapshot_keeps_naming_the_same_files(tmp_path: Path) -> None:
    store = Store(tmp_path)
    assert store.latest_snapshot() is None
    old = {
        SP500: store.save_raw(SERIES[SP500], table(1.0), NOW),
        EURUSD: store.save_raw(SERIES[EURUSD], table(1.1), NOW),
    }
    first = store.create_snapshot(old, NOW)
    later = NOW + timedelta(days=1)
    new = store.save_raw(SERIES[SP500], table(2.0), later)
    second = store.create_snapshot({**old, SP500: new}, later)
    assert first != second
    assert store.latest_snapshot() == second
    assert store.snapshot_files(first) == old


def test_changed_files_are_detected(tmp_path: Path) -> None:
    store = Store(tmp_path)
    file = store.save_raw(SERIES[SP500], table(1.0), NOW)
    snapshot = store.create_snapshot({SP500: file}, NOW)
    with (tmp_path / file.path).open("ab") as raw:
        raw.write(b"x")
    with pytest.raises(ValueError, match="was changed"):
        store.read(file, until=END)
    manifest = tmp_path / "snapshots" / f"{snapshot}.json"
    manifest.write_text(manifest.read_text().replace(file.sha256, "0" * 64))
    with pytest.raises(ValueError, match="was changed"):
        store.snapshot_files(snapshot)
