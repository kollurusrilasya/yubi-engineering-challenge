"""Validated domain models.

Every external input (configuration files, client files) passes through these
Pydantic models.  Invalid data raises ``pydantic.ValidationError`` at the
boundary instead of propagating into financial calculations (fail-safe).
"""

from __future__ import annotations

import math
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class AssetClass(str, Enum):
    CASH = "CASH"
    FIXED_INCOME = "FIXED_INCOME"
    EQUITY = "EQUITY"
    COMMODITY = "COMMODITY"
    REAL_ESTATE = "REAL_ESTATE"


ASSET_CLASSES: tuple[AssetClass, ...] = tuple(AssetClass)
CASH_INSTRUMENT_ID = "CASH_LIQUID"

_STRICT = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


class Instrument(BaseModel):
    model_config = _STRICT

    id: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,31}$")
    name: str
    asset_class: AssetClass
    risk_rating: int = Field(ge=1, le=5)
    max_weight: float = Field(gt=0.0, le=1.0)
    illiquid: bool
    international: bool
    tags: tuple[str, ...] = ()
    adv_inr: float = Field(gt=0.0)
    half_spread_bps: float = Field(ge=0.0, le=1000.0)
    model: Literal["cash", "bond", "equity"]
    params: dict[str, float | str] = Field(default_factory=dict)


class BandConfig(BaseModel):
    model_config = _STRICT

    band: int = Field(ge=1, le=5)
    name: str
    vol_budget: float = Field(gt=0.0, lt=1.0)
    max_instrument_risk: int = Field(ge=1, le=5)
    drawdown_limit: float = Field(gt=0.0, lt=1.0)
    max_illiquid_weight: float = Field(ge=0.0, le=1.0)
    min_cash_weight: float = Field(ge=0.0, lt=1.0)
    strategic: dict[AssetClass, float]
    class_max: dict[AssetClass, float]

    @model_validator(mode="after")
    def _check(self) -> "BandConfig":
        for name, d in (("strategic", self.strategic), ("class_max", self.class_max)):
            if set(d) != set(AssetClass):
                raise ValueError(f"{name} must define every asset class")
            if any((not math.isfinite(v)) or v < 0 or v > 1 for v in d.values()):
                raise ValueError(f"{name} weights must be in [0, 1]")
        if abs(sum(self.strategic.values()) - 1.0) > 1e-9:
            raise ValueError("strategic weights must sum to 1")
        for c in AssetClass:
            if self.strategic[c] > self.class_max[c] + 1e-12:
                raise ValueError(f"strategic weight for {c.value} exceeds class_max")
        if self.class_max[AssetClass.CASH] != 1.0:
            raise ValueError("CASH class_max must be 1.0 (cash is always permitted)")
        if self.strategic[AssetClass.CASH] < self.min_cash_weight - 1e-12:
            raise ValueError("strategic CASH weight below min_cash_weight")
        return self


class PolicySettings(BaseModel):
    model_config = _STRICT

    vol_target_margin: float = Field(gt=0.0, le=1.0)
    short_horizon_years: float = Field(ge=0.0)
    short_horizon_max_band: int = Field(ge=1, le=5)
    withdrawal_buffer_months: int = Field(ge=0, le=60)


class Restrictions(BaseModel):
    model_config = _STRICT

    no_international: bool = False
    no_illiquid: bool = False
    exclude_tags: tuple[str, ...] = ()
    exclude_ids: tuple[str, ...] = ()


class ClientProfile(BaseModel):
    """KYC-style client record. ``monthly_flow_paise`` > 0 is a contribution, < 0 a withdrawal."""

    model_config = _STRICT

    client_id: str = Field(pattern=r"^C\d{3,6}$")
    display_name: str = Field(min_length=1, max_length=80)
    risk_band: int = Field(ge=1, le=5)
    horizon_years: float = Field(gt=0.0, le=60.0)
    initial_cash_paise: int = Field(gt=0, le=10**15)
    monthly_flow_paise: int = Field(default=0, ge=-(10**13), le=10**13)
    restrictions: Restrictions = Field(default_factory=Restrictions)

    @field_validator("initial_cash_paise", "monthly_flow_paise", mode="before")
    @classmethod
    def _no_float_money(cls, v: object) -> object:
        # Money must arrive as an integer number of paise; reject 1.5 etc.
        if isinstance(v, float):
            raise ValueError("money fields must be integers (paise)")
        return v
