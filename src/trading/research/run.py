"""The outcome of a backtest in the form that is logged and compared."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from trading.execution.simulated import BacktestResult


@dataclass(frozen=True)
class Run:
    returns: list[tuple[date, float]]
    start_equity_eur: Decimal
    end_equity_eur: Decimal
    orders: int
    unfilled_entries: int
    costs_eur: Decimal


def run_from_backtest(result: BacktestResult, *, closing_cost_eur: Decimal = Decimal(0)) -> Run:
    """Daily returns, the first one against the starting equity.

    `closing_cost_eur` is charged on the last day, for selling what is still held.
    """
    if not result.equity_curve:
        raise ValueError("the backtest has no days")
    equity = [point.equity_eur for point in result.equity_curve]
    equity[-1] -= closing_cost_eur
    days = [point.time.date() for point in result.equity_curve]
    before = [result.start_equity_eur, *equity[:-1]]
    return Run(
        returns=[
            (day, float(new / old - 1)) for day, old, new in zip(days, before, equity, strict=True)
        ],
        start_equity_eur=result.start_equity_eur,
        end_equity_eur=equity[-1],
        orders=len(result.fills),
        unfilled_entries=result.unfilled_entries,
        costs_eur=sum((fill.cost_eur for fill in result.fills), closing_cost_eur),
    )


def chain(runs: Sequence[Run]) -> Run:
    """Join runs that each started with the same equity, as if gains had been reinvested."""
    total = math.prod(run.end_equity_eur / run.start_equity_eur for run in runs)
    return Run(
        returns=[item for run in runs for item in run.returns],
        start_equity_eur=runs[0].start_equity_eur,
        end_equity_eur=runs[0].start_equity_eur * total,
        orders=sum(run.orders for run in runs),
        unfilled_entries=sum(run.unfilled_entries for run in runs),
        costs_eur=sum((run.costs_eur for run in runs), Decimal(0)),
    )
