"""RiskAgent — owns per-account risk state.

Each day, for every account, it:
* values the account (NAV_net = assets − pending withdrawals);
* updates a flow-adjusted wealth index  I_t = I_{t−1} · NAV_t / (NAV_{t−1} + F_t)
  so contributions/withdrawals don't masquerade as gains or drawdowns;
* computes drawdown on that index and switches mode with hysteresis:
      NORMAL  → DE_RISK  when DD > drawdown_limit
      DE_RISK → NORMAL   when DD < hysteresis × drawdown_limit
* detects passive limit excursions (limits exceeded by price drift alone),
  using the same rule functions as the ComplianceAgent;
* publishes a ``RiskState`` per account.
"""

from __future__ import annotations

from collections import defaultdict

from apms.agents.messages import AgentEvent, CashFlow, MarketSnapshot, RiskMode, RiskState
from apms.agents.suitability import SuitabilityAgent
from apms.compliance.rules import (
    RuleContext,
    ShadowPortfolio,
    active_excursions,
    exposures,
    limit_violations,
)
from apms.config import AppConfig
from apms.finance.costs import CostModel
from apms.ledger.ledger import LedgerReader


class RiskAgent:
    name = "risk"

    def __init__(self, cfg: AppConfig, ledger: LedgerReader, suitability: SuitabilityAgent,
                 cost_model: CostModel):
        self.cfg = cfg
        self.ledger = ledger
        self.suit = suitability
        self.cost_model = cost_model
        a = cfg.agents
        self.hysteresis = float(a["risk"]["derisk_hysteresis"])
        self.cooldown = int(a["risk"]["derisk_cooldown_days"])
        self.derisk_since: dict[str, int] = {}
        self.hwm_resets = 0
        self.max_part = float(a["compliance"]["max_adv_participation"])
        self.tol = float(a["compliance"]["weight_tolerance"])
        self.mode: dict[str, RiskMode] = defaultdict(lambda: RiskMode.NORMAL)
        self.index: dict[str, float] = {}
        self.peak: dict[str, float] = {}
        self.prev_nav: dict[str, int] = {}
        self._flows: dict[str, int] = defaultdict(int)
        self.excursion_days: dict[str, int] = defaultdict(int)

    def on_cashflow(self, msg: CashFlow) -> None:
        self._flows[msg.client_id] += msg.amount_paise

    def on_snapshot(self, snap: MarketSnapshot) -> list:
        out: list = []
        for cid in self.ledger.client_ids:
            view = self.ledger.view(cid)
            pol = self.suit.policy(cid)
            if view.frozen or pol is None:
                continue
            nav_net = view.nav_paise(snap.prices) - view.pending_withdrawal_paise
            flow = self._flows.pop(cid, 0)
            if cid not in self.index:
                self.index[cid], self.peak[cid] = 1.0, 1.0
            else:
                base = self.prev_nav[cid] + flow
                if base > 0 and nav_net > 0:
                    self.index[cid] *= nav_net / base
            self.prev_nav[cid] = nav_net
            self.peak[cid] = max(self.peak[cid], self.index[cid])
            dd = 1.0 - self.index[cid] / self.peak[cid]

            old = self.mode[cid]
            if old is RiskMode.NORMAL and dd > pol.drawdown_limit:
                new = RiskMode.DE_RISK
                self.derisk_since[cid] = snap.day
            elif old is RiskMode.DE_RISK and dd < self.hysteresis * pol.drawdown_limit:
                new = RiskMode.NORMAL
            elif (old is RiskMode.DE_RISK and snap.day - self.derisk_since[cid] >= self.cooldown
                  and dd <= pol.drawdown_limit):
                # Cool-down re-entry: the drawdown is back inside the limit; start a fresh
                # high-water mark so the client is not defensive for the rest of the horizon.
                new = RiskMode.NORMAL
                self.peak[cid] = self.index[cid]
                dd = 0.0
                self.hwm_resets += 1
            else:
                new = old
            self.mode[cid] = new

            ctx = RuleContext(self.cfg.universe, snap.instrument_ids, pol, snap.prices, snap.tradeable,
                              snap.cov_annual, snap.daily_vol, snap.adv_paise, self.cost_model,
                              self.max_part, self.tol, new)
            shadow = ShadowPortfolio(view.cash_paise, dict(view.positions), view.pending_withdrawal_paise)
            e = exposures(shadow, ctx)
            exc = active_excursions(limit_violations(e, shadow, ctx), self.tol) if snap.day > 0 else ()
            if exc:
                self.excursion_days[cid] += 1
            if new is not old:
                out.append(AgentEvent(self.name, snap.day, cid, "MODE_CHANGE",
                                      f"{old.value} -> {new.value} at drawdown {dd:.2%}"))
            out.append(RiskState(cid, snap.day, new, nav_net, dd, e.vol, exc, new is not old))
        return out
