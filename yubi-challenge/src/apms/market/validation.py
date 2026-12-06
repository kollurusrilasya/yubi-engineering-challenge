"""Market-data validation (used by the MarketDataAgent).

An instrument is TRADEABLE on a day only if its price is finite, strictly
positive, not stale beyond ``max_stale_days``, and the one-day move is within
``max_abs_move`` (larger moves are treated as suspect data, not as tradeable
prices). Invalid instruments are not traded that day — the system keeps running.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass(frozen=True)
class ValidationResult:
    tradeable: np.ndarray                       # bool mask (N,)
    reasons: dict[int, str] = field(default_factory=dict)


def validate_prices(
    prices: np.ndarray,
    prev_valid_prices: np.ndarray | None,
    stale_days: np.ndarray | None = None,
    max_abs_move: float = 0.5,
    max_stale_days: int = 3,
) -> ValidationResult:
    p = np.asarray(prices, dtype=float)
    ok = np.ones(p.shape, dtype=bool)
    reasons: dict[int, str] = {}
    for i, x in enumerate(p):
        if not np.isfinite(x):
            ok[i], reasons[i] = False, "non-finite price"
        elif x <= 0:
            ok[i], reasons[i] = False, "non-positive price"
        elif prev_valid_prices is not None and np.isfinite(prev_valid_prices[i]) \
                and prev_valid_prices[i] > 0 and abs(x / prev_valid_prices[i] - 1.0) > max_abs_move:
            ok[i], reasons[i] = False, f"suspect move > {max_abs_move:.0%}"
        elif stale_days is not None and stale_days[i] > max_stale_days:
            ok[i], reasons[i] = False, f"stale for {int(stale_days[i])} days"
    return ValidationResult(tradeable=ok, reasons=reasons)
