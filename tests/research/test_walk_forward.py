from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import msgspec
import pytest

from trading.config.settings import (
    AccountSettings,
    ExampleStrategySettings,
    StrategySettings,
    SystemSettings,
    load,
)
from trading.data.series import ETF_2X, SP500
from trading.research.code_version import CodeVersion
from trading.research.market import INDEX_1X, Market, invented_market
from trading.research.metrics import excess_returns, sharpe
from trading.research.report import (
    Performance,
    Status,
    beats_holding,
    format_report,
    logged_sharpes,
    research,
)
from trading.research.run import Run
from trading.research.trials import DataKind, TrialLog
from trading.research.walk_forward import (
    Runner,
    Variant,
    YearlyRuns,
    Years,
    choose_settings,
    follow,
)
from trading.strategy.base import Decision, Strategy

CONFIG = Path(__file__).parents[2] / "config"
SETTINGS = load(CONFIG / "strategies" / "example.toml", ExampleStrategySettings)
NOW = datetime(2020, 1, 1, tzinfo=UTC)
YEARS = Years(first=2008, first_test=2010, last=2012)


class IndexAverage:
    """Holds the traded instrument while the index is above its average."""

    def __init__(self, settings: ExampleStrategySettings) -> None:
        self._settings = settings

    def decide(
        self, closes: Mapping[str, Sequence[float]], positions: Mapping[str, int]
    ) -> Decision:
        (name,) = positions
        recent = closes[SP500][-self._settings.average_days :]
        above = recent[-1] > sum(recent) / len(recent)
        return Decision({name: 1.0 if above else 0.0}, "average")


def make(settings: ExampleStrategySettings) -> Strategy:
    return IndexAverage(settings)


VARIANT = Variant("test", ETF_2X, SETTINGS, {"average_days": (10, 20, 50)}, make)


@pytest.fixture(scope="module")
def market() -> Market:
    return invented_market(seed=1)


@pytest.fixture
def runner(market: Market, tmp_path: Path) -> Runner:
    return Runner(
        market=market,
        account=load(CONFIG / "account.toml", AccountSettings),
        system=load(CONFIG / "system.toml", SystemSettings),
        log=TrialLog(tmp_path / "trials.sqlite", clock=lambda: NOW),
        code=CodeVersion({}, is_committed=True),
        years=YEARS,
    )


class PreparedRunner(Runner):
    """Returns prepared results instead of running anything."""

    results: dict[int, dict[int, float]]  # average_days -> year -> the higher of two returns

    def run[S: StrategySettings](
        self, variant: Variant[S], settings: S, system: SystemSettings | None = None
    ) -> YearlyRuns:
        years = self.results[getattr(settings, "average_days")]  # noqa: B009
        return {
            year: Run(
                [(date(year, 6, 1), high), (date(year, 6, 2), high / 2)],
                Decimal(1000),
                Decimal(1000) * Decimal(str((1 + high) * (1 + high / 2))),
                0,
                0,
                Decimal(0),
            )
            for year, high in years.items()
        }


def test_settings_are_chosen_from_earlier_years_only(market: Market, runner: Runner) -> None:
    prepared = PreparedRunner(market, runner.account, runner.system, runner.log, runner.code, YEARS)
    prepared.results = {
        10: {2008: 0.02, 2009: 0.02, 2010: -0.09, 2011: -0.09, 2012: 0.09},
        20: {2008: 0.01, 2009: -0.01, 2010: 0.05, 2011: 0.05, 2012: -0.09},
        50: {2008: -0.01, 2009: -0.01, 2010: -0.01, 2011: -0.01, 2012: 0.50},
    }
    chosen = {
        year: s.average_days for year, s in choose_settings(prepared, VARIANT, YEARS.test).items()
    }
    # 10 is best until 2009, and stays chosen for 2010 although it loses then.
    assert chosen == {2010: 10, 2011: 20, 2012: 20}
    path = follow(prepared, VARIANT, choose_settings(prepared, VARIANT, YEARS.test))
    assert [value for _, value in path.returns] == [-0.09, -0.045, 0.05, 0.025, -0.09, -0.045]


def test_grid_and_neighbours() -> None:
    variant = Variant(
        "v", ETF_2X, SETTINGS, {"average_days": (10, 20), "vol_window": (10, 20)}, make
    )
    pairs = [(s.average_days, s.vol_window) for s in variant.combinations()]
    assert pairs == [(10, 10), (10, 20), (20, 10), (20, 20)]
    first = variant.combinations()[0]
    assert variant.neighbour(first, "average_days", 1).average_days == 20
    assert variant.neighbour(first, "average_days", -1) == first  # already at the edge


def test_every_year_starts_with_the_full_account_and_known_history(runner: Runner) -> None:
    years = runner.run(VARIANT, SETTINGS)
    assert list(years) == list(YEARS.all)
    for year, run in years.items():
        assert run.start_equity_eur == 1000
        assert {day.year for day, _ in run.returns} == {year}
        assert run.orders > 0
    assert runner.run(VARIANT, SETTINGS) is years
    assert len(runner.log.trials()) == 1


def test_invented_market_joins_simulated_and_real_prices(market: Market) -> None:
    prices = market.instruments[ETF_2X].prices
    days = [price.day for price in prices]
    assert days == sorted(set(days))
    assert (days[0], days[-1]) == (date(1999, 1, 5), date(2023, 12, 29))
    join = days.index(date(2010, 3, 4))
    assert prices[join - 1].session != prices[join].session
    assert abs(prices[join].close / prices[join - 1].close - 1) < 0.15
    assert market.instruments[INDEX_1X].prices[0].open > 0
    assert market.data_kind is DataKind.SYNTHETIC


def test_report_on_invented_prices(runner: Runner) -> None:
    report = research(runner, [VARIANT])
    (variant,) = report.variants
    assert [c.name[0] for c in variant.criteria] == ["1", "2", "3", "4", "5"]
    assert variant.criteria[4].status is Status.LOCKED
    assert not variant.passed
    assert set(variant.chosen) == set(YEARS.test)
    # Doubled costs are logged but are not another combination.
    assert report.trials == 3
    assert len(runner.log.trials()) > 3
    text = format_report(report)
    assert "test: NOT PASSED" in text
    assert f"hold {ETF_2X}" in text


def test_beating_one_benchmark_or_one_measure_is_not_enough() -> None:
    own = Performance(0.1, sharpe=1.0, max_drawdown=0.2)
    worse = Performance(0.1, sharpe=0.5, max_drawdown=0.3)
    assert beats_holding(own, {"a": worse, "b": worse}).status is Status.PASS
    for better in (
        Performance(0.1, sharpe=1.0, max_drawdown=0.3),
        Performance(0.1, sharpe=0.5, max_drawdown=0.2),
    ):
        assert beats_holding(own, {"a": worse, "b": better}).status is Status.FAIL


def test_spread_of_sharpes_covers_every_logged_combination_once(runner: Runner) -> None:
    def sharpes_of(variant: Variant[ExampleStrategySettings]) -> list[float]:
        return [
            sharpe(
                excess_returns(
                    [x for year in YEARS.test for x in runner.run(variant, s)[year].returns],
                    runner.market.overnight_percent,
                )
            )
            for s in variant.combinations()
        ]

    first = sharpes_of(VARIANT)
    assert sorted(logged_sharpes(runner)) == pytest.approx(sorted(first))

    # An earlier batch counts too, also when it is read by a new process.
    other = replace(VARIANT, name="other", instrument=INDEX_1X)
    both = sorted(first + sharpes_of(other))
    fresh = replace(runner, _done={})
    assert sorted(logged_sharpes(fresh)) == pytest.approx(both)

    # Doubled costs, a repeated run, a failed run and other years do not.
    doubled = msgspec.structs.replace(runner.system, commission_min_eur=2.5)
    fresh.run(VARIANT, SETTINGS, doubled)
    fresh.run(VARIANT, SETTINGS)
    replace(runner, _done={}, years=Years(2013, 2013, 2014)).run(VARIANT, SETTINGS)

    def broken(settings: ExampleStrategySettings) -> Strategy:
        raise RuntimeError("a bug")

    with pytest.raises(RuntimeError):
        fresh.run(replace(VARIANT, name="broken", make=broken), SETTINGS)
    assert sorted(logged_sharpes(fresh)) == pytest.approx(both)
    assert runner.log.count_combinations(DataKind.SYNTHETIC) == len(both) + 1  # the failed one


def test_settings_added_later_do_not_hide_older_trials(runner: Runner) -> None:
    runner.run(VARIANT, SETTINGS)
    changed = msgspec.structs.replace(runner.system, max_unchanged_closes=7)  # not a cost
    assert len(logged_sharpes(replace(runner, _done={}, system=changed))) == 1
