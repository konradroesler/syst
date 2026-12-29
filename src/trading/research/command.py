"""Command line for a research run. The strategies come from the caller."""

import argparse
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from nautilus_trader.common.component import LiveClock

from trading.config.settings import AccountSettings, SystemSettings, load
from trading.data.research import LAST_LOCKED_DAY, ResearchData
from trading.data.review import Review
from trading.data.store import Store
from trading.research.code_version import code_version
from trading.research.locked import check_ready, open_locked_years
from trading.research.market import invented_market, real_market
from trading.research.report import ResearchReport, format_report, research
from trading.research.trial_export import export_trials
from trading.research.trials import TrialLog
from trading.research.walk_forward import Runner, Variant

_INVENTED_SEED = 1


def research_command(
    variants: Callable[[], Sequence[Variant[Any]]],
    repositories: Mapping[str, Path],
    argv: Sequence[str] | None = None,
) -> None:
    """Run all variants, print the report and save it. `repositories` hold all code involved."""
    parser = argparse.ArgumentParser(description=research_command.__doc__)
    parser.add_argument("--config", type=Path, required=True, help="account and system settings")
    parser.add_argument("--data", type=Path, required=True, help="data directory")
    parser.add_argument("--reports", type=Path, required=True, help="where to save the report")
    parser.add_argument(
        "--trial-export",
        type=Path,
        help="folder in the private repository for a copy of every logged trial",
    )
    parser.add_argument(
        "--invented",
        action="store_true",
        help="rehearse on invented prices, with a separate trial log",
    )
    parser.add_argument(
        "--open-locked",
        metavar="VARIANT",
        help="also test this variant on 2024-2026; possible for one variant, once",
    )
    args = parser.parse_args(argv)
    if args.open_locked and args.invented:
        parser.error("--open-locked is only for the real run")
    config: Path = args.config
    system = load(config / "system.toml", SystemSettings)
    clock = LiveClock().utc_now
    data = None
    if args.invented:
        market, name = invented_market(_INVENTED_SEED), "rehearsal"
    else:
        review = load(config / "data_review.toml", Review)
        data = ResearchData.latest(Store(args.data), review, system)
        market, name = real_market(data), "trials"
    runner = Runner(
        market=market,
        account=load(config / "account.toml", AccountSettings),
        system=system,
        log=TrialLog(args.data / f"{name}.sqlite", clock=clock),
        code=code_version(repositories),
    )
    if args.trial_export and not args.invented:
        # Before the run, this notices a trial log that was lost or replaced.
        export_trials(runner.log, args.trial_export)
    try:
        report = _run(runner, variants(), data, system, args.open_locked)
    finally:
        if args.trial_export and not args.invented:
            export_trials(runner.log, args.trial_export)  # a failed run counts too
    text = format_report(report)
    print(text)
    args.reports.mkdir(parents=True, exist_ok=True)
    kind = "rehearsal" if args.invented else "report"
    path = args.reports / f"{clock():%Y%m%dT%H%M%S}-{kind}.txt"
    with path.open("x", encoding="utf-8") as file:
        file.write(text + "\n")
    print(f"\nSaved to {path}")


def _run(
    runner: Runner,
    tried: Sequence[Variant[Any]],
    data: ResearchData | None,
    system: SystemSettings,
    to_open: str | None,
) -> ResearchReport:
    if data and to_open:
        # Before the long run, so that a missing step is reported at once.
        check_ready(data, system, tried, to_open)
    report = research(runner, tried)
    if data and to_open:
        report = open_locked_years(
            runner, tried, report, to_open, lambda: real_market(data, until=LAST_LOCKED_DAY)
        )
    return report
