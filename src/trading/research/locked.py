"""The one-time test on the locked years 2024-2026, criterion 5 of SPEC.md."""

from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Any

from trading.config.settings import SystemSettings
from trading.data.checks import expected_days
from trading.data.research import LAST_LOCKED_DAY, LAST_OPEN_DAY, ResearchData
from trading.data.series import ETF_2X, SERIES
from trading.research.market import Market
from trading.research.metrics import growth
from trading.research.report import LOCKED_CRITERION, Criterion, ResearchReport, Status
from trading.research.run import chain
from trading.research.walk_forward import Runner, Variant, Years, choose_settings

LOCKED_YEARS = Years(
    first=LAST_OPEN_DAY.year + 1, first_test=LAST_OPEN_DAY.year + 1, last=LAST_LOCKED_DAY.year
)


def check_ready(
    data: ResearchData, system: SystemSettings, variants: Sequence[Variant[Any]], name: str
) -> None:
    """Refuse early if a step is missing. Reads no locked price."""
    if not system.research_unlocked:
        raise ValueError("set research_unlocked = true in system.toml and commit it first")
    _find(variants, name)
    needed = expected_days(SERIES[ETF_2X], LAST_LOCKED_DAY)[-1]
    last = data.last_day(ETF_2X)
    if last is None or last < needed:
        raise ValueError(
            f"prices end on {last}, but {needed} is needed: just download --include-locked"
        )


def open_locked_years(
    runner: Runner,
    variants: Sequence[Variant[Any]],
    report: ResearchReport,
    name: str,
    load_market: Callable[[], Market],
) -> ResearchReport:
    """Test one variant on the locked years and fill in its criterion 5.

    Its settings are those with the best Sharpe ratio on all open years. They stay the same for
    all locked years, so only this one combination ever sees them.
    """
    variant = _find(variants, name)
    (own,) = [entry for entry in report.variants if entry.name == name]
    failed = [
        criterion.name
        for criterion in own.criteria
        if criterion.name != LOCKED_CRITERION and criterion.status is not Status.PASS
    ]
    if failed:
        raise ValueError(f"{name} already failed, so the years stay locked: {'; '.join(failed)}")

    first = LOCKED_YEARS.first
    settings = choose_settings(runner, variant, [first])[first]
    # Written before any locked price is loaded: from here on the opening is used up.
    runner.log.open_locked_years(name, settings)
    locked = Runner(
        market=load_market(),
        account=runner.account,
        system=runner.system,
        log=runner.log,
        code=runner.code,
        years=LOCKED_YEARS,
    )
    run = chain(list(locked.run(variant, settings).values()))
    total = growth([value for _, value in run.returns])
    values = ", ".join(f"{field} {getattr(settings, field)}" for field in variant.grid)
    result = Criterion(
        LOCKED_CRITERION,
        Status.PASS if total >= 1 else Status.FAIL,
        f"total {total - 1:+.1%} with {values}",
    )
    updated = replace(
        own, criteria=[result if c.name == LOCKED_CRITERION else c for c in own.criteria]
    )
    return replace(
        report, variants=[updated if entry is own else entry for entry in report.variants]
    )


def _find(variants: Sequence[Variant[Any]], name: str) -> Variant[Any]:
    for variant in variants:
        if variant.name == name:
            return variant
    raise ValueError(f"no variant {name!r}, there are: {[v.name for v in variants]}")
