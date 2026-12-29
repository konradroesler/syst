"""Run a grid of settings year by year, and choose settings from earlier years only."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from itertools import product

import msgspec

from trading.config.settings import AccountSettings, StrategySettings, SystemSettings
from trading.execution.costs import order_cost_eur
from trading.execution.simulated import run_backtest
from trading.research.code_version import CodeVersion
from trading.research.market import Market
from trading.research.metrics import excess_returns, sharpe
from trading.research.run import Run, chain, run_from_backtest
from trading.research.trials import Trial, TrialLog
from trading.strategy.base import Strategy


@dataclass(frozen=True)
class Years:
    first: int
    first_test: int
    last: int

    @property
    def all(self) -> range:
        return range(self.first, self.last + 1)

    @property
    def test(self) -> range:
        return range(self.first_test, self.last + 1)


# From SPEC.md, fixed before the first run. Only tests use other years.
SPEC_YEARS = Years(first=1999, first_test=2007, last=2023)


@dataclass(frozen=True)
class Variant[S: StrategySettings]:
    """One form of a strategy with the settings to try."""

    name: str
    instrument: str  # a key of Market.instruments
    settings: S
    grid: Mapping[str, Sequence[float]]  # setting -> values, in order
    make: Callable[[S], Strategy]

    def combinations(self) -> list[S]:
        return [
            msgspec.structs.replace(self.settings, **dict(zip(self.grid, values, strict=True)))
            for values in product(*self.grid.values())
        ]

    def neighbour(self, settings: S, name: str, step: int) -> S:
        """Settings with one value moved along its grid. At the edge it stays where it is."""
        values = self.grid[name]
        position = values.index(getattr(settings, name)) + step
        value = values[min(max(position, 0), len(values) - 1)]
        return msgspec.structs.replace(settings, **{name: value})


type YearlyRuns = Mapping[int, Run]


@dataclass
class Runner:
    """Runs settings on one market. Every run is logged; repeated requests are not rerun."""

    market: Market
    account: AccountSettings
    system: SystemSettings
    log: TrialLog
    code: CodeVersion
    years: Years = SPEC_YEARS
    _done: dict[tuple[str, StrategySettings, SystemSettings], YearlyRuns] = field(
        default_factory=dict
    )

    def run[S: StrategySettings](
        self, variant: Variant[S], settings: S, system: SystemSettings | None = None
    ) -> YearlyRuns:
        """All years, each starting again with the full account and without a position."""
        system = system or self.system
        key = (variant.name, settings, system)
        if key not in self._done:
            years: dict[int, Run] = {}

            def backtest() -> Run:
                for year in self.years.all:
                    years[year] = self._run_year(variant, settings, year, system)
                return chain(list(years.values()))

            self.log.run(self._trial(variant, settings, system), backtest)
            self._done[key] = years
        return self._done[key]

    def _run_year[S: StrategySettings](
        self, variant: Variant[S], settings: S, year: int, system: SystemSettings
    ) -> Run:
        instrument = self.market.instruments[variant.instrument]
        # Two earlier years are enough history for averages of up to 400 days.
        first, last = date(year - 2, 1, 1), date(year, 12, 31)
        prices = [price for price in instrument.prices if first <= price.day <= last]
        result = run_backtest(
            strategy=variant.make(settings),
            prices=prices,
            signals={
                name: [row for row in rows if first <= row.day <= last]
                for name, rows in self.market.signals.items()
            },
            trade_from=date(year, 1, 1),
            account=self.account,
            system=system,
            sizing=settings.sizing_rules(),
            symbol=variant.instrument,
            leverage_factor=instrument.leverage,
            price_decimals=instrument.price_decimals,
        )
        held = sum(fill.quantity for fill in result.fills)
        value = abs(held) * prices[-1].close
        return run_from_backtest(
            result, closing_cost_eur=order_cost_eur(value, system) if held else value
        )

    def environment(self, system: SystemSettings | None = None) -> dict[str, msgspec.Struct]:
        return {"account": self.account, "system": system or self.system}

    def _trial[S: StrategySettings](
        self, variant: Variant[S], settings: S, system: SystemSettings
    ) -> Trial:
        return Trial(
            strategy=variant.name,
            strategy_settings=settings,
            environment=self.environment(system),
            data_kind=self.market.data_kind,
            data_id=self.market.data_id,
            first_day=date(self.years.first, 1, 1),
            last_day=date(self.years.last, 12, 31),
            code=self.code,
        )


def choose_settings[S: StrategySettings](runner: Runner, variant: Variant[S]) -> dict[int, S]:
    """For each test year, the settings with the best Sharpe ratio on all earlier years.

    On a tie the first combination of the grid wins.
    """
    candidates = [
        (settings, _excess_by_year(runner, runner.run(variant, settings)))
        for settings in variant.combinations()
    ]
    chosen = {}
    for test_year in runner.years.test:

        def past_sharpe(
            candidate: tuple[S, Mapping[int, list[float]]], end: int = test_year
        ) -> float:
            return sharpe(
                [x for year, values in candidate[1].items() if year < end for x in values]
            )

        chosen[test_year] = max(candidates, key=past_sharpe)[0]
    return chosen


def follow[S: StrategySettings](
    runner: Runner,
    variant: Variant[S],
    settings: Mapping[int, S],
    system: SystemSettings | None = None,
) -> Run:
    """The test years joined together, each with its own settings."""
    return chain([runner.run(variant, settings[year], system)[year] for year in runner.years.test])


def _excess_by_year(runner: Runner, years: YearlyRuns) -> dict[int, list[float]]:
    returns = [item for run in years.values() for item in run.returns]
    excess = excess_returns(returns, runner.market.overnight_percent)
    result: dict[int, list[float]] = {year: [] for year in years}
    for (day, _), value in zip(returns, excess, strict=True):
        result[day.year].append(value)
    return result
