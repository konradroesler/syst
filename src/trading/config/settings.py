"""Settings schema. Unknown names, missing names and out-of-range values raise at load time.

Every field has a unit in its name or description; docs/settings.md explains each one.
Defaults are the values in the example files, so the files stay the single place to look.
"""

import tomllib
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import msgspec
from msgspec import Meta

from trading.risk.check import RiskLimits


class _Settings(msgspec.Struct, frozen=True, forbid_unknown_fields=True, kw_only=True):
    pass


class SystemSettings(_Settings, frozen=True):
    commission_rate: Annotated[float, Meta(ge=0, le=0.05)]
    commission_min_eur: Annotated[float, Meta(ge=0, le=100)]
    exchange_fee_eur: Annotated[float, Meta(ge=0, le=100)]
    slippage_rate: Annotated[float, Meta(ge=0, le=0.05)]


class AccountSettings(_Settings, frozen=True):
    capital_cap_eur: Annotated[int, Meta(gt=0)]
    allow_short: bool
    max_gross_weight: Annotated[float, Meta(ge=0, le=1)]
    max_effective_exposure: Annotated[float, Meta(ge=0, le=3)]
    min_order_eur: Annotated[int, Meta(ge=0)]

    def risk_limits(self) -> RiskLimits:
        return RiskLimits(
            allow_short=self.allow_short,
            max_gross_weight=to_decimal(self.max_gross_weight),
            max_effective_exposure=to_decimal(self.max_effective_exposure),
            min_order_eur=Decimal(self.min_order_eur),
        )


class ExampleStrategySettings(_Settings, frozen=True):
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
