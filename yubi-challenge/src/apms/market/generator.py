"""Seeded synthetic market generator (regime-switching, fat-tailed, with a yield curve).

Model (Δt = 1/252)
------------------
Regime s_t ∈ {0 = calm, 1 = stress}: 2-state Markov chain.

Equity factor:       f_t = σ_f(s)·√Δt · z_t,   z_t ~ Student-t(ν) / sqrt(ν/(ν−2))   (unit variance)
Equity-like asset i: r_it = (α_i + β_i(s)·μ_f(s))·Δt + β_i(s)·f_t + σ_idio,i·√Δt·ε_it  [+ jump]
Short / long yields: OU processes with correlated normal shocks; σ larger in stress.
Credit spreads:      OU with regime-dependent mean and vol; shocks correlated with −z_t.
Bond index i:        r_it = Y_{t−1}Δt − D_i ΔY_t + ½ C_i ΔY_t² + σ_idio,i·√Δt·ε_it,  Y = curve + spread
Cash:                r_t  = y_short,t−1 · Δt
Price:               P_t = P_{t−1} · (1 + r_t),  r_t floored at −95 %.

The first ``burn_in_days`` rows are history the agents may use for warm-up; the
evaluation period starts at index ``burn_in``. The output is fully determined by
(seed, config, numpy version).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from apms.domain.models import Instrument
from apms.finance.bonds import bond_return, ou_step

CALM, STRESS = 0, 1
RETURN_FLOOR = -0.95


@dataclass(frozen=True)
class MarketPath:
    """Synthetic market history. Row t of ``returns`` takes prices[t] → prices[t+1]."""

    instrument_ids: tuple[str, ...]
    prices: np.ndarray       # (T+1, N)
    returns: np.ndarray      # (T, N)
    regimes: np.ndarray      # (T,)   regime in force during day t
    adv_inr: np.ndarray      # (T, N) average daily traded value on day t
    short_yield: np.ndarray  # (T+1,)
    long_yield: np.ndarray   # (T+1,)
    burn_in: int
    seed: int

    @property
    def n_days(self) -> int:
        return self.returns.shape[0]

    @property
    def horizon(self) -> int:
        return self.n_days - self.burn_in


def _p(inst: Instrument, key: str, default: Any = None) -> Any:
    v = inst.params.get(key, default)
    if v is None:
        raise ValueError(f"{inst.id}: missing model parameter '{key}'")
    return v


def generate_market(
    universe: Sequence[Instrument],
    market_cfg: dict[str, Any],
    seed: int,
    horizon_days: int | None = None,
    burn_in_days: int | None = None,
    forced_regimes: np.ndarray | None = None,
) -> MarketPath:
    sim = market_cfg["simulation"]
    ppy = int(sim["trading_days_per_year"])
    dt = 1.0 / ppy
    burn = int(sim["burn_in_days"] if burn_in_days is None else burn_in_days)
    horizon = int(sim["horizon_days"] if horizon_days is None else horizon_days)
    T, N = burn + horizon, len(universe)
    if T < 2:
        raise ValueError("need at least two days")
    if forced_regimes is not None and len(forced_regimes) != T:
        raise ValueError("forced_regimes must have length burn_in + horizon")

    rg, fc, rt, sp = market_cfg["regime"], market_cfg["factor"], market_cfg["rates"], market_cfg["spreads"]
    adv_stress = float(market_cfg["liquidity"]["stress_adv_multiplier"])
    nu = float(fc["t_dof"])
    t_scale = np.sqrt(nu / (nu - 2.0))
    rho_sl = float(rt["rho_short_long"])
    rho_sf = float(sp["rho_spread_factor"])

    rng = np.random.Generator(np.random.PCG64(seed))

    prices = np.empty((T + 1, N))
    prices[0] = 100.0
    returns = np.empty((T, N))
    regimes = np.empty(T, dtype=np.int8)
    adv = np.empty((T, N))
    ys = np.empty(T + 1)
    yl = np.empty(T + 1)
    ys[0], yl[0] = rt["short"]["y0"], rt["long"]["y0"]
    spreads = {"none": 0.0, "aaa": float(sp["aaa"]["s0"]), "hy": float(sp["hy"]["s0"])}
    base_adv = np.array([i.adv_inr for i in universe])

    state = CALM
    for t in range(T):
        # --- regime --------------------------------------------------------
        u = rng.random()
        if state == CALM and u < rg["p_calm_to_stress"]:
            state = STRESS
        elif state == STRESS and u < rg["p_stress_to_calm"]:
            state = CALM
        if forced_regimes is not None:
            state = int(forced_regimes[t])
        regimes[t] = state
        tag = "stress" if state == STRESS else "calm"

        # --- shocks (fixed draw order => reproducible) -----------------------
        z_f = rng.standard_t(nu) / t_scale
        e_rates = rng.standard_normal(2)
        e_spread = rng.standard_normal(2)
        eps = rng.standard_normal(N)
        u_jump = rng.random(N)

        # --- factor --------------------------------------------------------
        mu_f = fc[f"mu_{tag}"]
        f = fc[f"vol_{tag}"] * np.sqrt(dt) * z_f

        # --- rates and spreads ----------------------------------------------
        e_s = e_rates[0]
        e_l = rho_sl * e_rates[0] + np.sqrt(1 - rho_sl**2) * e_rates[1]
        ys[t + 1] = max(0.001, ou_step(ys[t], rt["short"]["theta"], rt["short"]["kappa"],
                                       rt["short"][f"sigma_{tag}"], dt, e_s))
        yl[t + 1] = max(0.001, ou_step(yl[t], rt["long"]["theta"], rt["long"]["kappa"],
                                       rt["long"][f"sigma_{tag}"], dt, e_l))
        old_spreads = dict(spreads)
        for k, name in enumerate(("aaa", "hy")):
            c = sp[name]
            shock = rho_sf * z_f + np.sqrt(1 - rho_sf**2) * e_spread[k]
            spreads[name] = max(0.0, ou_step(spreads[name], c[f"theta_{tag}"], c["kappa"],
                                             c[f"sigma_{tag}"], dt, shock))

        # --- instrument returns -----------------------------------------------
        for i, inst in enumerate(universe):
            if inst.model == "cash":
                r = ys[t] * dt
            elif inst.model == "bond":
                curve = _p(inst, "curve")
                spr = _p(inst, "spread")
                y_prev = (ys[t] if curve == "short" else yl[t]) + old_spreads[spr]
                y_new = (ys[t + 1] if curve == "short" else yl[t + 1]) + spreads[spr]
                r = bond_return(y_prev, y_new, float(_p(inst, "duration")),
                                float(_p(inst, "convexity")), dt)
                r += float(_p(inst, "idio_vol", 0.0)) * np.sqrt(dt) * eps[i]
            else:  # equity-like
                beta = float(inst.params.get("beta_stress", _p(inst, "beta"))) if state == STRESS \
                    else float(_p(inst, "beta"))
                r = (float(_p(inst, "alpha", 0.0)) + beta * mu_f) * dt + beta * f
                r += float(_p(inst, "idio_vol", 0.0)) * np.sqrt(dt) * eps[i]
                if u_jump[i] < float(inst.params.get("jump_prob", 0.0)):
                    r += float(inst.params.get("jump_size", 0.0))
            returns[t, i] = max(RETURN_FLOOR, r)

        prices[t + 1] = prices[t] * (1.0 + returns[t])
        adv[t] = base_adv * (adv_stress if state == STRESS else 1.0)

    return MarketPath(
        instrument_ids=tuple(i.id for i in universe),
        prices=prices,
        returns=returns,
        regimes=regimes,
        adv_inr=adv,
        short_yield=ys,
        long_yield=yl,
        burn_in=burn,
        seed=seed,
    )
