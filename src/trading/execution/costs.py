"""Cost of one order in EUR."""

from decimal import ROUND_UP, Decimal

from trading.config.settings import SystemSettings, to_decimal


def order_cost_eur(notional_eur: Decimal, settings: SystemSettings) -> Decimal:
    """Commission, exchange fee and slippage, rounded up to a cent.

    Slippage is charged as a cost instead of a worse fill price. The effect on equity is the
    same, and it is not distorted by rounding to the tick size.
    """
    commission = max(
        to_decimal(settings.commission_rate) * notional_eur,
        to_decimal(settings.commission_min_eur),
    )
    slippage = to_decimal(settings.slippage_rate) * notional_eur
    total = commission + slippage + to_decimal(settings.exchange_fee_eur)
    return total.quantize(Decimal("0.01"), rounding=ROUND_UP)
