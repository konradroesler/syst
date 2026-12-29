"""Every trade in EUR as CSV. A working aid for the tax return, not a finished report."""

import csv
from typing import TextIO

from trading.approval.rules import BERLIN
from trading.ledger.state import LedgerState

COLUMNS = [
    "recorded_at_berlin",
    "instrument",
    "side",
    "quantity",
    "price_eur",
    "value_eur",
    "cost_eur",
    "cash_change_eur",
    "position_after",
    "order_id",
    "fill_id",
]


def write_trades(state: LedgerState, file: TextIO) -> int:
    """Write all fills, oldest first. Returns how many."""
    fills = {fill.fill_id: fill for fills in state.fills.values() for fill in fills}
    held: dict[str, int] = {}
    writer = csv.writer(file, lineterminator="\n")
    writer.writerow(COLUMNS)
    for fill_id, time in state.fill_times.items():  # in the order of the ledger
        fill = fills[fill_id]
        held[fill.instrument] = held.get(fill.instrument, 0) + fill.quantity
        value = fill.quantity * fill.price
        writer.writerow(
            [
                time.astimezone(BERLIN).isoformat(timespec="seconds"),
                fill.instrument,
                "buy" if fill.quantity > 0 else "sell",
                abs(fill.quantity),
                fill.price,
                abs(value),
                fill.cost_eur,
                -value - fill.cost_eur,
                held[fill.instrument],
                fill.order_id,
                fill_id,
            ]
        )
    return len(fills)
