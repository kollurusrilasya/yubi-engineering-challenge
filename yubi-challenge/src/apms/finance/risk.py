"""Risk estimation.

EWMA covariance (RiskMetrics, zero-mean daily returns):
    Σ_t = λ Σ_{t-1} + (1 − λ) r_t r_tᵀ,         λ = 0.94
    Σ_annual = 252 · Σ_t
Ex-ante portfolio volatility:
    σ_p = sqrt(wᵀ Σ_annual w)
Historical VaR / CVaR at confidence α (reported as positive loss fractions):
    VaR_α  = −Q_{1−α}(r)
    CVaR_α = −mean(r | r ≤ Q_{1−α}(r))
Drawdown:
    DD_t = 1 − NAV_t / max_{s ≤ t} NAV_s

No look-ahead: the estimator only ever sees returns passed to ``update`` in order.
"""

from __future__ import annotations

import numpy as np

TRADING_DAYS = 252


class EWMACovariance:
    def __init__(self, n_assets: int, lam: float = 0.94, periods_per_year: int = TRADING_DAYS):
        if not 0.0 < lam < 1.0:
            raise ValueError("lambda must be in (0, 1)")
        if n_assets <= 0:
            raise ValueError("n_assets must be positive")
        self.n = n_assets
        self.lam = lam
        self.ppy = periods_per_year
        self._cov: np.ndarray | None = None
        self.observations = 0

    def initialize(self, returns: np.ndarray) -> None:
        """Seed with the zero-mean second-moment matrix of a warm-up window (T × N)."""
        r = np.asarray(returns, dtype=float)
        if r.ndim != 2 or r.shape[1] != self.n or r.shape[0] < 2:
            raise ValueError("warm-up returns must be a (T>=2, N) matrix")
        if not np.isfinite(r).all():
            raise ValueError("warm-up returns contain non-finite values")
        self._cov = (r.T @ r) / r.shape[0]
        self.observations = r.shape[0]

    def update(self, r: np.ndarray) -> None:
        r = np.asarray(r, dtype=float)
        if r.shape != (self.n,):
            raise ValueError(f"expected shape ({self.n},), got {r.shape}")
        if not np.isfinite(r).all():
            raise ValueError("return vector contains non-finite values")
        outer = np.outer(r, r)
        self._cov = outer if self._cov is None else self.lam * self._cov + (1.0 - self.lam) * outer
        self.observations += 1

    @property
    def ready(self) -> bool:
        return self._cov is not None

    def daily(self) -> np.ndarray:
        if self._cov is None:
            raise RuntimeError("covariance not initialised")
        return self._cov.copy()

    def annual(self) -> np.ndarray:
        return self.daily() * self.ppy

    def annual_vols(self) -> np.ndarray:
        return np.sqrt(np.clip(np.diag(self.annual()), 0.0, None))


def portfolio_vol(weights: np.ndarray, cov_annual: np.ndarray) -> float:
    w = np.asarray(weights, dtype=float)
    var = float(w @ cov_annual @ w)
    return float(np.sqrt(max(var, 0.0)))


def historical_var_cvar(returns: np.ndarray, alpha: float = 0.95) -> tuple[float, float]:
    r = np.asarray(returns, dtype=float)
    r = r[np.isfinite(r)]
    if r.size == 0:
        raise ValueError("no finite returns")
    if not 0.5 < alpha < 1.0:
        raise ValueError("alpha must be in (0.5, 1)")
    q = float(np.quantile(r, 1.0 - alpha))
    tail = r[r <= q]
    return -q, -float(tail.mean())


def drawdown_series(nav: np.ndarray) -> np.ndarray:
    nav = np.asarray(nav, dtype=float)
    if nav.size == 0 or (nav <= 0).any():
        raise ValueError("NAV series must be non-empty and positive")
    peaks = np.maximum.accumulate(nav)
    return 1.0 - nav / peaks


def max_drawdown(nav: np.ndarray) -> float:
    return float(drawdown_series(nav).max())
