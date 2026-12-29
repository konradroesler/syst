from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from trading.execution.pipeline import EquityPoint
from trading.execution.simulated import BacktestResult, Fill
from trading.research.run import Run, chain, run_from_backtest


def backtest(day: int, *equity: int) -> BacktestResult:
    moments = [datetime(2015, 1, day + i, 16, 30, tzinfo=UTC) for i in range(len(equity))]
    return BacktestResult(
        start_equity_eur=Decimal(1000),
        equity_curve=[EquityPoint(m, Decimal(e)) for m, e in zip(moments, equity, strict=True)],
        fills=[Fill(moments[0], 5, Decimal(10), Decimal("1.45"))],
        unfilled_entries=1,
    )


def values(run: Run) -> list[float]:
    return [value for _, value in run.returns]


def test_first_return_is_against_the_starting_equity() -> None:
    run = run_from_backtest(backtest(5, 1100, 550))
    assert [day for day, _ in run.returns] == [date(2015, 1, 5), date(2015, 1, 6)]
    assert values(run) == pytest.approx([0.1, -0.5])
    assert (run.end_equity_eur, run.costs_eur) == (Decimal(550), Decimal("1.45"))


def test_closing_cost_is_charged_on_the_last_day() -> None:
    run = run_from_backtest(backtest(5, 1000, 1000), closing_cost_eur=Decimal(10))
    assert values(run) == pytest.approx([0, -0.01])
    assert (run.end_equity_eur, run.costs_eur) == (Decimal(990), Decimal("11.45"))


def test_chained_years_multiply() -> None:
    first, second = (
        run_from_backtest(backtest(day, equity)) for day, equity in ((5, 1100), (6, 500))
    )
    joined = chain([first, second])
    assert values(joined) == pytest.approx([0.1, -0.5])
    assert joined.end_equity_eur == Decimal(550)
    assert (joined.orders, joined.unfilled_entries) == (2, 2)


def test_empty_backtest_is_an_error() -> None:
    with pytest.raises(ValueError, match="no days"):
        run_from_backtest(BacktestResult(Decimal(1000), [], []))
