"""Backtest on NautilusTrader's simulated venue."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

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
from trading.data.daily_prices import DailyPrice
from trading.execution.costs import order_cost_eur
from trading.execution.pipeline import EquityPoint, Pipeline
from trading.strategy.base import Strategy

XETRA_ZONE = ZoneInfo("Europe/Berlin")
XETRA_OPEN = time(9, 0)
XETRA_CLOSE = time(17, 30)
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
# Shares printed at each open and close. Far more than the account can trade.
_PRINT_SIZE = Quantity.from_int(1_000_000)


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
    symbol: str = "EXAMPLE",
    leverage_factor: Decimal = Decimal(1),
    price_decimals: int = 2,
) -> BacktestResult:
    """Decide on completed days, fill at the next open, start with `capital_cap_eur`."""
    venue = Venue("XETR")
    instrument = Equity(
        instrument_id=InstrumentId(Symbol(symbol), venue),
        raw_symbol=Symbol(symbol),
        currency=EUR,
        price_precision=price_decimals,
        price_increment=Price(Decimal(1).scaleb(-price_decimals), price_decimals),
        lot_size=Quantity.from_int(1),
        ts_event=0,
        ts_init=0,
    )
    bar_type = BarType.from_str(f"{instrument.id}-1-DAY-LAST-EXTERNAL")
    pipeline = Pipeline(
        strategy=strategy,
        approver=BacktestApprover(),
        limits=account.risk_limits(),
        bar_type=bar_type,
        leverage={str(instrument.id): leverage_factor},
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
        engine.add_instrument(instrument)
        engine.add_data([_opening_trade(instrument, p) for p in prices])
        engine.add_data([_daily_bar(instrument, bar_type, p) for p in prices])
        engine.add_strategy(pipeline)
        engine.run()
        fills = [
            Fill(
                time=_EPOCH + timedelta(microseconds=order.ts_last // 1000),
                quantity=int(order.filled_qty) * (1 if order.side == OrderSide.BUY else -1),
                price=order.last_event.last_px.as_decimal(),
                cost_eur=order.last_event.commission.as_decimal(),
            )
            for order in engine.cache.orders_closed()
        ]
        unfinished = engine.cache.orders_open_count() + engine.cache.orders_inflight_count()
        if unfinished or len(fills) != engine.cache.orders_total_count():
            raise RuntimeError("some orders did not fill completely")
        return BacktestResult(
            start_equity_eur=Decimal(account.capital_cap_eur),
            equity_curve=pipeline.equity_curve,
            fills=sorted(fills, key=lambda fill: fill.time),
        )
    finally:
        engine.dispose()


def _nanos(day: date, at: time) -> int:
    moment = datetime.combine(day, at, tzinfo=XETRA_ZONE)
    return (moment - _EPOCH) // timedelta(microseconds=1) * 1000


def _opening_trade(instrument: Instrument, price: DailyPrice) -> TradeTick:
    ts = _nanos(price.day, XETRA_OPEN)
    return TradeTick(
        instrument_id=instrument.id,
        price=Price(price.open, instrument.price_precision),
        size=_PRINT_SIZE,
        aggressor_side=AggressorSide.NO_AGGRESSOR,
        trade_id=TradeId(price.day.isoformat()),
        ts_event=ts,
        ts_init=ts,
    )


def _daily_bar(instrument: Instrument, bar_type: BarType, price: DailyPrice) -> Bar:
    ts = _nanos(price.day, XETRA_CLOSE)
    decimals = instrument.price_precision
    opening, close = Price(price.open, decimals), Price(price.close, decimals)
    return Bar(
        bar_type=bar_type,
        open=opening,
        high=max(opening, close),
        low=min(opening, close),
        close=close,
        volume=_PRINT_SIZE,
        ts_event=ts,
        ts_init=ts,
    )
