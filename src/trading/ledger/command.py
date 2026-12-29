"""Command line for what only the user records or reads in the ledger."""

import argparse
import sys
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path

from nautilus_trader.common.component import LiveClock

from trading.ledger.events import DrawdownReset, MoneyMoved
from trading.ledger.export import write_trades
from trading.ledger.ledger import Ledger


def amount(text: str) -> Decimal:
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f"not an amount: {text!r}") from None
    if not value.is_finite() or value <= 0 or value != value.quantize(Decimal("0.01")):
        raise argparse.ArgumentTypeError("must be a positive amount in EUR with at most 2 decimals")
    return value


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="just ledger", description=__doc__)
    parser.add_argument("--ledger", type=Path, required=True, help="the ledger file")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("deposit", "record money paid into the broker account"),
        ("withdraw", "record money taken out of the broker account"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("amount_eur", type=amount)
        command.add_argument("--note", default="")
    commands.add_parser("reset-drawdown", help="allow entries again after the drawdown limit")
    commands.add_parser("trades", help="print every trade as CSV")
    commands.add_parser("status", help="print position, cash and whether the system is frozen")
    args = parser.parse_args(argv)

    if args.command != "deposit" and not args.ledger.exists():
        parser.error(f"no ledger at {args.ledger}")
    ledger = Ledger(args.ledger, clock=LiveClock().utc_now)
    state = ledger.state()
    match args.command:
        case "deposit":
            ledger.append(MoneyMoved(args.amount_eur, args.note))
        case "withdraw":
            ledger.append(MoneyMoved(-args.amount_eur, args.note))
        case "reset-drawdown":
            if not state.drawdown_hit:
                parser.error("the drawdown limit is not hit")
            if state.positions:
                parser.error(f"still holding {dict(state.positions)}: the exit must finish first")
            ledger.append(DrawdownReset())
        case "trades":
            write_trades(state, sys.stdout)
            return
    state = ledger.state()
    print(f"Deposits    {state.deposits} EUR")
    print(f"Broker cash {state.broker_cash} EUR")
    print(f"Positions   {dict(state.positions) or 'none'}")
    print(f"Frozen      {state.frozen.reason if state.frozen else 'no'}")
    print(f"Drawdown    {'limit hit, entries blocked' if state.drawdown_hit else 'within limit'}")


if __name__ == "__main__":
    main()
