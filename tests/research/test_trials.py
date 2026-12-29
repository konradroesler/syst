import sqlite3
import subprocess
from collections.abc import Callable
from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import msgspec
import pytest

from trading.research.code_version import CodeVersion, code_version
from trading.research.run import Run
from trading.research.trials import DataKind, Trial, TrialLog, settings_text


class Settings(msgspec.Struct, frozen=True):
    average_days: int
    target_weight: float


NOW = datetime(2020, 1, 1, 8, tzinfo=UTC)
TRIAL = Trial(
    strategy="invented",
    strategy_settings=Settings(average_days=20, target_weight=0.5),
    environment={},
    data_kind=DataKind.REAL,
    data_id="abc",
    first_day=date(2015, 1, 5),
    last_day=date(2015, 1, 6),
    code=CodeVersion({"syst": "123"}, is_committed=True),
)
RESULT = Run(
    returns=[(date(2015, 1, 5), 0.1), (date(2015, 1, 6), -0.5)],
    start_equity_eur=Decimal(1000),
    end_equity_eur=Decimal(550),
    orders=1,
    unfilled_entries=0,
    costs_eur=Decimal("1.45"),
)


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "trials.sqlite"


@pytest.fixture
def log(path: Path) -> TrialLog:
    return TrialLog(path, clock=lambda: NOW)


def with_average(days: int) -> Trial:
    settings = Settings(average_days=days, target_weight=0.5)
    return replace(TRIAL, strategy_settings=settings)


def failing(error: BaseException) -> Callable[[], Run]:
    def backtest() -> Run:
        raise error

    return backtest


def test_result_and_daily_returns_are_stored(log: TrialLog, path: Path) -> None:
    assert log.run(TRIAL, lambda: RESULT) is RESULT
    (entry,) = TrialLog(path, clock=lambda: NOW).trials()  # still there after reopening
    assert entry.status == "ok"
    assert entry.strategy_settings == '{"average_days":20,"target_weight":0.5}'
    days, values = zip(*log.returns(entry.id), strict=True)
    assert days == (date(2015, 1, 5), date(2015, 1, 6))
    assert values == pytest.approx((0.1, -0.5))
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute(
            "select code_commits, data_id, end_equity_eur, orders, costs_eur"
            " from trials join outcomes on trial_id = id"
        ).fetchall() == [('{"syst": "123"}', "abc", "550", 1, "1.45")]


@pytest.mark.parametrize("error", [RuntimeError("order denied"), KeyboardInterrupt()])
def test_failed_and_interrupted_runs_are_logged(log: TrialLog, error: BaseException) -> None:
    with pytest.raises(type(error)):
        log.run(TRIAL, failing(error))
    assert log.trials()[0].status.startswith(type(error).__name__)
    assert log.count_combinations() == 1


def test_trial_is_on_disk_before_the_backtest_starts(log: TrialLog) -> None:
    seen: list[str] = []

    def backtest() -> Run:
        seen.extend(trial.status for trial in log.trials())
        return RESULT

    log.run(TRIAL, backtest)
    assert seen == ["unfinished"]


@pytest.mark.parametrize("table", ["trials", "outcomes", "daily_returns"])
@pytest.mark.parametrize("statement", ["delete from {}", "update {} set rowid = 99"])
def test_nothing_can_be_changed_or_deleted(
    log: TrialLog, path: Path, table: str, statement: str
) -> None:
    log.run(TRIAL, lambda: RESULT)
    with (
        closing(sqlite3.connect(path)) as connection,
        pytest.raises(sqlite3.IntegrityError, match="append-only"),
    ):
        connection.execute(statement.format(table))


def test_only_distinct_combinations_on_real_prices_count(log: TrialLog) -> None:
    trials = [
        with_average(20),
        with_average(20),
        replace(with_average(20), last_day=date(2016, 1, 1)),
        with_average(30),
        replace(with_average(20), strategy="other"),
        replace(with_average(40), data_kind=DataKind.SYNTHETIC),
    ]
    for trial in trials:
        log.run(trial, lambda: RESULT)
    assert len(log.trials()) == 6
    assert log.count_combinations() == 3


def test_uncommitted_code_may_only_run_on_synthetic_prices(log: TrialLog) -> None:
    dirty = replace(TRIAL, code=CodeVersion({"syst": "123"}, is_committed=False))
    with pytest.raises(ValueError, match="commit"):
        log.run(dirty, failing(AssertionError("must not run")))
    log.run(replace(dirty, data_kind=DataKind.SYNTHETIC), lambda: RESULT)
    assert log.count_combinations() == 0


def test_code_version_notices_changed_and_new_files(tmp_path: Path) -> None:
    def git(*arguments: str) -> None:
        identity = ["-c", "user.name=test", "-c", "user.email=test@example.com"]
        options = [*identity, "-c", "commit.gpgsign=false"]
        subprocess.run(["git", "-C", str(tmp_path), *options, *arguments], check=True)

    git("init", "--quiet")
    file = tmp_path / "code.py"
    file.write_text("1")
    git("add", "code.py")
    git("commit", "--quiet", "--message", "test")
    clean = code_version({"test": tmp_path})
    assert clean.is_committed
    assert len(clean.commits["test"]) == 40
    file.write_text("2")
    assert not code_version({"test": tmp_path}).is_committed
    git("commit", "--quiet", "--all", "--message", "test")
    (tmp_path / "new.py").touch()
    assert not code_version({"test": tmp_path}).is_committed


def test_missing_repository_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(OSError, match="git"):
        code_version({"none": tmp_path / "none"})


class LaterSettings(msgspec.Struct, frozen=True):
    """The same settings after one with a default was added."""

    average_days: int
    target_weight: float
    added: float = 0.03


def test_a_setting_added_later_does_not_change_old_combinations() -> None:
    old = settings_text(Settings(average_days=20, target_weight=0.5))
    # As if read from a file, so equal but not the same object.
    same = LaterSettings(average_days=20, target_weight=0.5, added=float("0.03"))
    assert settings_text(same) == old
    assert settings_text(msgspec.structs.replace(same, added=0.05)) != old
