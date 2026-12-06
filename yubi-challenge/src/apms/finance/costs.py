"""Transaction-cost model.

For a trade of notional N (paise) in instrument i:

    cost = N · (commission_bps + half_spread_bps_i) / 10⁴            (linear part)
         + Y · σ_daily,i · sqrt(N / ADV_i) · N                       (square-root market impact)

Y is the impact coefficient (≈0.5–1 in the empirical literature). The result is
rounded UP to the paisa so a pre-trade estimate is never below the charged cost.
The same function is used for the compliance estimate and for execution, so a
trade approved as affordable is affordable when filled at the same price.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class CostModel:
    commission_bps: float
    impact_coefficient: float

    def __post_init__(self) -> None:
        if self.commission_bps < 0 or self.impact_coefficient < 0:
            raise ValueError("cost parameters must be non-negative")

    def cost_paise(
        self, notional_paise: int, half_spread_bps: float, adv_paise: float, daily_vol: float
    ) -> int:
        if notional_paise < 0:
            raise ValueError("notional must be >= 0 (use absolute trade value)")
        if notional_paise == 0:
            return 0
        if not (math.isfinite(adv_paise) and adv_paise > 0):
            raise ValueError("ADV must be finite and positive")
        if not (math.isfinite(daily_vol) and daily_vol >= 0):
            raise ValueError("daily vol must be finite and >= 0")
        linear = notional_paise * (self.commission_bps + half_spread_bps) / 1e4
        impact = self.impact_coefficient * daily_vol * math.sqrt(notional_paise / adv_paise) * notional_paise
        return math.ceil(linear + impact)

    def participation(self, notional_paise: int, adv_paise: float) -> float:
        """Fraction of average daily volume consumed by the trade."""
        return notional_paise / adv_paise
