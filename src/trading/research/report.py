"""The five pass criteria of SPEC.md, checked for each variant."""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Any

import msgspec

from trading.config.settings import SystemSettings
from trading.research.benchmark import buy_and_hold
from trading.research.market import INDEX_1X
from trading.research.metrics import (
    DatedReturns,
    deflated_sharpe,
    excess_returns,
    growth,
    max_drawdown,
    sharpe,
    yearly_sharpe,
)
from trading.research.run import Run
from trading.research.walk_forward import (
    Runner,
    Variant,
    Years,
    choose_settings,
    follow,
)

MIN_DEFLATED_SHARPE = 0.95
LOCKED_CRITERION = "5 no loss in 2024-2026"


class Status(Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    LOCKED = "LOCKED"  # not tested yet, so not passed


@dataclass(frozen=True)
class Criterion:
    name: str
    status: Status
    detail: str


@dataclass(frozen=True)
class Performance:
    yearly_return: float
    sharpe: float
    max_drawdown: float


@dataclass(frozen=True)
class VariantReport:
    name: str
    run: Run
    performance: Performance
    chosen: dict[int, dict[str, float]]  # test year -> the settings from the grid
    criteria: list[Criterion]

    @property
    def passed(self) -> bool:
        return all(criterion.status is Status.PASS for criterion in self.criteria)


@dataclass(frozen=True)
class ResearchReport:
    data_id: str
    years: Years
    trials: int
    benchmarks: dict[str, Performance]
    variants: list[VariantReport]


def research(runner: Runner, variants: Sequence[Variant[Any]]) -> ResearchReport:
    """Run every combination first: the Deflated Sharpe of each variant depends on all of them."""
    chosen = {
        variant.name: choose_settings(runner, variant, runner.years.test) for variant in variants
    }
    trial_sharpes = logged_sharpes(runner)
    trials = runner.log.count_combinations(runner.market.data_kind)
    held = {INDEX_1X, *(variant.instrument for variant in variants)}
    benchmarks = {name: _performance(runner, _hold(runner, name)) for name in sorted(held)}
    reports = [
        _variant_report(runner, variant, chosen[variant.name], benchmarks, trial_sharpes, trials)
        for variant in variants
    ]
    return ResearchReport(runner.market.data_id, runner.years, trials, benchmarks, reports)


def logged_sharpes(runner: Runner) -> list[float]:
    """Daily Sharpe ratio in the test years of every combination in the log, whoever ran it.

    Each counts once, with its newest successful run at normal costs. Runs with doubled costs are
    the same trial again. A combination that never succeeded has no Sharpe ratio, but still counts
    in the number of trials.
    """
    first, last = date(runner.years.first_test, 1, 1), date(runner.years.last, 12, 31)
    newest = {
        (trial.strategy, trial.strategy_settings): trial.id
        for trial in runner.log.trials()
        if trial.data_kind is runner.market.data_kind
        and trial.status == "ok"
        and trial.first_day <= first
        and trial.last_day >= last
        and _costs(json.loads(trial.environment)["system"])
        == _costs(msgspec.to_builtins(runner.system))
    }
    return [
        sharpe(_excess(runner, [x for x in runner.log.returns(number) if first <= x[0] <= last]))
        for number in newest.values()
    ]


def _costs(system: Mapping[str, Any]) -> list[float]:
    names = ("commission_rate", "commission_min_eur", "exchange_fee_eur", "slippage_rate")
    return [system[name] for name in names]


def _variant_report(
    runner: Runner,
    variant: Variant[Any],
    chosen: dict[int, Any],
    benchmarks: dict[str, Performance],
    trial_sharpes: Sequence[float],
    trials: int,
) -> VariantReport:
    run = follow(runner, variant, chosen)
    performance = _performance(runner, run.returns)
    deflated = deflated_sharpe(_excess(runner, run.returns), trial_sharpes, trials)
    doubled = _growth(follow(runner, variant, chosen, _doubled_costs(runner.system)))
    moved = {
        f"{name} one step {'up' if step > 0 else 'down'}": _growth(
            follow(
                runner,
                variant,
                {year: variant.neighbour(s, name, step) for year, s in chosen.items()},
            )
        )
        for name in variant.grid
        for step in (-1, 1)
    }
    worst = min(moved, key=lambda name: moved[name])
    return VariantReport(
        name=variant.name,
        run=run,
        performance=performance,
        chosen={
            year: {name: getattr(settings, name) for name in variant.grid}
            for year, settings in chosen.items()
        },
        criteria=[
            beats_holding(
                performance, {name: benchmarks[name] for name in {variant.instrument, INDEX_1X}}
            ),
            _criterion("2 profitable with doubled costs", doubled > 1, f"total {doubled - 1:+.1%}"),
            _criterion(
                "3 Deflated Sharpe above 0.95",
                deflated > MIN_DEFLATED_SHARPE,
                f"{deflated:.3f} with {trials} trials",
            ),
            _criterion(
                "4 profitable with each setting moved",
                moved[worst] > 1,
                f"worst: {worst}, total {moved[worst] - 1:+.1%}",
            ),
            Criterion(LOCKED_CRITERION, Status.LOCKED, "not opened yet"),
        ],
    )


def beats_holding(own: Performance, benchmarks: dict[str, Performance]) -> Criterion:
    """Better on both measures than every benchmark."""
    failures = []
    for name, other in sorted(benchmarks.items()):
        if own.sharpe <= other.sharpe:
            failures.append(f"Sharpe not above holding {name}")
        if own.max_drawdown >= other.max_drawdown:
            failures.append(f"drawdown not below holding {name}")
    return _criterion(
        "1 better than holding", not failures, "; ".join(failures) or "on both measures"
    )


def format_report(report: ResearchReport) -> str:
    years = f"{report.years.first_test}-{report.years.last}"
    lines = [
        f"Research report, test years {years}, after costs, in EUR",
        f"Data: {report.data_id}",
        f"Combinations tried so far: {report.trials}",
        "",
        f"{'':28} {'Return/yr':>10} {'Sharpe':>8} {'Max DD':>8} {'Orders':>7} {'Unfilled':>9}",
    ]
    lines += [f"{'hold ' + name:28} {_row(p)}" for name, p in report.benchmarks.items()]
    lines += [
        f"{v.name:28} {_row(v.performance)} {v.run.orders:>7} {v.run.unfilled_entries:>9}"
        for v in report.variants
    ]
    for variant in report.variants:
        lines += ["", f"{variant.name}: {'PASSED' if variant.passed else 'NOT PASSED'}"]
        lines += [f"  {c.status.value:6} {c.name}: {c.detail}" for c in variant.criteria]
        lines.append("  Settings chosen for each test year:")
        previous = None
        for year, settings in variant.chosen.items():
            if settings != previous:
                values = ", ".join(f"{name} {value}" for name, value in settings.items())
                lines.append(f"    from {year}: {values}")
            previous = settings
    lines += [
        "",
        "Sharpe is measured above the euro overnight rate. Uninvested cash earns nothing.",
        "After the drawdown limit is hit, the account stays in cash until the end of the year.",
    ]
    return "\n".join(lines)


def _row(performance: Performance) -> str:
    p = performance
    return f"{p.yearly_return:>+10.2%} {p.sharpe:>8.2f} {p.max_drawdown:>8.1%}"


def _criterion(name: str, passed: bool, detail: str) -> Criterion:
    return Criterion(name, Status.PASS if passed else Status.FAIL, detail)


def _hold(runner: Runner, name: str) -> DatedReturns:
    first, last = date(runner.years.first_test, 1, 1), date(runner.years.last, 12, 31)
    prices = [p for p in runner.market.instruments[name].prices if first <= p.day <= last]
    return buy_and_hold(prices, runner.account, runner.system)


def _performance(runner: Runner, returns: DatedReturns) -> Performance:
    values = [value for _, value in returns]
    return Performance(
        yearly_return=growth(values) ** (1 / len(runner.years.test)) - 1,
        sharpe=yearly_sharpe(_excess(runner, returns)),
        max_drawdown=max_drawdown(values),
    )


def _excess(runner: Runner, returns: DatedReturns) -> list[float]:
    return excess_returns(returns, runner.market.overnight_percent)


def _growth(run: Run) -> float:
    return growth([value for _, value in run.returns])


def _doubled_costs(system: SystemSettings) -> SystemSettings:
    return msgspec.structs.replace(
        system,
        commission_rate=system.commission_rate * 2,
        commission_min_eur=system.commission_min_eur * 2,
        exchange_fee_eur=system.exchange_fee_eur * 2,
        slippage_rate=system.slippage_rate * 2,
    )
