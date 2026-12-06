"""Typed messages exchanged between agents.

All messages are immutable. Agents never share mutable state: they only read
messages and (for Execution) write through the Ledger.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

import numpy as np


class Side(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class RiskMode(str, Enum):
    NORMAL = "NORMAL"
    DE_RISK = "DE_RISK"


@dataclass(frozen=True)
class DayStart:
    day: int                     # 0 .. horizon-1 (evaluation day)


@dataclass(frozen=True)
class CashFlow:
    """Client contribution (+) or withdrawal request (−), effective at the start of ``day``."""

    client_id: str
    day: int
    amount_paise: int


@dataclass(frozen=True)
class AgentEvent:
    """Notable non-order decision (policy built, account frozen, allocation infeasible, ...)."""

    agent: str
    day: int
    client_id: str | None
    kind: str
    detail: str


@dataclass(frozen=True, eq=False)
class MarketSnapshot:
    """Validated market state at the close of ``day``. Agents only ever see data up to here."""

    day: int
    instrument_ids: tuple[str, ...]
    prices: dict[str, float]         # last VALID price per instrument (for valuation)
    tradeable: frozenset[str]        # instruments with a valid price today
    cov_annual: np.ndarray           # EWMA covariance, annualised (N × N)
    daily_vol: dict[str, float]      # EWMA daily volatility per instrument
    adv_paise: dict[str, float]      # average daily traded value, paise
    regime: int                      # 0 calm / 1 stress (synthetic ground truth, display only)
    invalid_reasons: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class RiskState:
    client_id: str
    day: int
    mode: RiskMode
    nav_paise: int
    drawdown: float
    ex_ante_vol: float
    excursions: tuple[str, ...]      # limit codes currently exceeded by market drift
    mode_changed: bool


@dataclass(frozen=True)
class OrderIntent:
    intent_id: str
    client_id: str
    day: int
    instrument_id: str
    side: Side
    qty_micro: int
    reason: str


@dataclass(frozen=True)
class OrderBatch:
    """All intents for one client on one day, sells first."""

    client_id: str
    day: int
    intents: tuple[OrderIntent, ...]
    trigger: str


@dataclass(frozen=True)
class ApprovedOrder:
    intent: OrderIntent
    approval_id: str
    expected_ledger_version: int     # approval is valid only against this exact account state
    ruleset_version: str
    price: float
    est_cost_paise: int
    signature: str                   # HMAC-SHA256 over all fields above


@dataclass(frozen=True)
class Rejection:
    intent: OrderIntent
    codes: tuple[str, ...]
    detail: str
    stage: str = "compliance"        # "compliance" or "execution"


@dataclass(frozen=True)
class Fill:
    approval_id: str
    intent_id: str
    client_id: str
    day: int
    instrument_id: str
    side: Side
    qty_micro: int
    price: float
    notional_paise: int
    cost_paise: int
