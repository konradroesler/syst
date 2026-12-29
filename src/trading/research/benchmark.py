"""Buying once and holding, with the same costs, whole shares and account size."""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal

from trading.config.settings import AccountSettings, SystemSettings
from trading.data.daily_prices import DailyPrice
from trading.execution.costs import order_cost_eur
from trading.sizing.whole_shares import affordable_shares


def buy_and_hold(
    prices: Sequence[DailyPrice], account: AccountSettings, system: SystemSettings
) -> list[tuple[date, float]]:
    """Daily returns of buying at the first open and keeping it. Not restarted every year.

    A yearly restart would charge the benchmark for trades that a holder never makes, and so
    make it easier to beat.
    """
    capital = Decimal(account.capital_cap_eur)
    shares = affordable_shares(capital, prices[0].open, lambda value: order_cost_eur(value, system))
    if shares == 0:
        raise ValueError("the account cannot buy a single share")
    spent = shares * prices[0].open
    cash = capital - spent - order_cost_eur(spent, system)
    before = capital
    returns = []
    for price in prices:
        value = cash + shares * price.close
        returns.append((price.day, float(value / before - 1)))
        before = value
    return returns
