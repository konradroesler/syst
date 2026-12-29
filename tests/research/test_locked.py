import sqlite3
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import msgspec
import pyarrow as pa
import pytest

from trading.config.settings import (
    AccountSettings,
    ExampleStrategySettings,
    SystemSettings,
    load,
)
from trading.data.research import LAST_LOCKED_DAY, ResearchData
from trading.data.review import Review
from trading.data.series import ETF_2X, SERIES
from trading.data.store import Store
from trading.research.code_version import CodeVersion
from trading.research.locked import LOCKED_YEARS, check_ready, open_locked_years
from trading.research.market import Market, invented_market
from trading.research.report import (
    LOCKED_CRITERION,
    Criterion,
    Performance,
    ResearchReport,
    Status,
    VariantReport,
)
from trading.research.run import Run
from trading.research.trials import TrialLog
from trading.research.walk_forward import Runner, Variant, Years
from trading.strategy.base import Decision

CONFIG = Path(__file__).parents[2] / "config"
SETTINGS = load(CONFIG / "strategies" / "example.toml", ExampleStrategySettings)
SYSTEM = load(CONFIG / "system.toml", SystemSettings)
UNLOCKED = msgspec.structs.replace(SYSTEM, research_unlocked=True)
NOW = datetime(2027, 1, 4, tzinfo=UTC)
YEARS = Years(first=2021, first_test=2022, last=2023)


class Never:
    def __init__(self, settings: ExampleStrategySettings) -> None:
        pass

    def decide(
        self, closes: Mapping[str, Sequence[float]], positions: Mapping[str, int]
    ) -> Decision:
        return Decision(dict.fromkeys(positions, 0.0), "never")


class BuyOnce(Never):
    def decide(
        self, closes: Mapping[str, Sequence[float]], positions: Mapping[str, int]
    ) -> Decision:
        return Decision(dict.fromkeys(positions, 1.0), "always")


GRID = {"average_days": (10, 20)}
IDLE = Variant("idle", ETF_2X, SETTINGS, GRID, Never)
BUYER = Variant("buyer", ETF_2X, SETTINGS, GRID, BuyOnce)
VARIANTS = [IDLE, BUYER]


@pytest.fixture(scope="module")
def full_market() -> Market:
    return invented_market(seed=2, until=LAST_LOCKED_DAY)


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "trials.sqlite"


@pytest.fixture
def runner(path: Path) -> Runner:
    return Runner(
        market=invented_market(seed=2),
        account=load(CONFIG / "account.toml", AccountSettings),
        system=SYSTEM,
        log=TrialLog(path, clock=lambda: NOW),
        code=CodeVersion({}, is_committed=True),
        years=YEARS,
    )


def report(status: Status = Status.PASS) -> ResearchReport:
    run = Run([(date(2022, 1, 3), 0.0)], Decimal(1), Decimal(1), 0, 0, Decimal(0))
    criteria = [
        Criterion("1 invented", status, ""),
        Criterion(LOCKED_CRITERION, Status.LOCKED, ""),
    ]
    entries = [
        VariantReport(v.name, run, Performance(0, 0, 0), {}, list(criteria)) for v in VARIANTS
    ]
    return ResearchReport("invented", YEARS, 1, {}, entries)


def refuse() -> Market:
    raise AssertionError("locked prices must not be loaded")


def openings(path: Path) -> list[str]:
    with closing(sqlite3.connect(path)) as connection:
        return [row[0] for row in connection.execute("select strategy from opening")]


def test_opening_fills_in_criterion_5_of_that_variant_only(
    runner: Runner, path: Path, full_market: Market
) -> None:
    result = open_locked_years(runner, VARIANTS, report(), "idle", lambda: full_market)
    idle, buyer = result.variants
    assert idle.criteria[1].status is Status.PASS  # no trades, no loss
    assert idle.passed
    assert buyer.criteria[1].status is Status.LOCKED
    assert openings(path) == ["idle"]
    # Two combinations on the open years, then only one of them on the locked years.
    with closing(sqlite3.connect(path)) as connection:
        rows = connection.execute("select first_day, last_day from trials order by id").fetchall()
    assert rows == [("2021-01-01", "2023-12-31")] * 2 + [("2024-01-01", "2026-12-31")]


def test_a_loss_fails(runner: Runner, full_market: Market) -> None:
    falling = replace(full_market, instruments=dict(full_market.instruments))
    instrument = falling.instruments[ETF_2X]
    prices = [
        replace(p, open=Decimal(1000 - i) / 10, close=Decimal(1000 - i) / 10)
        for i, p in enumerate(instrument.prices[-900:])
    ]
    market = replace(falling, instruments={ETF_2X: replace(instrument, prices=prices)})
    result = open_locked_years(runner, VARIANTS, report(), "buyer", lambda: market)
    assert result.variants[1].criteria[1].status is Status.FAIL


def test_only_one_variant_ever_sees_the_locked_years(
    runner: Runner, path: Path, full_market: Market
) -> None:
    open_locked_years(runner, VARIANTS, report(), "idle", lambda: full_market)
    with pytest.raises(ValueError, match="already opened for idle"):
        open_locked_years(runner, VARIANTS, report(), "buyer", refuse)
    # The same one may be repeated, for example after a crash.
    open_locked_years(runner, VARIANTS, report(), "idle", lambda: full_market)
    assert openings(path) == ["idle"]


def test_opening_is_recorded_before_locked_prices_are_loaded(runner: Runner, path: Path) -> None:
    seen: list[str] = []

    def crash() -> Market:
        seen.extend(openings(path))
        raise RuntimeError("crash")

    with pytest.raises(RuntimeError, match="crash"):
        open_locked_years(runner, VARIANTS, report(), "idle", crash)
    assert seen == ["idle"]


def test_a_variant_that_already_failed_does_not_open_them(runner: Runner, path: Path) -> None:
    with pytest.raises(ValueError, match="already failed"):
        open_locked_years(runner, VARIANTS, report(Status.FAIL), "idle", refuse)
    assert openings(path) == []


def test_the_opening_cannot_be_erased(runner: Runner, path: Path) -> None:
    runner.log.open_locked_years("idle", SETTINGS)
    for statement in ("delete from opening", "update opening set strategy = 'buyer'"):
        with (
            closing(sqlite3.connect(path)) as connection,
            pytest.raises(sqlite3.IntegrityError, match="append-only"),
        ):
            connection.execute(statement)


@pytest.fixture
def stored(tmp_path: Path) -> Callable[[date], ResearchData]:
    def make(last: date) -> ResearchData:
        store = Store(tmp_path / "data")
        table = pa.table({"day": [last], "open": [1.0], "close": [1.0]})
        file = store.save_raw(SERIES[ETF_2X], table, NOW)
        return ResearchData(
            store, store.create_snapshot({ETF_2X: file}, NOW), Review(), unlocked=True
        )

    return make


def test_every_step_is_needed(stored: Callable[[date], ResearchData]) -> None:
    complete = stored(date(2026, 12, 30))  # the last Xetra day of 2026
    check_ready(complete, UNLOCKED, VARIANTS, "idle")
    with pytest.raises(ValueError, match="research_unlocked"):
        check_ready(complete, SYSTEM, VARIANTS, "idle")
    with pytest.raises(ValueError, match="no variant"):
        check_ready(complete, UNLOCKED, VARIANTS, "other")


def test_incomplete_data_does_not_use_up_the_opening(
    stored: Callable[[date], ResearchData],
) -> None:
    with pytest.raises(ValueError, match="include-locked"):
        check_ready(stored(date(2026, 12, 29)), UNLOCKED, VARIANTS, "idle")


def test_locked_years_match_the_spec() -> None:
    assert list(LOCKED_YEARS.all) == [2024, 2025, 2026]
