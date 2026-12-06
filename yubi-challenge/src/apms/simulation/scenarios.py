"""Stress scenarios. Each builder returns ``(market, feed)``:

* ``market`` – a MarketPath (possibly with forced regimes / reduced liquidity),
* ``feed``   – the price matrix the MarketDataAgent actually receives (the
               scenario's shocks and data corruption are applied here).

All shocks are applied to evaluation-day indices (day 0 = first managed day) and
are deterministic given ``seed``. Data is SYNTHETIC.

base               unmodified generator output
crisis             200 days of forced stress regime + a further −25% step in equity-like assets on day 80
rate_shock         +300 bp parallel shift in bond yields over days 100–102 (duration/convexity repricing)
flash_crash        −15% one-day gap in equity-like assets on day 200, 5% recovery next day, rest persists
liquidity_freeze   traded volume ÷ 10 for days 150–250, with a −10% step in illiquid assets on day 150
corrupt_feed       ~1% of evaluation-period price cells replaced with NaN / ≤0 / inf / 3× values
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable

import numpy as np

from apms.config import AppConfig
from apms.market.generator import STRESS, MarketPath, generate_market

SCENARIOS = ("base", "crisis", "rate_shock", "flash_crash", "liquidity_freeze", "corrupt_feed")
RATE_SHOCK_BP = 300.0


def _idx(cfg: AppConfig, pred: Callable) -> list[int]:
    return [k for k, i in enumerate(cfg.universe) if pred(i)]


def _equity_like(cfg: AppConfig) -> list[int]:
    return _idx(cfg, lambda i: i.asset_class.value in ("EQUITY", "REAL_ESTATE") or i.id == "CORP_HY")


def _apply_from(feed: np.ndarray, start_row: int, cols: list[int], factor: float) -> None:
    feed[start_row:, cols] *= factor


def build_scenario(cfg: AppConfig, name: str, seed: int, horizon_days: int | None = None
                   ) -> tuple[MarketPath, np.ndarray]:
    if name not in SCENARIOS:
        raise ValueError(f"unknown scenario {name!r}; choose from {SCENARIOS}")
    sim = cfg.market["simulation"]
    burn = int(sim["burn_in_days"])
    H = int(sim["horizon_days"] if horizon_days is None else horizon_days)
    forced = None
    if name == "crisis":
        forced = np.zeros(burn + H, dtype=int)
        forced[burn + 60: burn + min(H, 260)] = STRESS
    market = generate_market(cfg.universe, cfg.market, seed, horizon_days=H, forced_regimes=forced)
    feed = market.prices.copy()
    row = lambda d: burn + d              # the MarketDataAgent reads feed[burn + day] on day `day`

    def day_ok(d: int) -> bool:
        return d < H

    eq = _equity_like(cfg)
    if name == "crisis" and day_ok(80):
        _apply_from(feed, row(80), eq, 0.75)
    elif name == "rate_shock" and day_ok(102):
        bonds = _idx(cfg, lambda i: i.model == "bond")
        for step, d in enumerate((100, 101, 102)):
            dy = RATE_SHOCK_BP / 3 / 1e4
            for k in bonds:
                inst = cfg.universe[k]
                D, C = float(inst.params["duration"]), float(inst.params["convexity"])
                factor = max(0.05, 1.0 - D * dy + 0.5 * C * dy * dy)
                feed[row(d):, k] *= factor
    elif name == "flash_crash" and day_ok(201):
        _apply_from(feed, row(200), eq, 0.85)      # −15% gap
        _apply_from(feed, row(201), eq, 1.05)      # +5% rebound; net level 0.8925 of the original
    elif name == "liquidity_freeze" and day_ok(150):
        adv = market.adv_inr.copy()
        adv[burn + 149: burn + 249] /= 10.0        # day d reads adv row burn + d − 1
        market = dataclasses.replace(market, adv_inr=adv)
        _apply_from(feed, row(150), _idx(cfg, lambda i: i.illiquid), 0.90)
    elif name == "corrupt_feed":
        rng = np.random.default_rng(seed + 17)
        n_cells = int(0.01 * H * feed.shape[1])
        for n in range(n_cells):
            t = burn + 1 + int(rng.integers(0, H - 1))     # days 1..H-1 (day 0 is not validated)
            i = int(rng.integers(0, feed.shape[1]))
            feed[t, i] = (np.nan, -1.0, 0.0, np.inf, feed[t, i] * 3.0)[n % 5]
    return market, feed
