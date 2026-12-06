"""Client account state: settlement cash + holdings, in exact integer units.

The ``Account`` is a passive data structure. Only the Ledger (Phase 2) mutates it,
and it bumps ``version`` on every change so that compliance approvals can be bound
to a specific portfolio state (prevents time-of-check/time-of-use errors).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np

from apms.domain.money import notional_paise


class ZeroNavError(ValueError):
    """Weights are undefined for an account with zero or negative NAV."""


@dataclass
class Account:
    client_id: str
    cash_paise: int
    positions: dict[str, int] = field(default_factory=dict)  # instrument id -> qty in micro-units
    version: int = 0
    frozen: bool = False
    frozen_reason: str | None = None

    def qty(self, instrument_id: str) -> int:
        return self.positions.get(instrument_id, 0)

    def market_values(self, prices: Mapping[str, float]) -> dict[str, int]:
        """Market value per held instrument, in paise."""
        return {iid: notional_paise(q, prices[iid]) for iid, q in self.positions.items() if q != 0}

    def nav_paise(self, prices: Mapping[str, float]) -> int:
        return self.cash_paise + sum(self.market_values(prices).values())

    def weights(self, prices: Mapping[str, float], ids: Sequence[str]) -> tuple[np.ndarray, float]:
        """Instrument weights aligned to ``ids`` and the settlement-cash weight.

        ``weights.sum() + cash_weight == 1`` (up to float rounding).
        """
        nav = self.nav_paise(prices)
        if nav <= 0:
            raise ZeroNavError(f"{self.client_id}: NAV is {nav} paise")
        mv = self.market_values(prices)
        unknown = set(mv) - set(ids)
        if unknown:
            raise KeyError(f"positions in unknown instruments: {sorted(unknown)}")
        w = np.array([mv.get(i, 0) / nav for i in ids], dtype=float)
        return w, self.cash_paise / nav

    def snapshot(self) -> dict:
        return {
            "client_id": self.client_id,
            "cash_paise": self.cash_paise,
            "positions": dict(sorted(self.positions.items())),
            "version": self.version,
            "frozen": self.frozen,
        }
