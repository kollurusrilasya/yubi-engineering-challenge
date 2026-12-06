"""Orchestrator — wires the agents onto the bus and runs the daily clock.

Daily cycle (day d = 0 … horizon−1), deterministic order:
  1. Client cash flows (every ``cashflows.every_days``): contributions credited,
     withdrawals booked as pending liabilities (capped at 10% of NAV per request).
  2. DayStart → MarketData → MarketSnapshot → Risk → RiskState(s) → Strategy →
     OrderBatch → Compliance → ApprovedOrder / Rejection → Execution → Fill.
  3. Pending withdrawals paid from settlement cash.
  4. Record NAV_net (assets − pending withdrawals) at the close.

The orchestrator is not an agent: it makes no investment decisions.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from apms.agents.bus import MessageBus
from apms.agents.compliance import ComplianceAgent
from apms.agents.execution import ExecutionAgent
from apms.agents.market_data import MarketDataAgent
from apms.agents.messages import (
    AgentEvent,
    ApprovedOrder,
    CashFlow,
    DayStart,
    Fill,
    MarketSnapshot,
    OrderBatch,
    Rejection,
    RiskState,
)
from apms.agents.risk import RiskAgent
from apms.agents.strategy import StrategyAgent
from apms.agents.suitability import SuitabilityAgent
from apms.compliance.signing import ApprovalSigner
from apms.config import AppConfig
from apms.domain.account import Account
from apms.domain.models import ClientProfile
from apms.finance.costs import CostModel
from apms.ledger.audit import AuditLog
from apms.ledger.ledger import Ledger
from apms.market.generator import MarketPath

MAX_WITHDRAWAL_FRACTION = 0.10


@dataclass
class SimulationResult:
    client_ids: list[str]
    nav_paise: np.ndarray              # (H+1, C): row 0 = initial capital, row d+1 = close of day d
    flows_paise: np.ndarray            # (H, C): flow at start of day d
    ex_ante_vol: np.ndarray            # (H, C)
    drawdown: np.ndarray               # (H, C)
    derisk: np.ndarray                 # (H, C) bool
    excursions: np.ndarray             # (H, C) number of limits in passive excursion
    regimes: np.ndarray                # (H,)
    fills: list[Fill]
    rejections: list[Rejection]
    events: list[AgentEvent]
    audit: AuditLog
    ledger: Ledger
    bus_stats: dict = field(default_factory=dict)
    agent_stats: dict = field(default_factory=dict)
    timings: dict = field(default_factory=dict)


class AuditRecorder:
    """Bus tap: writes every decision-relevant message to the hash-chained audit log."""

    def __init__(self, audit: AuditLog):
        self.audit = audit
        self.fills: list[Fill] = []
        self.rejections: list[Rejection] = []
        self.events: list[AgentEvent] = []

    def __call__(self, m, source: str = "orchestrator", allowed: bool = True) -> None:
        a = self.audit
        if not allowed:
            a.append(getattr(m, "day", -1) if isinstance(getattr(m, "day", None), int) else -1,
                     "SPOOF_BLOCKED", "bus", {"source": source, "type": type(m).__name__})
            return
        if isinstance(m, MarketSnapshot):
            # The market data each decision was based on is part of the audit trail.
            a.append(m.day, "MARKET", "market_data", {
                "prices": {k: repr(v) for k, v in m.prices.items()},
                "tradeable": sorted(m.tradeable),
                "adv_paise": {k: repr(v) for k, v in m.adv_paise.items()},
                "invalid": m.invalid_reasons})
        elif isinstance(m, RiskState):
            if m.mode_changed:
                a.append(m.day, "RISK_MODE", "risk", {"client": m.client_id, "mode": m.mode.value,
                                                      "drawdown": repr(m.drawdown)})
        elif isinstance(m, OrderBatch):
            for i in m.intents:
                a.append(m.day, "INTENT", "strategy", {
                    "intent_id": i.intent_id, "client": i.client_id, "instrument": i.instrument_id,
                    "side": i.side.value, "qty_micro": i.qty_micro, "trigger": m.trigger})
        elif isinstance(m, ApprovedOrder):
            a.append(m.intent.day, "APPROVED", "compliance", {
                "intent_id": m.intent.intent_id, "approval_id": m.approval_id,
                "expected_version": m.expected_ledger_version, "ruleset": m.ruleset_version,
                "est_cost_paise": m.est_cost_paise})
        elif isinstance(m, Rejection):
            self.rejections.append(m)
            a.append(m.intent.day, "REJECTED", m.stage, {
                "intent_id": m.intent.intent_id, "client": m.intent.client_id,
                "instrument": m.intent.instrument_id, "side": m.intent.side.value,
                "codes": list(m.codes), "detail": m.detail})
        elif isinstance(m, Fill):
            self.fills.append(m)
            a.append(m.day, "FILL", "execution", {
                "approval_id": m.approval_id, "intent_id": m.intent_id, "client": m.client_id,
                "instrument": m.instrument_id, "side": m.side.value, "qty_micro": m.qty_micro,
                "price": repr(m.price), "notional_paise": m.notional_paise, "cost_paise": m.cost_paise})
        elif isinstance(m, CashFlow):
            a.append(m.day, "CASHFLOW", "orchestrator", {"client": m.client_id, "amount_paise": m.amount_paise})
        elif isinstance(m, AgentEvent):
            self.events.append(m)
            a.append(m.day, m.kind, m.agent, {"client": m.client_id, "detail": m.detail})


def run_simulation(
    cfg: AppConfig,
    profiles: Sequence[ClientProfile],
    market: MarketPath,
    feed: np.ndarray | None = None,
    strategy_cls: type = StrategyAgent,
    signer_key: bytes | None = None,
) -> SimulationResult:
    t0 = time.perf_counter()
    costs = cfg.market["costs"]
    cost_model = CostModel(float(costs["commission_bps"]), float(costs["impact_coefficient"]))
    signer = ApprovalSigner(signer_key)

    ledger = Ledger([Account(p.client_id, p.initial_cash_paise) for p in profiles])
    reader = ledger.reader()
    audit = AuditLog()
    bus = MessageBus()
    recorder = AuditRecorder(audit)
    bus.tap(recorder)

    suit = SuitabilityAgent(cfg, profiles)
    for cid, reason in suit.frozen.items():
        ledger.freeze(cid, reason)
    mkt = MarketDataAgent(market, feed=feed)
    risk = RiskAgent(cfg, reader, suit, cost_model)
    strat = strategy_cls(cfg, reader, suit, cost_model)
    comp = ComplianceAgent(cfg, reader, suit, cost_model, signer)
    exe = ExecutionAgent(cfg, ledger, cost_model, signer)

    # Subscription order matters only for determinism; caches first, then actors.
    bus.subscribe(DayStart, mkt.name, mkt.on_day)
    bus.subscribe(MarketSnapshot, strat.name, strat.on_snapshot)
    bus.subscribe(MarketSnapshot, comp.name, comp.on_snapshot)
    bus.subscribe(MarketSnapshot, exe.name, exe.on_snapshot)
    bus.subscribe(MarketSnapshot, risk.name, risk.on_snapshot)
    bus.subscribe(CashFlow, risk.name, risk.on_cashflow)
    bus.subscribe(RiskState, comp.name, comp.on_risk_state)
    bus.subscribe(RiskState, strat.name, strat.on_risk_state)
    bus.subscribe(OrderBatch, comp.name, comp.on_batch)
    bus.subscribe(ApprovedOrder, exe.name, exe.on_approved)

    # Who may publish what (separation of duties enforced by the bus).
    bus.restrict(DayStart, {"orchestrator"})
    bus.restrict(CashFlow, {"orchestrator"})
    bus.restrict(MarketSnapshot, {mkt.name})
    bus.restrict(RiskState, {risk.name})
    bus.restrict(OrderBatch, {strat.name})
    bus.restrict(ApprovedOrder, {comp.name})
    bus.restrict(Fill, {exe.name})
    bus.restrict(Rejection, {comp.name, exe.name})
    bus.restrict(AgentEvent, {suit.name, risk.name, strat.name, "orchestrator"})

    audit.append(0, "RISK_MODEL_INIT", "market_data", {
        "lambda": repr(mkt.ewma.lam), "periods_per_year": mkt.ewma.ppy,
        # .tolist() yields Python floats: repr(np.float64) is "np.float64(...)" (unparseable)
        "daily_cov": [[repr(x) for x in row] for row in mkt.ewma.daily().tolist()]})
    for ev in suit.events:
        bus.publish(ev, source=suit.name)
    bus.drain()

    H, C = market.horizon, len(profiles)
    ids = [p.client_id for p in profiles]
    col = {cid: j for j, cid in enumerate(ids)}
    nav = np.zeros((H + 1, C), dtype=np.int64)
    nav[0] = [p.initial_cash_paise for p in profiles]
    flows = np.zeros((H, C), dtype=np.int64)
    vol = np.zeros((H, C))
    dd = np.zeros((H, C))
    derisk = np.zeros((H, C), dtype=bool)
    exc = np.zeros((H, C), dtype=np.int16)
    every = int(cfg.agents["cashflows"]["every_days"])
    by_id = {p.client_id: p for p in profiles}

    def capture(rs: RiskState) -> None:
        j = col[rs.client_id]
        vol[rs.day, j], dd[rs.day, j] = rs.ex_ante_vol, rs.drawdown
        derisk[rs.day, j] = rs.mode.value == "DE_RISK"
        exc[rs.day, j] = len(rs.excursions)
    bus.subscribe(RiskState, "recorder", capture)

    last_prices = None
    for d in range(H):
        # 1. cash flows ------------------------------------------------------
        if d > 0 and d % every == 0 and last_prices is not None:
            for cid in ids:
                v = ledger.view(cid)
                f = by_id[cid].monthly_flow_paise
                if v.frozen or f == 0:
                    continue
                if f > 0:
                    ledger.deposit(cid, f)
                    amt = f
                else:
                    nav_net = v.nav_paise(last_prices) - v.pending_withdrawal_paise
                    amt = -min(-f, int(MAX_WITHDRAWAL_FRACTION * max(nav_net, 0)))
                    if amt == 0:
                        continue
                    ledger.request_withdrawal(cid, -amt)
                flows[d, col[cid]] = amt
                bus.publish(CashFlow(cid, d, amt), source="orchestrator")
        # 2. agent cycle -----------------------------------------------------
        bus.publish(DayStart(d), source="orchestrator")
        bus.drain()
        snap_prices = strat.snapshot.prices
        last_prices = snap_prices
        # 3-4. settle withdrawals, record NAV --------------------------------
        for cid in ids:
            paid = ledger.settle_withdrawal(cid)
            if paid:
                audit.append(d, "WITHDRAWAL_PAID", "orchestrator", {"client": cid, "amount_paise": paid})
            v = ledger.view(cid)
            nav[d + 1, col[cid]] = v.nav_paise(snap_prices) - v.pending_withdrawal_paise

    elapsed = time.perf_counter() - t0
    return SimulationResult(
        client_ids=ids, nav_paise=nav, flows_paise=flows, ex_ante_vol=vol, drawdown=dd,
        derisk=derisk, excursions=exc,
        regimes=market.regimes[market.burn_in: market.burn_in + H].copy(),
        fills=recorder.fills, rejections=recorder.rejections, events=recorder.events,
        audit=audit, ledger=ledger,
        bus_stats={"published": dict(bus.published), "delivered": dict(bus.delivered), "blocked": dict(bus.blocked)},
        agent_stats={
            "compliance": {"approved": comp.approved, "rejected": comp.rejected,
                           "by_code": dict(comp.rejections_by_code)},
            "execution": {"fills": exe.fills, "refused": exe.refused},
            "strategy": {"triggers": dict(strat.trigger_counts)},
            "risk": {"excursion_days": dict(risk.excursion_days)},
            "market_data": {"days_with_invalid_prices": mkt.invalid_days},
            "suitability": {"frozen": dict(suit.frozen)},
        },
        timings={"total_s": elapsed, "per_day_ms": 1000 * elapsed / max(H, 1)},
    )
