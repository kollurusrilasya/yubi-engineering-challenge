"""Performance metrics.

Time-weighted daily return (removes the effect of client contributions/withdrawals).
Convention: the flow F_t arrives at the START of day t, before the market move:
    r_t = NAV_t / (NAV_{t−1} + F_t) − 1

Annualised return (geometric):  (Π(1 + r_t))^(252/T) − 1
Annualised volatility:          std(r, ddof=1) · √252
Sharpe:                         mean(r − r_f) / std(r − r_f) · √252
Sortino:                        mean(r − r_f)·252 / (sqrt(mean(min(r − r_f, 0)²)) · √252)
Calmar:                         annualised return / max drawdown
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

from apms.finance.risk import TRADING_DAYS, historical_var_cvar, max_drawdown


def twr_returns(nav: np.ndarray, flows: np.ndarray | None = None) -> np.ndarray:
    nav = np.asarray(nav, dtype=float)
    if nav.ndim != 1 or nav.size < 2:
        raise ValueError("need at least two NAV observations")
    f = np.zeros(nav.size - 1) if flows is None else np.asarray(flows, dtype=float)
    if f.shape != (nav.size - 1,):
        raise ValueError("flows must have length len(nav) - 1")
    base = nav[:-1] + f
    if (base <= 0).any():
        raise ValueError("non-positive capital base")
    return nav[1:] / base - 1.0


def annualised_return(r: np.ndarray) -> float:
    r = np.asarray(r, dtype=float)
    growth = float(np.prod(1.0 + r))
    return growth ** (TRADING_DAYS / r.size) - 1.0


def annualised_vol(r: np.ndarray) -> float:
    return float(np.std(r, ddof=1) * np.sqrt(TRADING_DAYS))


# Dispersion below this is floating-point noise (e.g. std of a constant array is
# ~1e-19, not 0), and dividing by it produces absurd ratios like 7e16.
_DISPERSION_EPS = 1e-12


def sharpe(r: np.ndarray, rf: np.ndarray | float = 0.0) -> float:
    ex = np.asarray(r, dtype=float) - rf
    sd = np.std(ex, ddof=1)
    return float(ex.mean() / sd * np.sqrt(TRADING_DAYS)) if sd > _DISPERSION_EPS else 0.0


def sortino(r: np.ndarray, rf: np.ndarray | float = 0.0) -> float:
    ex = np.asarray(r, dtype=float) - rf
    dd = np.sqrt(np.mean(np.minimum(ex, 0.0) ** 2))
    return float(ex.mean() * TRADING_DAYS / (dd * np.sqrt(TRADING_DAYS))) if dd > _DISPERSION_EPS else 0.0


@dataclass(frozen=True)
class PerformanceSummary:
    ann_return: float
    ann_vol: float
    sharpe: float
    sortino: float
    max_drawdown: float
    calmar: float
    var_95: float
    cvar_95: float

    def as_dict(self) -> dict[str, float]:
        return asdict(self)


def summarise(nav: np.ndarray, flows: np.ndarray | None = None,
              rf_daily: np.ndarray | float = 0.0) -> PerformanceSummary:
    r = twr_returns(nav, flows)
    wealth = np.concatenate([[1.0], np.cumprod(1.0 + r)])  # flow-neutral NAV index
    ar = annualised_return(r)
    mdd = max_drawdown(wealth)
    var, cvar = historical_var_cvar(r, 0.95)
    return PerformanceSummary(
        ann_return=ar,
        ann_vol=annualised_vol(r),
        sharpe=sharpe(r, rf_daily),
        sortino=sortino(r, rf_daily),
        max_drawdown=mdd,
        calmar=ar / mdd if mdd > 0 else float("inf"),
        var_95=var,
        cvar_95=cvar,
    )
