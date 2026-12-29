"""Connects the pipeline stages to NautilusTrader's event engine."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_DOWN, Decimal

from nautilus_trader.model.currencies import EUR
from nautilus_trader.model.data import Bar, BarType, TradeTick
from nautilus_trader.model.enums import OrderSide, TimeInForce
from nautilus_trader.model.events import OrderDenied, OrderRejected
from nautilus_trader.model.instruments import Instrument
from nautilus_trader.model.objects import Price, Quantity
from nautilus_trader.trading.strategy import Strategy as NautilusStrategy

from trading.approval.base import Answer, Approver, ProposedOrder
from trading.risk.check import RiskLimits, check_targets
from trading.sizing.volatility import scale_weight, yearly_volatility
from trading.sizing.whole_shares import SizingRules, affordable_shares, whole_share_target
from trading.strategy.base import Strategy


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
        strategy: Strategy,
        approver: Approver,
        limits: RiskLimits,
        sizing: SizingRules,
        cost: Callable[[Decimal], Decimal],
        traded: str,
        instrument: Instrument,
        leverage: Decimal,
        bar_types: Mapping[str, BarType],
        history: Mapping[str, Sequence[float]],
    ) -> None:
        """`bar_types` has one entry per series, `history` the closes before the first bar."""
        super().__init__()
        self._strategy = strategy
        self._approver = approver
        self._limits = limits
        self._sizing = sizing
        self._cost = cost
        self._traded = traded
        self._instrument = instrument
        self._leverage = leverage
        self._names = {bar_type: name for name, bar_type in bar_types.items()}
        self._closes = {name: list(history[name]) for name in bar_types}
        self.equity_curve: list[EquityPoint] = []

    def on_start(self) -> None:
        for bar_type in self._names:
            self.subscribe_bars(bar_type)
        self.subscribe_trade_ticks(self._instrument.id)

    def on_bar(self, bar: Bar) -> None:
        name = self._names[bar.bar_type]
        self._closes[name].append(float(bar.close))
        if name == self._traded:
            self.equity_curve.append(EquityPoint(self.clock.utc_now(), self._equity()))

    def on_trade_tick(self, tick: TradeTick) -> None:
        if all(self._closes.values()):
            self._run_day()

    def _run_day(self) -> None:
        name = self._traded
        held = self._shares()
        equity = self._equity()
        close = self._last_close()

        decision = self._strategy.decide(self._closes, {name: held})
        unknown = set(decision.weights) - {name}
        if unknown:
            raise ValueError(f"the strategy wants to hold {unknown}, but only {name} is traded")
        target = self._size(decision.weights.get(name, 0.0), held, equity)
        result = check_targets(
            targets={name: target},
            current={name: held},
            prices={name: close},
            leverage={name: self._leverage},
            equity=equity,
            limits=self._limits,
        )[name]
        quantity = result.shares - held
        if quantity == 0:
            return
        order = ProposedOrder(name, quantity, f"{decision.reason}; risk: {result.rule}")
        if self._approver.ask(order) is Answer.APPROVED:
            self._send(order, is_entry=abs(result.shares) > abs(held))

    def _size(self, weight: float, held: int, equity: Decimal) -> int:
        rules = self._sizing
        if rules.vol_target is not None and (held == 0 or rules.resize_open_positions):
            volatility = yearly_volatility(self._closes[self._traded], rules.vol_window_days)
            weight = scale_weight(weight, volatility, target=rules.vol_target)
        # A purchase may cost up to its limit, so that is the price to size with.
        limit = self._entry_limit()
        target = whole_share_target(
            weight, price=limit, equity=equity, held=held, resize=rules.resize_open_positions
        )
        if target > max(held, 0):
            target = min(target, held + affordable_shares(self._cash(), limit, self._cost))
        return target

    def _send(self, order: ProposedOrder, *, is_entry: bool) -> None:
        """Long entries are limit orders, filled at the open or cancelled. The rest must go out.

        An exit is a limit order too in live trading, but turns into a market order when it is
        not filled, so with daily prices both end at the opening price.
        """
        side = OrderSide.BUY if order.quantity > 0 else OrderSide.SELL
        quantity = Quantity.from_int(abs(order.quantity))
        if is_entry and side == OrderSide.BUY:
            nautilus_order = self.order_factory.limit(
                instrument_id=self._instrument.id,
                order_side=side,
                quantity=quantity,
                price=Price(self._entry_limit(), self._instrument.price_precision),
                time_in_force=TimeInForce.IOC,
            )
        else:
            nautilus_order = self.order_factory.market(
                instrument_id=self._instrument.id, order_side=side, quantity=quantity
            )
        self.submit_order(nautilus_order)

    def _entry_limit(self) -> Decimal:
        tick = Decimal(1).scaleb(-self._instrument.price_precision)
        limit = self._last_close() * (1 + self._sizing.entry_limit_offset)
        return limit.quantize(tick, rounding=ROUND_DOWN)

    def _last_close(self) -> Decimal:
        return Decimal(str(self._closes[self._traded][-1]))

    def _shares(self) -> int:
        return int(self.portfolio.net_position(self._instrument.id))

    def _cash(self) -> Decimal:
        account = self.portfolio.account(self._instrument.id.venue)
        cash: Decimal = account.balance_total(EUR).as_decimal()
        return cash

    def _equity(self) -> Decimal:
        return self._cash() + self._shares() * self._last_close()

    # An order that does not go through means our own checks missed something. Stop the run.
    def on_order_denied(self, event: OrderDenied) -> None:
        raise RuntimeError(f"order denied: {event.reason}")

    def on_order_rejected(self, event: OrderRejected) -> None:
        raise RuntimeError(f"order rejected: {event.reason}")
