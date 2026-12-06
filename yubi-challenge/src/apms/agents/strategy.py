"""StrategyAgent — decides target portfolios and PROPOSES orders.

It has a read-only ledger view and no reference to the ExecutionAgent or the
writable Ledger, so the only thing it can produce is an ``OrderBatch`` for the
ComplianceAgent to evaluate.

Rebalance triggers (any one): first day (initial investment), monthly calendar,
risk-mode change, a passive limit excursion, a pending withdrawal not covered by
settlement cash, or drift beyond the bands relative to the last target.

Order construction
* Targets use ``target_buffer`` × the hard caps (soft target vs hard limit), and
  in DE_RISK mode a reduced volatility target.
* Investable NAV = NAV − pending withdrawals; the withdrawal stays in settlement cash.
* Trades smaller than max(min_trade_paise, min_trade_frac × NAV) are skipped,
  except full exits from instruments whose target is zero.
* Each order is capped at ``liquidity_buffer`` × the ADV participation limit;
  large changes in illiquid assets are therefore spread over several days.
* Sells first; buys are then scaled so their notional + estimated cost fits the
  settlement cash available after the sells and the withdrawal reserve.
"""

from __future__ import annotations

import dataclasses
import math

import numpy as np

from apms.agents.messages import (
    AgentEvent,
    MarketSnapshot,
    OrderBatch,
    OrderIntent,
    RiskMode,
    RiskState,
    Side,
)
from apms.agents.suitability import SuitabilityAgent
from apms.config import AppConfig
from apms.domain.models import CASH_INSTRUMENT_ID, AssetClass
from apms.domain.money import notional_paise, qty_for_notional
from apms.finance.allocation import InfeasibleAllocationError, needs_rebalance, target_weights
from apms.finance.costs import CostModel
from apms.ledger.ledger import LedgerReader


class StrategyAgent:
    name = "strategy"
    # None = every trigger (the full agent). Baselines restrict this set; they still
    # route every order through the same compliance gate.
    allowed_triggers: frozenset[str] | None = None

    def __init__(self, cfg: AppConfig, ledger: LedgerReader, suitability: SuitabilityAgent,
                 cost_model: CostModel):
        self.cfg = cfg
        self.ledger = ledger
        self.suit = suitability
        self.cost_model = cost_model
        s = cfg.agents["strategy"]
        self.every = int(s["rebalance_every_days"])
        self.abs_band, self.rel_band = float(s["drift_abs_band"]), float(s["drift_rel_band"])
        self.min_trade_paise, self.min_trade_frac = int(s["min_trade_paise"]), float(s["min_trade_frac"])
        self.buffer = float(s["target_buffer"])
        self.liq = float(s["liquidity_buffer"]) * float(cfg.agents["compliance"]["max_adv_participation"])
        self.derisk_mult = float(cfg.agents["risk"]["derisk_vol_multiplier"])
        self.ids = cfg.instrument_ids
        self.inst = {i.id: i for i in cfg.universe}
        self.snapshot: MarketSnapshot | None = None
        self.targets: dict[str, np.ndarray] = {}
        self.trigger_counts: dict[str, int] = {}

    def on_snapshot(self, snap: MarketSnapshot) -> None:
        self.snapshot = snap

    # ------------------------------------------------------------------
    def _soft_policy(self, cid: str, mode: RiskMode):
        pol = self.suit.policy(cid)
        vt = pol.vol_target * (self.derisk_mult if mode is RiskMode.DE_RISK else 1.0)
        return dataclasses.replace(
            pol,
            instrument_cap={k: v * self.buffer if k != CASH_INSTRUMENT_ID else v
                            for k, v in pol.instrument_cap.items()},
            class_max={c: v * self.buffer if c is not AssetClass.CASH else v
                       for c, v in pol.class_max.items()},
            max_illiquid_weight=pol.max_illiquid_weight * self.buffer,
            min_cash_weight=min(0.99, pol.min_cash_weight / self.buffer),
            vol_target=vt,
        )

    def on_risk_state(self, rs: RiskState) -> list:
        snap = self.snapshot
        view = self.ledger.view(rs.client_id)
        if snap is None or view.frozen or self.suit.policy(rs.client_id) is None:
            return []
        prices = snap.prices
        nav = view.nav_paise(prices)
        if nav <= 0:
            return []
        cur_w = np.array([notional_paise(view.positions.get(i, 0), prices[i]) / nav for i in self.ids])

        # Candidate triggers in priority order; the first one this variant allows fires.
        candidates: list[str] = []
        if rs.day == 0 or rs.client_id not in self.targets:
            candidates.append("initial")
        else:
            if rs.mode_changed:
                candidates.append("risk_mode")
            if rs.excursions:
                candidates.append("excursion")
            if view.pending_withdrawal_paise > view.cash_paise:
                candidates.append("withdrawal")
            if rs.day % self.every == 0:
                candidates.append("calendar")
            if needs_rebalance(cur_w, self.targets[rs.client_id], self.abs_band, self.rel_band):
                candidates.append("drift")
        trigger = next((t for t in candidates
                        if self.allowed_triggers is None or t in self.allowed_triggers), None)
        if trigger is None:
            return []

        nav_eff = nav - view.pending_withdrawal_paise
        if nav_eff <= 0:
            return []
        try:
            alloc = target_weights(self._soft_policy(rs.client_id, rs.mode), self.cfg.universe,
                                   snap.cov_annual, nav_eff)
        except InfeasibleAllocationError as exc:
            return [AgentEvent(self.name, rs.day, rs.client_id, "ALLOCATION_INFEASIBLE", str(exc))]
        self.targets[rs.client_id] = alloc.weights
        self.trigger_counts[trigger] = self.trigger_counts.get(trigger, 0) + 1

        intents = self._orders(rs, view, alloc.weights, nav, nav_eff, snap)
        if not intents:
            return []
        return [OrderBatch(rs.client_id, rs.day, tuple(intents), trigger)]

    # ------------------------------------------------------------------
    def _orders(self, rs, view, w_target, nav, nav_eff, snap) -> list[OrderIntent]:
        prices = snap.prices
        min_trade = max(self.min_trade_paise, int(self.min_trade_frac * nav))
        sells, buys = [], []
        overweight: dict[str, float] = {}
        for k, iid in enumerate(self.ids):
            if iid not in snap.tradeable:
                continue
            p = prices[iid]
            held = view.positions.get(iid, 0)
            cur = notional_paise(held, p) if held else 0
            desired = int(w_target[k] * nav_eff)
            delta = desired - cur
            cap = int(self.liq * snap.adv_paise[iid])
            if delta < 0 and held:
                full_exit = w_target[k] == 0.0
                if -delta < min_trade and not full_exit:
                    continue
                q = held if full_exit else min(held, qty_for_notional(-delta, p))
                q = min(q, qty_for_notional(cap, p))
                if q > 0:
                    sells.append((iid, q))
                    overweight[iid] = cur / nav - w_target[k] * nav_eff / nav
            elif delta >= min_trade:
                q = qty_for_notional(min(delta, cap), p)
                if q > 0:
                    buys.append((iid, q))

        # In DE_RISK compliance (R11) allows only sells and cash buys. Proposing anything
        # else is a guaranteed rejection, repeated every day (DEVELOPMENT_LOG B10).
        if rs.mode is RiskMode.DE_RISK:
            buys = [(i, q) for i, q in buys if i == CASH_INSTRUMENT_ID]

        # Cure first: the most overweight position is sold first. Selling anything
        # else first would pay a cost that slightly RAISES the over-cap weight, which
        # compliance (correctly) rejects as worsening an excursion (DEVELOPMENT_LOG B5).
        sells.sort(key=lambda s: (-overweight[s[0]], s[0]))

        def cost(iid, q):
            n = notional_paise(q, prices[iid])
            return n, self.cost_model.cost_paise(n, self.inst[iid].half_spread_bps,
                                                 snap.adv_paise[iid], snap.daily_vol[iid])

        cash = view.cash_paise
        for iid, q in sells:
            n, c = cost(iid, q)
            cash += n - c
        budget = cash - view.pending_withdrawal_paise
        for _ in range(4):                                  # scale buys to fit the budget
            total = sum(sum(cost(i, q)) for i, q in buys)
            if total <= budget:
                break
            s = max(0.0, budget / total) * 0.999 if total > 0 else 0.0
            buys = [(i, math.floor(q * s)) for i, q in buys]
            buys = [(i, q) for i, q in buys if q > 0]
        else:
            buys = []

        out = []
        for iid, q in sells:
            out.append(OrderIntent(f"{rs.client_id}-{rs.day}-{iid}-SELL", rs.client_id, rs.day,
                                   iid, Side.SELL, q, "rebalance"))
        for iid, q in buys:
            out.append(OrderIntent(f"{rs.client_id}-{rs.day}-{iid}-BUY", rs.client_id, rs.day,
                                   iid, Side.BUY, q, "rebalance"))
        return out
