"""Connects the pipeline stages to NautilusTrader's event engine."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from nautilus_trader.model.currencies import EUR
from nautilus_trader.model.data import Bar, BarType, TradeTick
from nautilus_trader.model.enums import OrderSide, TimeInForce
from nautilus_trader.model.events import OrderDenied, OrderRejected
from nautilus_trader.model.instruments import Instrument
from nautilus_trader.model.objects import Price, Quantity
from nautilus_trader.trading.strategy import Strategy as NautilusStrategy

from trading.approval.base import Answer, Approver, ProposedOrder
from trading.execution.decision import DayDecision, Rules, decide_day
from trading.risk.losses import AccountValue, measure_losses, restrictions


@dataclass(frozen=True)
class EquityPoint:
    time: datetime
    equity_eur: Decimal


class Pipeline(NautilusStrategy):
    """Runs strategy, sizing, risk check and approval once a day, then sends the order.

    The day's first trade of the traded instrument triggers the run. Decisions use completed
    days only: the opening price fills the order but is not passed to any stage. Other series
    are signals: the strategy sees their closes, but they cannot be traded.
    """

    def __init__(
        self,
        *,
        rules: Rules,
        approver: Approver,
        instrument: Instrument,
        bar_types: Mapping[str, BarType],
        history: Mapping[str, Sequence[float]],
        start_equity: Decimal,
    ) -> None:
        """`bar_types` has one entry per series, `history` the closes before the first bar."""
        super().__init__()
        self._rules = rules
        self._approver = approver
        self._instrument = instrument
        self._names = {bar_type: name for name, bar_type in bar_types.items()}
        self._closes = {name: list(history[name]) for name in bar_types}
        self._values = [AccountValue(start_equity)]
        self._drawdown_hit = False
        self.equity_curve: list[EquityPoint] = []

    def on_start(self) -> None:
        for bar_type in self._names:
            self.subscribe_bars(bar_type)
        self.subscribe_trade_ticks(self._instrument.id)

    def on_bar(self, bar: Bar) -> None:
        name = self._names[bar.bar_type]
        self._closes[name].append(float(bar.close))
        if name == self._rules.traded:
            equity = self._cash() + self._shares() * Decimal(str(self._closes[name][-1]))
            self.equity_curve.append(EquityPoint(self.clock.utc_now(), equity))
            self._values.append(AccountValue(equity))

    def on_trade_tick(self, tick: TradeTick) -> None:
        if all(self._closes.values()):
            self._run_day()

    def _run_day(self) -> None:
        restricted = restrictions(
            measure_losses(self._values),
            self._rules.limits,
            drawdown_already_hit=self._drawdown_hit,
        )
        # Nobody can reset it in a backtest, so it stays until the end of the run.
        self._drawdown_hit = restricted.exit_all
        decision = decide_day(
            self._rules, self._closes, held=self._shares(), cash=self._cash(), restricted=restricted
        )
        if decision.quantity == 0:
            return
        order = ProposedOrder(
            self._rules.traded, decision.quantity, f"{decision.reason}; risk: {decision.rule}"
        )
        if self._approver.ask(order) is Answer.APPROVED:
            self._send(decision)

    def _send(self, decision: DayDecision) -> None:
        """Long entries are limit orders, filled at the open or cancelled. The rest must go out.

        An exit is a limit order too in live trading, but turns into a market order when it is
        not filled, so with daily prices both end at the opening price.
        """
        side = OrderSide.BUY if decision.quantity > 0 else OrderSide.SELL
        quantity = Quantity.from_int(abs(decision.quantity))
        if decision.is_entry and side == OrderSide.BUY:
            order = self.order_factory.limit(
                instrument_id=self._instrument.id,
                order_side=side,
                quantity=quantity,
                price=Price(decision.limit_price, self._instrument.price_precision),
                time_in_force=TimeInForce.IOC,
            )
        else:
            order = self.order_factory.market(
                instrument_id=self._instrument.id, order_side=side, quantity=quantity
            )
        self.submit_order(order)

    def _shares(self) -> int:
        return int(self.portfolio.net_position(self._instrument.id))

    def _cash(self) -> Decimal:
        account = self.portfolio.account(self._instrument.id.venue)
        cash: Decimal = account.balance_total(EUR).as_decimal()
        return cash

    # An order that does not go through means our own checks missed something. Stop the run.
    def on_order_denied(self, event: OrderDenied) -> None:
        raise RuntimeError(f"order denied: {event.reason}")

    def on_order_rejected(self, event: OrderRejected) -> None:
        raise RuntimeError(f"order rejected: {event.reason}")
