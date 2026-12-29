"""Command line for a research run. The strategies come from the caller."""

import argparse
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from nautilus_trader.common.component import LiveClock

from trading.config.settings import AccountSettings, SystemSettings, load
from trading.data.research import ResearchData
from trading.data.review import Review
from trading.data.store import Store
from trading.research.code_version import code_version
from trading.research.market import invented_market, real_market
from trading.research.report import format_report, research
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
        "--invented",
        action="store_true",
        help="rehearse on invented prices, with a separate trial log",
    )
    args = parser.parse_args(argv)
    config: Path = args.config
    system = load(config / "system.toml", SystemSettings)
    clock = LiveClock().utc_now
    if args.invented:
        market, name = invented_market(_INVENTED_SEED), "rehearsal"
    else:
        review = load(config / "data_review.toml", Review)
        market, name = real_market(ResearchData.latest(Store(args.data), review, system)), "trials"
    runner = Runner(
        market=market,
        account=load(config / "account.toml", AccountSettings),
        system=system,
        log=TrialLog(args.data / f"{name}.sqlite", clock=clock),
        code=code_version(repositories),
    )
    text = format_report(research(runner, variants()))
    print(text)
    args.reports.mkdir(parents=True, exist_ok=True)
    kind = "rehearsal" if args.invented else "report"
    path = args.reports / f"{clock():%Y%m%dT%H%M%S}-{kind}.txt"
    with path.open("x", encoding="utf-8") as file:
        file.write(text + "\n")
    print(f"\nSaved to {path}")
