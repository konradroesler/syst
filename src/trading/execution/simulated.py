"""Backtest on NautilusTrader's simulated venue."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from nautilus_trader.backtest.config import BacktestEngineConfig
from nautilus_trader.backtest.engine import BacktestEngine
from nautilus_trader.backtest.models import FeeModel
from nautilus_trader.common.config import LoggingConfig
from nautilus_trader.model.currencies import EUR
from nautilus_trader.model.data import Bar, BarType, TradeTick
from nautilus_trader.model.enums import AccountType, AggressorSide, OmsType, OrderSide
from nautilus_trader.model.identifiers import InstrumentId, Symbol, TradeId, Venue
from nautilus_trader.model.instruments import Equity, Instrument
from nautilus_trader.model.objects import Money, Price, Quantity
from nautilus_trader.model.orders import Order

from trading.approval.base import BacktestApprover
from trading.config.settings import AccountSettings, SystemSettings
from trading.data.daily_prices import NEW_YORK, DailyPrice
from trading.data.series import Observation
from trading.execution.costs import order_cost_eur
from trading.execution.decision import Rules
from trading.execution.pipeline import EquityPoint, Pipeline
from trading.sizing.whole_shares import SizingRules
from trading.strategy.base import Strategy

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
# Shares printed at each open and close. Far more than the account can trade.
_PRINT_SIZE = Quantity.from_int(1_000_000)
_SIGNAL_DECIMALS = 4


@dataclass(frozen=True)
class Fill:
    time: datetime
    quantity: int  # signed: positive buys, negative sells
    price: Decimal
    cost_eur: Decimal


@dataclass(frozen=True)
class BacktestResult:
    start_equity_eur: Decimal
    equity_curve: list[EquityPoint]
    fills: list[Fill]
    unfilled_entries: int = 0  # limit orders cancelled because the price opened above them


class _CostModel(FeeModel):
    """Charges our cost model. Each order fills in one piece, so per fill is per order."""

    def __init__(self, settings: SystemSettings) -> None:
        super().__init__()
        self._settings = settings

    def get_commission(
        self, order: Order, fill_qty: Quantity, fill_px: Price, instrument: Instrument
    ) -> Money:
        notional = fill_qty.as_decimal() * fill_px.as_decimal()
        return Money(order_cost_eur(notional, self._settings), EUR)


def run_backtest(
    *,
    strategy: Strategy,
    prices: Sequence[DailyPrice],
    account: AccountSettings,
    system: SystemSettings,
    sizing: SizingRules,
    signals: Mapping[str, Sequence[Observation]] | None = None,
    trade_from: date | None = None,
    symbol: str = "EXAMPLE",
    leverage_factor: Decimal = Decimal(1),
    price_decimals: int = 2,
) -> BacktestResult:
    """Decide on completed days, fill at the next open, start with `capital_cap_eur`.

    `signals` are series the strategy sees but does not trade, with New York closing times.
    Days before `trade_from` are only history: the strategy knows them, nothing is traded.
    """
    signals = signals or {}
    first_open = min(
        p.session.open_on(p.day) for p in prices if not trade_from or p.day >= trade_from
    )
    venue = Venue("SIM")
    traded = _instrument(symbol, venue, price_decimals)
    others = {name: _instrument(name, venue, _SIGNAL_DECIMALS) for name in signals}
    bar_types = {
        name: BarType.from_str(f"{instrument.id}-1-DAY-LAST-EXTERNAL")
        for name, instrument in {symbol: traded, **others}.items()
    }
    history = {symbol: [float(p.close) for p in prices if p.session.close_on(p.day) < first_open]}
    bars = [
        _bar(bar_types[symbol], Price(p.close, price_decimals), p.session.close_on(p.day))
        for p in prices
        if p.session.close_on(p.day) >= first_open
    ]
    for name, rows in signals.items():
        history[name] = [x.close for x in rows if NEW_YORK.close_on(x.day) < first_open]
        bars += [
            _bar(bar_types[name], Price(x.close, _SIGNAL_DECIMALS), NEW_YORK.close_on(x.day))
            for x in rows
            if NEW_YORK.close_on(x.day) >= first_open
        ]
    openings = [_opening_trade(traded, p) for p in prices if p.session.open_on(p.day) >= first_open]
    pipeline = Pipeline(
        rules=Rules(
            strategy=strategy,
            sizing=sizing,
            limits=account.risk_limits(),
            cost=lambda notional: order_cost_eur(notional, system),
            traded=symbol,
            leverage=leverage_factor,
            price_decimals=price_decimals,
        ),
        approver=BacktestApprover(),
        instrument=traded,
        bar_types=bar_types,
        history=history,
        start_equity=Decimal(account.capital_cap_eur),
    )

    engine = BacktestEngine(BacktestEngineConfig(logging=LoggingConfig(bypass_logging=True)))
    try:
        engine.add_venue(
            venue=venue,
            oms_type=OmsType.NETTING,
            account_type=AccountType.CASH,
            base_currency=EUR,
            starting_balances=[Money(account.capital_cap_eur, EUR)],
            fee_model=_CostModel(system),
            # Only the opening trade moves the market. Bars just tell the strategy the close.
            bar_execution=False,
        )
        for instrument in (traded, *others.values()):
            engine.add_instrument(instrument)
        engine.add_data(openings)
        for bar_type in bar_types.values():
            selected = [bar for bar in bars if bar.bar_type == bar_type]
            if selected:
                engine.add_data(selected)
        engine.add_strategy(pipeline)
        engine.run()
        orders = engine.cache.orders()
        filled = [
            order for order in orders if order.is_closed and order.filled_qty == order.quantity
        ]
        unfilled = [order for order in orders if order.is_closed and order.filled_qty == 0]
        if len(filled) + len(unfilled) != len(orders):
            raise RuntimeError("some orders were neither filled completely nor cancelled")
        return BacktestResult(
            start_equity_eur=Decimal(account.capital_cap_eur),
            equity_curve=pipeline.equity_curve,
            fills=sorted((_fill(order) for order in filled), key=lambda fill: fill.time),
            unfilled_entries=len(unfilled),
        )
    finally:
        engine.dispose()


def _instrument(symbol: str, venue: Venue, decimals: int) -> Equity:
    return Equity(
        instrument_id=InstrumentId(Symbol(symbol), venue),
        raw_symbol=Symbol(symbol),
        currency=EUR,
        price_precision=decimals,
        price_increment=Price(Decimal(1).scaleb(-decimals), decimals),
        lot_size=Quantity.from_int(1),
        ts_event=0,
        ts_init=0,
    )


def _fill(order: Order) -> Fill:
    return Fill(
        time=_EPOCH + timedelta(microseconds=order.ts_last // 1000),
        quantity=int(order.filled_qty) * (1 if order.side == OrderSide.BUY else -1),
        price=order.last_event.last_px.as_decimal(),
        cost_eur=order.last_event.commission.as_decimal(),
    )


def _nanos(moment: datetime) -> int:
    return (moment - _EPOCH) // timedelta(microseconds=1) * 1000


def _opening_trade(instrument: Instrument, price: DailyPrice) -> TradeTick:
    ts = _nanos(price.session.open_on(price.day))
    return TradeTick(
        instrument_id=instrument.id,
        price=Price(price.open, instrument.price_precision),
        size=_PRINT_SIZE,
        aggressor_side=AggressorSide.NO_AGGRESSOR,
        trade_id=TradeId(price.day.isoformat()),
        ts_event=ts,
        ts_init=ts,
    )


def _bar(bar_type: BarType, close: Price, closed_at: datetime) -> Bar:
    """A bar that only carries the close: nothing else of it is ever used."""
    ts = _nanos(closed_at)
    return Bar(
        bar_type=bar_type,
        open=close,
        high=close,
        low=close,
        close=close,
        volume=_PRINT_SIZE,
        ts_event=ts,
        ts_init=ts,
    )
