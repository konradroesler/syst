"""Append-only log of every backtest, in SQLite.

A trial is written before its backtest starts and the outcome afterwards, so a run that crashes
or is interrupted still counts. The database itself refuses to change or delete rows.
"""

import argparse
import json
import sqlite3
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import Enum
from pathlib import Path
from typing import Any

import msgspec

from trading.research.code_version import CodeVersion
from trading.research.run import Run

_TABLES = {
    "trials": """
        id integer primary key,
        started_at text not null,
        strategy text not null,
        strategy_settings text not null,
        environment text not null,
        data_kind text not null,
        data_id text not null,
        first_day text not null,
        last_day text not null,
        code_commits text not null,
        code_is_committed integer not null
    """,
    "outcomes": """
        trial_id integer primary key references trials (id),
        finished_at text not null,
        error text,
        start_equity_eur text,
        end_equity_eur text,
        orders integer,
        costs_eur text
    """,
    "daily_returns": """
        trial_id integer not null references trials (id),
        day text not null,
        value real not null,
        primary key (trial_id, day)
    """,
    # The one opening of the locked years: the check allows a single row.
    "opening": """
        id integer primary key check (id = 1),
        opened_at text not null,
        strategy text not null,
        strategy_settings text not null
    """,
}


class DataKind(Enum):
    SYNTHETIC = "synthetic"
    REAL = "real"  # downloaded prices, and prices simulated from them


@dataclass(frozen=True)
class Trial:
    """Everything needed to repeat a backtest."""

    strategy: str
    strategy_settings: msgspec.Struct
    environment: Mapping[str, msgspec.Struct]  # all other settings files that were used
    data_kind: DataKind
    data_id: str  # snapshot ID, or how synthetic prices were made
    first_day: date
    last_day: date
    code: CodeVersion


@dataclass(frozen=True)
class LoggedTrial:
    id: int
    started_at: str
    strategy: str
    strategy_settings: str
    data_kind: DataKind
    status: str
    environment: str
    first_day: date
    last_day: date


class TrialLog:
    def __init__(self, path: Path, clock: Callable[[], datetime]) -> None:
        self._path = path
        self._clock = clock
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._transaction() as connection:
            for table, columns in _TABLES.items():
                connection.execute(f"create table if not exists {table} ({columns}) strict")
                for action in ("update", "delete"):
                    connection.execute(
                        f"create trigger if not exists {table}_no_{action} before {action}"
                        f" on {table} begin select raise(abort, 'the trial log is append-only');"
                        " end"
                    )

    def run(self, trial: Trial, backtest: Callable[[], Run]) -> Run:
        """Log the trial, run it and log what came out. Errors are logged and passed on."""
        if trial.data_kind is DataKind.REAL and not trial.code.is_committed:
            raise ValueError("commit all changes first: a result must be reproducible")
        trial_id = self._start(trial)
        try:
            result = backtest()
        except BaseException as error:  # an interrupted run counts too
            self._finish(trial_id, error=f"{type(error).__name__}: {error}")
            raise
        self._finish(trial_id, result=result)
        return result

    def open_locked_years(self, strategy: str, settings: msgspec.Struct) -> None:
        """Record which strategy the locked years are opened for. Only one is ever allowed.

        Repeating the same one is allowed, so that a crash does not waste the opening.
        """
        wanted = (strategy, settings_text(settings))
        with self._transaction() as connection:
            row = connection.execute("select strategy, strategy_settings from opening").fetchone()
            if row is None:
                connection.execute(
                    "insert into opening values (1, ?, ?, ?)", [self._now(), *wanted]
                )
            elif row != wanted:
                raise ValueError(f"the locked years were already opened for {row[0]}: {row[1]}")

    def trials(self) -> list[LoggedTrial]:
        with self._transaction() as connection:
            rows = connection.execute(
                "select id, started_at, strategy, strategy_settings, data_kind,"
                " case when trial_id is null then 'unfinished'"
                " when error is not null then error else 'ok' end,"
                " environment, first_day, last_day"
                " from trials left join outcomes on trial_id = id order by id"
            ).fetchall()
        return [
            LoggedTrial(
                number,
                started,
                strategy,
                settings,
                DataKind(kind),
                status,
                environment,
                date.fromisoformat(first),
                date.fromisoformat(last),
            )
            for number, started, strategy, settings, kind, status, environment, first, last in rows
        ]

    def returns(self, trial_id: int) -> list[tuple[date, float]]:
        with self._transaction() as connection:
            rows = connection.execute(
                "select day, value from daily_returns where trial_id = ? order by day", [trial_id]
            ).fetchall()
        return [(date.fromisoformat(day), value) for day, value in rows]

    def records(self) -> Iterator[dict[str, Any]]:
        """Every trial with everything stored about it, oldest first."""
        for trial in self.trials():
            with self._transaction() as connection:
                connection.row_factory = sqlite3.Row
                row = connection.execute("select * from trials where id = ?", [trial.id])
                outcome = connection.execute(
                    "select * from outcomes where trial_id = ?", [trial.id]
                ).fetchone()
                yield {
                    "trial": dict(row.fetchone()),
                    "outcome": dict(outcome) if outcome else None,
                    "returns": [
                        list(item)
                        for item in connection.execute(
                            "select day, value from daily_returns where trial_id = ? order by day",
                            [trial.id],
                        )
                    ],
                }

    def count_combinations(self, kind: DataKind = DataKind.REAL) -> int:
        """Distinct strategies and settings, for the Deflated Sharpe. Failed runs count too."""
        return len(
            {
                (trial.strategy, trial.strategy_settings)
                for trial in self.trials()
                if trial.data_kind is kind
            }
        )

    def _start(self, trial: Trial) -> int:
        with self._transaction() as connection:
            cursor = connection.execute(
                "insert into trials (started_at, strategy, strategy_settings, environment,"
                " data_kind, data_id, first_day, last_day, code_commits, code_is_committed)"
                " values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    self._now(),
                    trial.strategy,
                    settings_text(trial.strategy_settings),
                    _to_json(dict(trial.environment)),
                    trial.data_kind.value,
                    trial.data_id,
                    trial.first_day.isoformat(),
                    trial.last_day.isoformat(),
                    json.dumps(dict(trial.code.commits), sort_keys=True),
                    int(trial.code.is_committed),
                ],
            )
        if cursor.lastrowid is None:
            raise RuntimeError("the trial was not written")
        return cursor.lastrowid

    def _finish(
        self,
        trial_id: int,
        *,
        error: str | None = None,
        result: Run | None = None,
    ) -> None:
        summary: list[object] = [None] * 4
        if result is not None:
            summary = [
                str(result.start_equity_eur),
                str(result.end_equity_eur),
                result.orders,
                str(result.costs_eur),
            ]
        with self._transaction() as connection:
            connection.execute(
                "insert into outcomes values (?, ?, ?, ?, ?, ?, ?)",
                [trial_id, self._now(), error, *summary],
            )
            connection.executemany(
                "insert into daily_returns values (?, ?, ?)",
                [
                    (trial_id, day.isoformat(), value)
                    for day, value in (result.returns if result else ())
                ],
            )

    def _now(self) -> str:
        return self._clock().astimezone(UTC).isoformat()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self._path)) as connection:
            connection.execute("pragma foreign_keys = on")
            with connection:  # commits, or rolls back on an error
                yield connection


def settings_text(settings: msgspec.Struct) -> str:
    """Identifies a combination. Settings at their default are left out.

    So a setting that is added later, with a default that changes nothing, does not turn an
    already counted combination into a new one.
    """
    values = msgspec.to_builtins(settings)
    for field in msgspec.structs.fields(settings):
        if getattr(settings, field.name) == field.default:
            del values[field.encode_name]
    return _to_json(values)


def _to_json(value: object) -> str:
    # Sorted keys, so that equal settings always give equal text.
    return msgspec.json.encode(value, order="sorted").decode()


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="just trials", description="List all logged backtests.")
    parser.add_argument("--trials", type=Path, default=Path("data/trials.sqlite"))
    args = parser.parse_args(argv)
    if not args.trials.exists():
        parser.error(f"no trial log at {args.trials}")
    log = TrialLog(args.trials, clock=_no_clock)
    for trial in log.trials():
        print(
            f"{trial.id:5}  {trial.started_at[:19]}  {trial.data_kind.value:9}"
            f"  {trial.strategy}  {trial.strategy_settings}  {trial.status}"
        )
    print(f"Distinct combinations on real prices: {log.count_combinations()}")


def _no_clock() -> datetime:
    raise RuntimeError("listing trials must not write")


if __name__ == "__main__":
    main()
