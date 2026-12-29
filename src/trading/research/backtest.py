"""Command line: run one strategy on example data, log it and print a short report."""

import argparse
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

from nautilus_trader.common.component import LiveClock

from trading.config.settings import AccountSettings, ExampleStrategySettings, SystemSettings, load
from trading.data.synthetic import random_walk
from trading.execution.simulated import BacktestResult, run_backtest
from trading.research.code_version import code_version
from trading.research.run import Run, run_from_backtest
from trading.research.trials import DataKind, Trial, TrialLog
from trading.strategy.example import ExampleStrategy

EXAMPLE_SEED = 1
EXAMPLE_DAYS = 500


def max_drawdown(equity: Sequence[Decimal]) -> Decimal:
    """Largest fall from an earlier peak, as a positive fraction of that peak."""
    peak, worst = equity[0], Decimal(0)
    for value in equity:
        peak = max(peak, value)
        worst = max(worst, 1 - value / peak)
    return worst


def format_report(name: str, result: BacktestResult) -> str:
    equity = [result.start_equity_eur, *(point.equity_eur for point in result.equity_curve)]
    first, last = result.equity_curve[0].time, result.equity_curve[-1].time
    costs = sum((fill.cost_eur for fill in result.fills), Decimal(0))
    return "\n".join(
        [
            f"Backtest: {name}",
            "Data:         synthetic random walk, says nothing about real performance",
            f"Period:       {first:%Y-%m-%d} to {last:%Y-%m-%d} ({len(result.equity_curve)} days)",
            f"Equity:       EUR {equity[0]:.2f} -> EUR {equity[-1]:.2f}",
            f"Return:       {equity[-1] / equity[0] - 1:+.2%}",
            f"Max drawdown: {max_drawdown(equity):.2%}",
            f"Orders:       {len(result.fills)}",
            f"Costs:        EUR {costs:.2f} (commission, exchange fee, slippage)",
        ]
    )


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="just backtest", description=__doc__)
    parser.add_argument("strategy", choices=["example"])
    parser.add_argument("--config", type=Path, default=Path("config"), help="settings directory")
    parser.add_argument("--trials", type=Path, default=Path("data/trials.sqlite"))
    args = parser.parse_args(argv)

    config: Path = args.config
    settings = load(config / "strategies" / "example.toml", ExampleStrategySettings)
    account = load(config / "account.toml", AccountSettings)
    system = load(config / "system.toml", SystemSettings)
    prices = random_walk(seed=EXAMPLE_SEED, days=EXAMPLE_DAYS)
    trial = Trial(
        strategy=args.strategy,
        strategy_settings=settings,
        environment={"account": account, "system": system},
        data_kind=DataKind.SYNTHETIC,
        data_id=f"random_walk(seed={EXAMPLE_SEED}, days={EXAMPLE_DAYS})",
        first_day=prices[0].day,
        last_day=prices[-1].day,
        code=code_version({"syst": Path(__file__).parents[3]}),
    )
    results: list[BacktestResult] = []

    def backtest() -> Run:
        results.append(
            run_backtest(
                strategy=ExampleStrategy(settings),
                prices=prices,
                account=account,
                system=system,
                sizing=settings.sizing_rules(),
            )
        )
        return run_from_backtest(results[0])

    TrialLog(args.trials, clock=LiveClock().utc_now).run(trial, backtest)
    print(format_report(args.strategy, results[0]))


if __name__ == "__main__":
    main()
