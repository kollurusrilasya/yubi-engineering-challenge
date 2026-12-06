"""MarketDataAgent — owns the price feed and the risk model.

Responsibilities
* Validate each day's prices (non-finite, ≤ 0, suspect jumps, stale) and mark
  invalid instruments as untradeable for that day. The system keeps running.
* Maintain the EWMA covariance from validated returns only. An invalid
  instrument contributes a 0 return for that day (its last valid price is
  carried forward).
* Publish a ``MarketSnapshot`` with data up to and including today — never later
  (no look-ahead, invariant I9).
"""

from __future__ import annotations

import numpy as np

from apms.agents.messages import DayStart, MarketSnapshot
from apms.finance.risk import EWMACovariance
from apms.market.generator import MarketPath
from apms.market.validation import validate_prices


class MarketDataAgent:
    name = "market_data"

    def __init__(self, path: MarketPath, lam: float = 0.94, feed: np.ndarray | None = None,
                 max_abs_move: float = 0.5, max_stale_days: int = 3):
        self.path = path
        self.ids = path.instrument_ids
        self.feed = path.prices if feed is None else np.asarray(feed, dtype=float)
        if self.feed.shape != path.prices.shape:
            raise ValueError("feed shape must match market path")
        b = path.burn_in
        warm = self.feed[: b + 1]
        if not (np.isfinite(warm).all() and (warm > 0).all()):
            raise ValueError("burn-in history must be clean")
        self.ewma = EWMACovariance(len(self.ids), lam=lam)
        self.ewma.initialize(warm[1:] / warm[:-1] - 1.0)
        self.last_valid = warm[-1].copy()
        self.stale = np.zeros(len(self.ids), dtype=int)
        self.max_abs_move, self.max_stale_days = max_abs_move, max_stale_days
        self.invalid_days = 0

    def on_day(self, msg: DayStart) -> list[MarketSnapshot]:
        k = self.path.burn_in + msg.day
        raw = self.feed[k]
        reasons: dict[str, str] = {}
        if msg.day == 0:
            tradeable = np.ones(len(self.ids), dtype=bool)
        else:
            same = np.isfinite(raw) & (raw == self.last_valid)
            self.stale = np.where(same, self.stale + 1, 0)
            res = validate_prices(raw, self.last_valid, self.stale, self.max_abs_move, self.max_stale_days)
            tradeable = res.tradeable
            reasons = {self.ids[i]: r for i, r in res.reasons.items()}
            r = np.zeros(len(self.ids))
            r[tradeable] = raw[tradeable] / self.last_valid[tradeable] - 1.0
            self.ewma.update(r)
            self.last_valid[tradeable] = raw[tradeable]
            if not tradeable.all():
                self.invalid_days += 1
        daily_vol = np.sqrt(np.clip(np.diag(self.ewma.daily()), 0.0, None))
        adv_row = self.path.adv_inr[max(k - 1, 0)]
        snap = MarketSnapshot(
            day=msg.day,
            instrument_ids=self.ids,
            prices={i: float(p) for i, p in zip(self.ids, self.last_valid)},
            tradeable=frozenset(i for i, ok in zip(self.ids, tradeable) if ok),
            cov_annual=self.ewma.annual(),
            daily_vol={i: float(v) for i, v in zip(self.ids, daily_vol)},
            adv_paise={i: float(a) * 100.0 for i, a in zip(self.ids, adv_row)},
            regime=int(self.path.regimes[max(k - 1, 0)]),
            invalid_reasons=reasons,
        )
        return [snap]
