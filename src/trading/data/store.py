"""Append-only storage for raw downloads, and snapshots that name an exact set of them.

raw/<series>/<download time>-<hash>.parquet   what the source returned, never changed
snapshots/<id>.json                           the files and hashes that belong together
"""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from io import BytesIO
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from trading.data.series import Observation, SeriesSpec


@dataclass(frozen=True)
class RawFile:
    path: str  # relative to the store
    sha256: str


class Store:
    def __init__(self, root: Path) -> None:
        self._root = root

    def save_raw(self, spec: SeriesSpec, table: pa.Table, downloaded_at: datetime) -> RawFile:
        """Write one download. Source, symbol and time are stored inside the file."""
        stamp = downloaded_at.astimezone(UTC)
        metadata = {
            "source": spec.source.value,
            "symbol": spec.symbol,
            "downloaded_at": stamp.isoformat(),
        }
        buffer = BytesIO()
        pq.write_table(table.replace_schema_metadata(metadata), buffer)
        content = buffer.getvalue()
        digest = hashlib.sha256(content).hexdigest()
        path = Path("raw") / spec.name / f"{stamp:%Y%m%dT%H%M%S%fZ}-{digest[:12]}.parquet"
        _write_new(self._root / path, content)
        return RawFile(str(path), digest)

    def create_snapshot(self, files: Mapping[str, RawFile], created_at: datetime) -> str:
        entries = {name: asdict(file) for name, file in sorted(files.items())}
        snapshot_id = _snapshot_id(entries)
        manifest = {"created_at": created_at.astimezone(UTC).isoformat(), "files": entries}
        content = json.dumps(manifest, indent=2).encode()
        _write_new(self._root / "snapshots" / f"{snapshot_id}.json", content)
        return snapshot_id

    def latest_snapshot(self) -> str | None:
        times = {
            path.stem: datetime.fromisoformat(json.loads(path.read_text())["created_at"])
            for path in (self._root / "snapshots").glob("*.json")
        }
        return max(times, key=lambda name: times[name]) if times else None

    def snapshot_files(self, snapshot_id: str) -> dict[str, RawFile]:
        path = self._root / "snapshots" / f"{snapshot_id}.json"
        entries = json.loads(path.read_text())["files"]
        if _snapshot_id(entries) != snapshot_id:
            raise ValueError(f"{path} was changed after it was created")
        return {name: RawFile(**entry) for name, entry in entries.items()}

    def last_day(self, file: RawFile) -> date | None:
        """Newest day with a value, without returning any value."""
        return _last_day(self._root / file.path)

    def read(self, file: RawFile, *, until: date) -> list[Observation]:
        """Rows up to and including `until`, oldest first. Days without a value are left out."""
        path = self._root / file.path
        if hashlib.sha256(path.read_bytes()).hexdigest() != file.sha256:
            raise ValueError(f"{path} was changed after it was downloaded")
        with duckdb.connect() as connection:
            rows = connection.execute(
                "select day, close, open from read_parquet(?)"
                " where day <= ? and close is not null order by day",
                [str(path), until],
            ).fetchall()
        return [Observation(day, close, opening) for day, close, opening in rows]


def _last_day(path: Path) -> date | None:
    with duckdb.connect() as connection:
        row = connection.execute(
            "select max(day) from read_parquet(?) where close is not null", [str(path)]
        ).fetchone()
    return row[0] if row else None


def _snapshot_id(entries: Mapping[str, Mapping[str, str]]) -> str:
    return hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()[:16]


def _write_new(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as file:  # "x" fails if the file exists: nothing is overwritten
        file.write(content)
