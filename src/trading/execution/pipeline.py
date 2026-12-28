"""Connects the pipeline stages to NautilusTrader's event engine."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from nautilus_trader.model.currencies import EUR
from nautilus_trader.model.data import Bar, BarType, TradeTick
from nautilus_trader.model.enums import OrderSide
from nautilus_trader.model.events import OrderDenied, OrderRejected
from nautilus_trader.model.objects import Quantity
from nautilus_trader.trading.strategy import Strategy as NautilusStrategy

from trading.approval.base import Answer, Approver, ProposedOrder
from trading.risk.check import RiskLimits, check_targets
from trading.sizing.whole_shares import whole_share_targets
from trading.strategy.base import Strategy


@dataclass(frozen=True)
class EquityPoint:
    time: datetime
    equity_eur: Decimal


class Pipeline(NautilusStrategy):
    """Runs strategy, sizing, risk check and approval once a day, then sends the order.

    The day's first trade triggers the run. Decisions use completed days only: the opening
    price fills the order but is not passed to any stage. One instrument for now.
    """

    def __init__(
        self,
        *,
        strategy: Strategy,
        approver: Approver,
        limits: RiskLimits,
        bar_type: BarType,
        leverage: Mapping[str, Decimal],
    ) -> None:
        super().__init__()
        self._strategy = strategy
        self._approver = approver
        self._limits = limits
        self._bar_type = bar_type
        self._instrument_id = bar_type.instrument_id
        self._leverage = leverage
        self._closes: list[Decimal] = []
        self.equity_curve: list[EquityPoint] = []

    def on_start(self) -> None:
        self.subscribe_bars(self._bar_type)
        self.subscribe_trade_ticks(self._instrument_id)

    def on_bar(self, bar: Bar) -> None:
        self._closes.append(bar.close.as_decimal())
        self.equity_curve.append(EquityPoint(self.clock.utc_now(), self._equity()))

    def on_trade_tick(self, tick: TradeTick) -> None:
        if self._closes:
            self._run_day()

    def _run_day(self) -> None:
        name = str(self._instrument_id)
        prices = {name: self._closes[-1]}
        held = {name: self._shares()}
        equity = self._equity()

        decision = self._strategy.decide({name: [float(c) for c in self._closes]}, held)
        targets = whole_share_targets(decision.weights, prices, equity)
        checked = check_targets(
            targets=targets,
            current=held,
            prices=prices,
            leverage=self._leverage,
            equity=equity,
            limits=self._limits,
        )
        for instrument, result in checked.items():
            quantity = result.shares - held[instrument]
            if quantity == 0:
                continue
            order = ProposedOrder(instrument, quantity, f"{decision.reason}; risk: {result.rule}")
            if self._approver.ask(order) is Answer.APPROVED:
                self._send(order)

    def _send(self, order: ProposedOrder) -> None:
        self.submit_order(
            self.order_factory.market(
                instrument_id=self._instrument_id,
                order_side=OrderSide.BUY if order.quantity > 0 else OrderSide.SELL,
                quantity=Quantity.from_int(abs(order.quantity)),
            )
        )

    def _shares(self) -> int:
        return int(self.portfolio.net_position(self._instrument_id))

    def _equity(self) -> Decimal:
        account = self.portfolio.account(self._instrument_id.venue)
        cash: Decimal = account.balance_total(EUR).as_decimal()
        return cash + self._shares() * self._closes[-1]

    # An order that does not go through means our own checks missed something. Stop the run.
    def on_order_denied(self, event: OrderDenied) -> None:
        raise RuntimeError(f"order denied: {event.reason}")

    def on_order_rejected(self, event: OrderRejected) -> None:
        raise RuntimeError(f"order rejected: {event.reason}")
