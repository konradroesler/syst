import json
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import msgspec
import pytest

from trading.research.code_version import CodeVersion
from trading.research.run import Run
from trading.research.trial_export import export_trials
from trading.research.trials import DataKind, Trial, TrialLog


class Settings(msgspec.Struct, frozen=True):
    days: int


RESULT = Run(
    [(date(2015, 1, 5), 0.1), (date(2015, 1, 6), -1 / 3)],
    Decimal(1000),
    Decimal(9),
    1,
    0,
    Decimal(2),
)


def make_log(path: Path, days: list[int]) -> TrialLog:
    log = TrialLog(path, clock=lambda: datetime(2020, 1, 1, tzinfo=UTC))
    for value in days:
        trial = Trial(
            strategy="invented",
            strategy_settings=Settings(value),
            environment={},
            data_kind=DataKind.REAL,
            data_id="abc",
            first_day=date(2015, 1, 5),
            last_day=date(2015, 1, 6),
            code=CodeVersion({"syst": "123"}, is_committed=True),
        )
        log.run(trial, lambda: RESULT)
    return log


def test_export_loses_nothing(tmp_path: Path) -> None:
    log = make_log(tmp_path / "log.sqlite", [1, 2])
    with pytest.raises(RuntimeError):
        log.run(_trial_of(log), _crash)
    assert export_trials(log, tmp_path / "out") == 3
    files = sorted((tmp_path / "out").iterdir())
    records = [json.loads(file.read_text()) for file in files]
    with closing(sqlite3.connect(tmp_path / "log.sqlite")) as connection:
        for table, column in (("trials", "id"), ("outcomes", "trial_id")):
            rows = connection.execute(f"select * from {table} order by {column}").fetchall()
            key = "trial" if table == "trials" else "outcome"
            assert [tuple(record[key].values()) for record in records] == rows
        rows = connection.execute("select * from daily_returns order by trial_id, day").fetchall()
    exported = [(r["trial"]["id"], *item) for r in records for item in r["returns"]]
    assert exported == rows
    assert "crash" in records[2]["outcome"]["error"]


def _crash() -> Run:
    raise RuntimeError("crash")


def _trial_of(log: TrialLog) -> Trial:
    return Trial(
        "invented", Settings(3), {}, DataKind.REAL, "abc", date(2015, 1, 5), date(2015, 1, 6),
        CodeVersion({}, is_committed=True),
    )  # fmt: skip


def test_only_new_trials_are_written(tmp_path: Path) -> None:
    make_log(tmp_path / "log.sqlite", [1])
    assert export_trials(make_log(tmp_path / "log.sqlite", []), tmp_path / "out") == 1
    assert export_trials(make_log(tmp_path / "log.sqlite", [2]), tmp_path / "out") == 1
    assert export_trials(make_log(tmp_path / "log.sqlite", []), tmp_path / "out") == 0


def test_a_lost_or_changed_log_is_noticed(tmp_path: Path) -> None:
    export_trials(make_log(tmp_path / "log.sqlite", [1, 2]), tmp_path / "out")
    with pytest.raises(ValueError, match="missing from the trial log"):
        export_trials(make_log(tmp_path / "shorter.sqlite", [1]), tmp_path / "out")
    with pytest.raises(ValueError, match="differs"):
        export_trials(make_log(tmp_path / "other.sqlite", [1, 3]), tmp_path / "out")
