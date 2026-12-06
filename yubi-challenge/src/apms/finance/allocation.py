"""Target-weight construction (used by the StrategyAgent).

Pipeline
--------
1. Class level  — start from the band's strategic mix; classes with no permitted
   instruments get capacity 0. Project onto the class bounds
   [lo_k, hi_k] with hi_k = min(class_max_k, Σ permitted caps in k),
   lo_CASH = max(min_cash_weight, cash_buffer / NAV), lo_other = 0.
2. Instrument level — split each class weight across permitted instruments by
   inverse volatility (w_i ∝ 1/σ_i), then project onto per-instrument caps.
3. Illiquidity — if Σ illiquid weights > max_illiquid_weight, scale them down and
   move the excess to cash.
4. Volatility targeting — if σ_p > vol_target, scale all non-cash weights by
   k ∈ [0, 1] (found by bisection) so σ_p ≤ vol_target; the remainder goes to cash.

Projection
----------
``proportional_project`` finds λ ≥ 0 such that Σ clip(λ·x_i, lo_i, hi_i) = total.
The map λ ↦ Σ clip(λ x_i, lo_i, hi_i) is continuous and non-decreasing, so
bisection converges deterministically. Unlike a Euclidean projection it keeps
zero targets at zero and preserves the ratios of unconstrained weights.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from apms.domain.models import CASH_INSTRUMENT_ID, ASSET_CLASSES, AssetClass, Instrument
from apms.domain.policy import InvestmentPolicy, class_capacity
from apms.finance.risk import portfolio_vol

VOL_FLOOR = 1e-4
_BISECT_ITERS = 200


class InfeasibleAllocationError(ValueError):
    pass


NEGLIGIBLE_RATIO = 1e-12


def effective_targets(x: np.ndarray) -> np.ndarray:
    """Targets below NEGLIGIBLE_RATIO · max(x) are treated as exactly zero."""
    x = np.asarray(x, dtype=float).copy()
    if x.size and x.max() > 0:
        x[x < NEGLIGIBLE_RATIO * x.max()] = 0.0
    return x


def proportional_project(
    x: np.ndarray, lo: np.ndarray, hi: np.ndarray, total: float, tol: float = 1e-9
) -> np.ndarray:
    """Exact solve of Σ clip(λ·x_i, lo_i, hi_i) = total.

    g(λ) = Σ clip(λ x_i, lo_i, hi_i) is piecewise linear with breakpoints at
    lo_i/x_i and hi_i/x_i. We evaluate g at the sorted breakpoints, locate the
    segment [a, b] containing the solution and solve the linear piece in closed
    form. (An earlier bisection version failed when some x_i ≈ 1e-68 made the
    search bracket astronomically wide — see DEVELOPMENT_LOG.)

    Entries with x_i < 1e-12 · max(x) are treated as zero targets.
    """
    x, lo, hi = (np.asarray(a, dtype=float).copy() for a in (x, lo, hi))
    if not (x.shape == lo.shape == hi.shape):
        raise ValueError("shape mismatch")
    if not (np.isfinite(x).all() and np.isfinite(lo).all() and np.isfinite(hi).all()):
        raise ValueError("inputs must be finite")
    if (x < 0).any() or (lo < 0).any() or (lo > hi + 1e-15).any():
        raise ValueError("require x >= 0 and 0 <= lo <= hi")
    x = effective_targets(x)
    pos = x > 0
    max_reach = float(lo[~pos].sum() + hi[pos].sum())
    if total < lo.sum() - tol or total > max_reach + tol:
        raise InfeasibleAllocationError(
            f"target {total:.6f} outside attainable range [{lo.sum():.6f}, {max_reach:.6f}]"
        )
    if not pos.any():
        return lo.copy()

    def g(lam: float) -> float:
        return float(np.clip(lam * x, lo, hi).sum())

    bps = np.unique(np.concatenate([[0.0], lo[pos] / x[pos], hi[pos] / x[pos]]))
    if g(bps[-1]) <= total:                      # capacity binds exactly
        return np.clip(bps[-1] * x, lo, hi)
    j = int(np.searchsorted([g(b) for b in bps], total, side="left"))
    a = bps[max(j - 1, 0)]
    b = bps[j]
    mid = 0.5 * (a + b)
    active = pos & (lo < mid * x) & (mid * x < hi)  # coordinates moving linearly on (a, b)
    slope = float(x[active].sum())
    lam = a if slope == 0.0 else a + (total - g(a)) / slope
    return np.clip(lam * x, lo, hi)


@dataclass(frozen=True)
class AllocationResult:
    weights: np.ndarray              # aligned to universe order, sums to 1
    class_weights: dict[AssetClass, float]
    ex_ante_vol: float
    vol_scale: float                 # k from step 4 (1.0 = no scaling)
    illiquid_scaled: bool


def target_weights(
    policy: InvestmentPolicy,
    universe: Sequence[Instrument],
    cov_annual: np.ndarray,
    nav_paise: int,
) -> AllocationResult:
    n = len(universe)
    if cov_annual.shape != (n, n) or not np.isfinite(cov_annual).all():
        raise ValueError("covariance must be a finite (N, N) matrix")
    if nav_paise <= 0:
        raise InfeasibleAllocationError("NAV must be positive")
    ids = [i.id for i in universe]
    cash_idx = ids.index(CASH_INSTRUMENT_ID)

    # ---- 1. class level -------------------------------------------------
    cap = class_capacity(policy, universe)
    cash_lo = max(policy.min_cash_weight, policy.min_cash_buffer_paise / nav_paise)
    if cash_lo >= 1.0:
        raise InfeasibleAllocationError("cash buffer requirement exceeds NAV")
    x = np.array([policy.strategic[c] if cap[c] > 0 else 0.0 for c in ASSET_CLASSES])
    lo = np.array([cash_lo if c is AssetClass.CASH else 0.0 for c in ASSET_CLASSES])
    hi = np.array([min(policy.class_max[c], cap[c]) for c in ASSET_CLASSES])
    cw = proportional_project(x, lo, hi, 1.0)
    class_w = dict(zip(ASSET_CLASSES, cw))

    # ---- 2. instrument level -------------------------------------------
    vols = np.maximum(np.sqrt(np.clip(np.diag(cov_annual), 0.0, None)), VOL_FLOOR)
    w = np.zeros(n)
    for c in ASSET_CLASSES:
        if class_w[c] <= 0:
            continue
        idx = [k for k, inst in enumerate(universe)
               if inst.asset_class is c and policy.instrument_cap[inst.id] > 0]
        inv = 1.0 / vols[idx]
        raw = inv / inv.sum() * class_w[c]
        caps = np.array([policy.instrument_cap[ids[k]] for k in idx])
        w[idx] = proportional_project(raw, np.zeros(len(idx)), caps, class_w[c])

    # ---- 3. illiquidity cap --------------------------------------------
    illiq = np.array([inst.illiquid for inst in universe])
    illiq_total = w[illiq].sum()
    illiquid_scaled = False
    if illiq_total > policy.max_illiquid_weight + 1e-12:
        scale = policy.max_illiquid_weight / illiq_total if illiq_total > 0 else 0.0
        excess = illiq_total * (1.0 - scale)
        w[illiq] *= scale
        w[cash_idx] += excess
        illiquid_scaled = True

    # ---- 4. volatility targeting ---------------------------------------
    k = 1.0
    if portfolio_vol(w, cov_annual) > policy.vol_target:
        risky = w.copy()
        risky[cash_idx] = 0.0

        def scaled(kk: float) -> np.ndarray:
            out = risky * kk
            out[cash_idx] = 1.0 - out.sum()
            return out

        a, b = 0.0, 1.0
        for _ in range(_BISECT_ITERS):
            m = 0.5 * (a + b)
            if portfolio_vol(scaled(m), cov_annual) <= policy.vol_target:
                a = m
            else:
                b = m
        k = a
        w = scaled(k)
        if portfolio_vol(w, cov_annual) > policy.vol_target + 1e-12:
            k, w = 0.0, scaled(0.0)  # fail safe: all cash

    w = np.clip(w, 0.0, None)
    w /= w.sum()
    final_class = {c: float(sum(w[j] for j, inst in enumerate(universe) if inst.asset_class is c))
                   for c in ASSET_CLASSES}
    return AllocationResult(
        weights=w,
        class_weights=final_class,
        ex_ante_vol=portfolio_vol(w, cov_annual),
        vol_scale=k,
        illiquid_scaled=illiquid_scaled,
    )


def needs_rebalance(
    current: np.ndarray,
    target: np.ndarray,
    abs_band: float = 0.05,
    rel_band: float = 0.25,
    rel_min_target: float = 0.05,
) -> bool:
    """Drift trigger: any |Δw| > abs_band, or |Δw|/w* > rel_band for targets ≥ rel_min_target."""
    d = np.abs(np.asarray(current) - np.asarray(target))
    if (d > abs_band).any():
        return True
    big = np.asarray(target) >= rel_min_target
    return bool((d[big] > rel_band * np.asarray(target)[big]).any())
