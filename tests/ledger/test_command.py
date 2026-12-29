import csv
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from trading.execution.broker import Fill, Order
from trading.ledger.command import main
from trading.ledger.events import DrawdownHit, OrderIntended
from trading.ledger.ledger import Ledger

NOW = datetime(2020, 1, 2, 8, 5, tzinfo=UTC)


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "ledger.sqlite"


def run(path: Path, *args: str) -> None:
    main(["--ledger", str(path), *args])


def test_deposits_and_withdrawals(path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(path, "deposit", "1000", "--note", "start")
    run(path, "withdraw", "250.50")
    assert Ledger(path, lambda: NOW).state().deposits == Decimal("749.50")
    assert "749.50 EUR" in capsys.readouterr().out


@pytest.mark.parametrize("bad", ["-5", "0", "nan", "1.234", "1,000"])
def test_bad_amounts_are_refused(path: Path, bad: str) -> None:
    with pytest.raises(SystemExit):
        run(path, "deposit", bad)
    assert not path.exists()


def test_drawdown_reset_needs_a_reason_and_a_finished_exit(path: Path) -> None:
    run(path, "deposit", "1000")
    with pytest.raises(SystemExit):
        run(path, "reset-drawdown")
    ledger = Ledger(path, lambda: NOW)
    ledger.append(OrderIntended(Order("a", "ETF", 1, None, NOW), "a"))
    ledger.record_fill(Fill("f", "a", "ETF", 1, Decimal(5), Decimal(1)))
    ledger.append(DrawdownHit(NOW.date()))
    with pytest.raises(SystemExit):
        run(path, "reset-drawdown")
    ledger.append(OrderIntended(Order("b", "ETF", -1, None, NOW), "b"))
    ledger.record_fill(Fill("g", "b", "ETF", -1, Decimal(5), Decimal(1)))
    run(path, "reset-drawdown")
    assert not Ledger(path, lambda: NOW).state().drawdown_hit


def test_trades_are_exported_in_eur(path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ledger = Ledger(path, lambda: NOW)
    ledger.append(OrderIntended(Order("a", "ETF", 10, None, NOW), "a"))
    ledger.record_fill(Fill("f1", "a", "ETF", 10, Decimal("50.10"), Decimal("1.96")))
    ledger.append(OrderIntended(Order("b", "ETF", -10, None, NOW), "b"))
    ledger.record_fill(Fill("f2", "b", "ETF", -10, Decimal(51), Decimal("1.97")))
    run(path, "trades")
    buy, sell = csv.DictReader(capsys.readouterr().out.splitlines())
    assert buy["recorded_at_berlin"] == "2020-01-02T09:05:00+01:00"
    assert (buy["side"], buy["value_eur"], buy["cash_change_eur"]) == ("buy", "501.00", "-502.96")
    assert (sell["side"], sell["cash_change_eur"]) == ("sell", "508.03")
    assert (buy["position_after"], sell["position_after"]) == ("10", "0")
