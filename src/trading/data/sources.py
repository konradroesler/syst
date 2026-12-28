"""Downloads from the free sources. Each returns what the source sent, as a table."""

import csv
import subprocess
from collections.abc import Callable, Mapping
from datetime import date, timedelta
from typing import Any

import pyarrow as pa
import yfinance

from trading.data.series import SeriesSpec, Source

type Fetch = Callable[[SeriesSpec, date], pa.Table]

_TIMEOUT_S = 180


def fetch_yahoo(spec: SeriesSpec, end: date) -> pa.Table:
    yfinance.config.debug.hide_exceptions = False
    frame = yfinance.Ticker(spec.symbol).history(
        start=spec.start,
        end=end + timedelta(days=1),  # Yahoo leaves out the end date
        auto_adjust=False,  # keep the traded prices; adjusted ones are rewritten all the time
        actions=True,
        timeout=60,
    )
    return parse_yahoo(frame)


def parse_yahoo(frame: Any) -> pa.Table:  # noqa: ANN401  (untyped pandas frame)
    if frame.empty:
        raise ValueError("Yahoo sent no rows")
    columns: dict[str, Any] = {
        "day": pa.array([stamp.date() for stamp in frame.index], pa.date32())
    }
    for name in frame.columns:
        # from_pandas turns nan into null, which the missing-day check then reports.
        values = pa.array(frame[name].astype("float64"), pa.float64(), from_pandas=True)
        columns[str(name).lower().replace(" ", "_")] = values
    return pa.table(columns)


def fetch_ecb(spec: SeriesSpec, end: date) -> pa.Table:
    flow, _, key = spec.symbol.partition(".")
    text = _curl(
        f"https://data-api.ecb.europa.eu/service/data/{flow}/{key}"
        f"?format=csvdata&detail=dataonly&startPeriod={spec.start}&endPeriod={end}"
    )
    return parse_csv(text, day="TIME_PERIOD", value="OBS_VALUE")


def fetch_fred(spec: SeriesSpec, end: date) -> pa.Table:
    text = _curl(
        "https://fred.stlouisfed.org/graph/fredgraph.csv"
        f"?id={spec.symbol}&cosd={spec.start}&coed={end}"
    )
    return parse_csv(text, day="observation_date", value=spec.symbol)


def parse_csv(text: str, *, day: str, value: str) -> pa.Table:
    """Two columns of a CSV file. An empty value (a holiday) becomes null."""
    reader = csv.DictReader(text.splitlines())
    if not {day, value} <= set(reader.fieldnames or ()):
        raise ValueError(f"expected columns {day} and {value}, got {reader.fieldnames}")
    rows = list(reader)
    if not rows:
        raise ValueError("the source sent no rows")
    values = pa.array([float(row[value]) if row[value] else None for row in rows], pa.float64())
    return pa.table(
        {
            "day": pa.array([date.fromisoformat(row[day]) for row in rows], pa.date32()),
            "open": pa.nulls(len(rows), pa.float64()),
            "close": values,
        }
    )


def _curl(url: str) -> str:
    """Use curl, because FRED drops connections from Python's own HTTP clients."""
    command = ["curl", "--silent", "--show-error", "--fail", "--max-time", str(_TIMEOUT_S), url]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise OSError(f"download failed: {result.stderr.strip()} ({url})")
    return result.stdout


FETCHERS: Mapping[Source, Fetch] = {
    Source.YAHOO: fetch_yahoo,
    Source.ECB: fetch_ecb,
    Source.FRED: fetch_fred,
}
