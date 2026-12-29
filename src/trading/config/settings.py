"""Settings schema. Unknown names, missing names and out-of-range values raise at load time.

Every field has a unit in its name or description; docs/settings.md explains each one.
Defaults are the values in the example files, so the files stay the single place to look.
"""

import tomllib
from datetime import time
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import msgspec
from msgspec import Meta

from trading.approval.rules import ApprovalRules, Schedule
from trading.data.checks import CheckLimits
from trading.risk.check import RiskLimits
from trading.sizing.whole_shares import SizingRules


class _Settings(msgspec.Struct, frozen=True, forbid_unknown_fields=True, kw_only=True):
    pass


class SystemSettings(_Settings, frozen=True):
    run_time: time
    order_time: time
    entry_cancel_time: time
    commission_rate: Annotated[float, Meta(ge=0, le=0.05)]
    commission_min_eur: Annotated[float, Meta(ge=0, le=100)]
    exchange_fee_eur: Annotated[float, Meta(ge=0, le=100)]
    slippage_rate: Annotated[float, Meta(ge=0, le=0.05)]
    max_daily_move_check: Annotated[float, Meta(ge=0.05, le=0.5)]
    max_unchanged_closes: Annotated[int, Meta(ge=2, le=20)]
    max_history_change: Annotated[float, Meta(ge=0, le=0.01)]
    research_unlocked: bool

    def __post_init__(self) -> None:
        if not time(9) <= self.order_time <= time(17):
            raise ValueError("`order_time` must be between 09:00 and 17:00")
        if self.entry_cancel_time <= self.order_time:
            raise ValueError("`entry_cancel_time` must be after `order_time`")
        if any(t.tzinfo for t in (self.run_time, self.order_time, self.entry_cancel_time)):
            raise ValueError("times are in Berlin time and have no offset")

    def schedule(self) -> Schedule:
        return Schedule(self.run_time, self.order_time, self.entry_cancel_time)

    def check_limits(self) -> CheckLimits:
        return CheckLimits(
            max_daily_move=self.max_daily_move_check,
            max_unchanged_closes=self.max_unchanged_closes,
            max_history_change=self.max_history_change,
        )


class AccountSettings(_Settings, frozen=True):
    capital_cap_eur: Annotated[int, Meta(gt=0)]
    allow_short: bool
    max_gross_weight: Annotated[float, Meta(ge=0, le=1)]
    max_effective_exposure: Annotated[float, Meta(ge=0, le=3)]
    min_order_eur: Annotated[int, Meta(ge=0)]
    max_drawdown: Annotated[float, Meta(ge=0.01, le=0.5)]
    daily_loss_block: Annotated[float, Meta(ge=0.01, le=0.2)]
    approve_entries: bool
    approve_exits: bool
    auto_exit_on_timeout: bool

    def approval_rules(self) -> ApprovalRules:
        return ApprovalRules(
            approve_entries=self.approve_entries,
            approve_exits=self.approve_exits,
            auto_exit_on_timeout=self.auto_exit_on_timeout,
        )

    def risk_limits(self) -> RiskLimits:
        return RiskLimits(
            allow_short=self.allow_short,
            max_gross_weight=to_decimal(self.max_gross_weight),
            max_effective_exposure=to_decimal(self.max_effective_exposure),
            min_order_eur=Decimal(self.min_order_eur),
            max_drawdown=to_decimal(self.max_drawdown),
            daily_loss_block=to_decimal(self.daily_loss_block),
        )


class StrategySettings(_Settings, frozen=True, kw_only=True):
    """Settings that every strategy has. A strategy adds its own in a subclass."""

    vol_target: Annotated[float, Meta(ge=0.01, le=0.6)]
    vol_window: Annotated[int, Meta(ge=10, le=250)]
    resize_open_positions: bool
    entry_limit_offset: Annotated[float, Meta(ge=0, le=0.05)]
    # The only setting with a default, because it does not affect backtests. The trial log leaves
    # defaults out, so combinations logged before it existed are not counted twice.
    exit_limit_offset: Annotated[float, Meta(ge=0, le=0.1)] = 0.03

    def sizing_rules(self) -> SizingRules:
        return SizingRules(
            vol_target=self.vol_target,
            vol_window_days=self.vol_window,
            resize_open_positions=self.resize_open_positions,
            entry_limit_offset=to_decimal(self.entry_limit_offset),
            exit_limit_offset=to_decimal(self.exit_limit_offset),
        )


class ExampleStrategySettings(StrategySettings, frozen=True):
    average_days: Annotated[int, Meta(ge=2, le=400)]
    target_weight: Annotated[float, Meta(ge=0, le=1)]


def to_decimal(value: float) -> Decimal:
    """Convert a setting to the decimal that was written in the file (0.1, not 0.1000...055)."""
    return Decimal(str(value))


def load[T: msgspec.Struct](path: Path, schema: type[T]) -> T:
    """Read one TOML file and validate it against its schema."""
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
        for name, value in raw.items():
            # Range checks cannot be relied on for nan, because every comparison is false.
            if isinstance(value, float) and not Decimal(value).is_finite():
                raise ValueError(f"`{name}` must be a finite number")
        return msgspec.convert(raw, schema)
    except (msgspec.ValidationError, ValueError) as error:
        raise ValueError(f"{path}: {error}") from error
