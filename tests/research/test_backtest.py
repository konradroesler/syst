from decimal import Decimal
from pathlib import Path

import pytest

from trading.research.backtest import main, max_drawdown

CONFIG = str(Path(__file__).parents[2] / "config")


def test_example_backtest_runs_and_is_reproducible(capsys: pytest.CaptureFixture[str]) -> None:
    main(["example", "--config", CONFIG])
    first = capsys.readouterr().out
    main(["example", "--config", CONFIG])
    assert capsys.readouterr().out == first
    assert "Backtest: example" in first
    assert "synthetic" in first


def test_unknown_strategy_is_refused() -> None:
    with pytest.raises(SystemExit):
        main(["missing", "--config", CONFIG])


def test_max_drawdown_is_measured_from_the_highest_earlier_value() -> None:
    values = [Decimal(v) for v in (100, 80, 120, 90, 110)]
    assert max_drawdown(values) == Decimal("0.25")
    assert max_drawdown([Decimal(1), Decimal(2)]) == 0
