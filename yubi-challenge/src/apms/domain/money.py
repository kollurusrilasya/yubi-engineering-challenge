"""Exact money and quantity arithmetic for the ledger.

Representation
--------------
* Cash is held as an ``int`` number of **paise** (1 rupee = 100 paise).
* Holdings are held as an ``int`` number of **micro-units** (1 unit = 1_000_000 micro-units),
  which allows fractional fund units without floating-point drift.
* Prices are ``float`` rupees per unit (they come from the market model).

Rounding rules (deterministic and conservative)
-----------------------------------------------
* Trade notional:      round-half-even to the nearest paisa.
* Quantity for a budget: floor, so a buy never costs more than its budget.
* Transaction costs:   ceil to the paisa (see ``finance.costs``), so estimates are never optimistic.

notional_paise = qty_micro / 1e6 [units] * price [₹/unit] * 100 [paise/₹]
               = qty_micro * price / 10_000
"""

from __future__ import annotations

import math
from decimal import ROUND_FLOOR, ROUND_HALF_EVEN, Decimal, localcontext

PAISE_PER_RUPEE = 100
MICRO_PER_UNIT = 1_000_000
_SCALE = Decimal(MICRO_PER_UNIT // PAISE_PER_RUPEE)  # 10_000
_PREC = 60  # enough digits that Decimal(float) products are exact before rounding


class InvalidPriceError(ValueError):
    """Raised when a price is not a finite, strictly positive number."""


def validate_price(price: float) -> float:
    if not isinstance(price, (int, float)) or isinstance(price, bool):
        raise InvalidPriceError(f"price must be numeric, got {type(price).__name__}")
    if not math.isfinite(price) or price <= 0.0:
        raise InvalidPriceError(f"price must be finite and > 0, got {price!r}")
    return float(price)


def notional_paise(qty_micro: int, price: float) -> int:
    """Market value of ``qty_micro`` at ``price``, in paise (round-half-even)."""
    if not isinstance(qty_micro, int) or isinstance(qty_micro, bool):
        raise TypeError("qty_micro must be int")
    validate_price(price)
    with localcontext() as ctx:
        ctx.prec = _PREC
        value = Decimal(qty_micro) * Decimal(price) / _SCALE
        return int(value.to_integral_value(rounding=ROUND_HALF_EVEN))


def qty_for_notional(budget_paise: int, price: float) -> int:
    """Largest quantity (micro-units) whose notional does not exceed ``budget_paise``."""
    if not isinstance(budget_paise, int) or isinstance(budget_paise, bool):
        raise TypeError("budget_paise must be int")
    if budget_paise < 0:
        raise ValueError("budget_paise must be >= 0")
    validate_price(price)
    with localcontext() as ctx:
        ctx.prec = _PREC
        q = Decimal(budget_paise) * _SCALE / Decimal(price)
        return int(q.to_integral_value(rounding=ROUND_FLOOR))


def rupees_to_paise(rupees: float | int | str) -> int:
    """Convert a rupee amount to paise (round-half-even). Strings are parsed exactly."""
    with localcontext() as ctx:
        ctx.prec = _PREC
        d = Decimal(str(rupees)) if isinstance(rupees, str) else Decimal(rupees)
        if not d.is_finite():
            raise ValueError("amount must be finite")
        return int((d * PAISE_PER_RUPEE).to_integral_value(rounding=ROUND_HALF_EVEN))


def paise_to_rupees(paise: int) -> float:
    """For display / analytics only — never feed back into the ledger."""
    return paise / PAISE_PER_RUPEE
