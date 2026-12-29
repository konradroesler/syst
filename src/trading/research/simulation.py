"""Command line: is the simulated 2x ETF close enough to the real one to be used?

The spread is fitted on 2010-2016 and tested on 2017-2023. The periods and the limit come from
SPEC.md and are not settings, so that they cannot be tuned until the test passes.
"""

import argparse
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from trading.config.settings import SystemSettings, load
from trading.data.leverage import (
    AMUNDI_USA_2X,
    LeveragedEtf,
    euro_overnight,
    simulate,
    to_eur,
    yearly_return,
)
from trading.data.research import ResearchData
from trading.data.review import Review
from trading.data.series import (
    EONIA,
    ESTR,
    ETF_2X,
    EURUSD,
    SP500_TOTAL_RETURN,
    Observation,
)
from trading.data.store import Store

FIT_END = date(2016, 12, 31)
TEST_END = date(2023, 12, 31)
MAX_YEARLY_GAP = 0.01


@dataclass(frozen=True)
class Inputs:
    index_eur: Sequence[Observation]  # total return
    overnight_percent: Sequence[Observation]
    real: Sequence[Observation]  # the ETF, EUR


@dataclass(frozen=True)
class Period:
    label: str
    simulated: float
    real: float

    @property
    def gap(self) -> float:
        return self.simulated - self.real


@dataclass(frozen=True)
class SimulationReport:
    spread: float
    fit: Period
    test: Period
    years: list[Period]

    @property
    def passed(self) -> bool:
        return abs(self.test.gap) <= MAX_YEARLY_GAP


def load_inputs(series: Callable[[str], Sequence[Observation]]) -> Inputs:
    """Build the inputs from the stored series, given a function that returns one by name."""
    return Inputs(
        index_eur=to_eur(series(SP500_TOTAL_RETURN), series(EURUSD)),
        overnight_percent=euro_overnight(series(EONIA), series(ESTR)),
        real=series(ETF_2X),
    )


def fit_spread(inputs: Inputs, etf: LeveragedEtf, start: date, end: date) -> float:
    """The spread that makes the annualised returns equal. More spread always means less return."""
    target = yearly_return(inputs.real, start, end)
    low, high = -0.2, 0.2
    for _ in range(40):
        middle = (low + high) / 2
        simulated = simulate(inputs.index_eur, inputs.overnight_percent, middle, etf)
        if yearly_return(simulated, start, end) > target:
            low = middle
        else:
            high = middle
    if min(middle + 0.2, 0.2 - middle) < 1e-6:
        raise ValueError("no spread between -20% and +20% matches the real ETF")
    return middle


def evaluate(inputs: Inputs, etf: LeveragedEtf) -> SimulationReport:
    start = inputs.real[0].day
    spread = fit_spread(inputs, etf, start, FIT_END)
    simulated = simulate(inputs.index_eur, inputs.overnight_percent, spread, etf)

    def period(label: str, first: date, last: date) -> Period:
        return Period(
            label,
            yearly_return(simulated, first, last),
            yearly_return(inputs.real, first, last),
        )

    return SimulationReport(
        spread=spread,
        fit=period(f"fit {start} to {FIT_END}", start, FIT_END),
        test=period(f"test {FIT_END} to {TEST_END}", FIT_END, TEST_END),
        years=[
            period(str(year), date(year - 1, 12, 31), date(year, 12, 31))
            for year in range(start.year + 1, TEST_END.year + 1)
        ],
    )


def format_report(report: SimulationReport, snapshot_id: str) -> str:
    lines = [
        "Simulated 2x ETF against the real one (18MF), yearly returns in EUR",
        f"Snapshot: {snapshot_id}",
        f"Fitted spread: {report.spread:.2%} a year",
        "",
        f"{'Period':32} {'Simulated':>10} {'Real':>10} {'Gap':>8}",
    ]
    lines += [
        f"{p.label:32} {p.simulated:>+10.2%} {p.real:>+10.2%} {p.gap:>+8.2%}"
        for p in (*report.years, report.fit, report.test)
    ]
    verdict = "PASS" if report.passed else "FAIL"
    lines += [
        "",
        f"{verdict}: test gap {report.test.gap:+.2%} a year, limit {MAX_YEARLY_GAP:.0%}",
        "The gap includes S&P 500 against MSCI USA. No free MSCI USA index to split it off.",
    ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="just check-simulation", description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config"), help="settings directory")
    parser.add_argument("--data", type=Path, default=Path("data"), help="data directory")
    args = parser.parse_args(argv)
    data = ResearchData.latest(
        Store(args.data),
        load(args.config / "data_review.toml", Review),
        load(args.config / "system.toml", SystemSettings),
    )
    report = evaluate(load_inputs(data.series), AMUNDI_USA_2X)
    print(format_report(report, data.snapshot_id))
    if not report.passed:
        sys.exit(1)


if __name__ == "__main__":
    main()
