from decimal import Decimal
from pathlib import Path

import pytest

from trading.research.backtest import main, max_drawdown
from trading.research.trials import main as trials_main

CONFIG = str(Path(__file__).parents[2] / "config")


def test_example_backtest_is_reproducible_and_logged(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    trials = tmp_path / "trials.sqlite"
    arguments = ["example", "--config", CONFIG, "--trials", str(trials)]
    main(arguments)
    first = capsys.readouterr().out
    main(arguments)
    assert capsys.readouterr().out == first
    assert "Backtest: example" in first
    assert "synthetic" in first
    trials_main(["--trials", str(trials)])
    listing = capsys.readouterr().out
    assert listing.count("synthetic") == 2
    assert "Distinct combinations on real prices: 0" in listing


def test_unknown_strategy_is_refused() -> None:
    with pytest.raises(SystemExit):
        main(["missing", "--config", CONFIG])


def test_max_drawdown_is_measured_from_the_highest_earlier_value() -> None:
    values = [Decimal(v) for v in (100, 80, 120, 90, 110)]
    assert max_drawdown(values) == Decimal("0.25")
    assert max_drawdown([Decimal(1), Decimal(2)]) == 0
