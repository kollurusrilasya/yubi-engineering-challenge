"""ComplianceAgent — the pre-trade gate. Authorises, never trades.

For each ``OrderBatch`` it builds a shadow copy of the account and evaluates the
intents IN ORDER (sells first) with ``compliance.rules.evaluate_order``. Each
approved intent updates the shadow, so the next intent is checked against the
projected post-trade portfolio.

Every approval is HMAC-signed and bound to the exact ledger version it expects
when it executes: the i-th approval in a batch expects version v0 + i, because
each earlier approved order bumps the version by exactly one. If anything else
changes the account first, Execution refuses the stale approval.
"""

from __future__ import annotations

from collections import defaultdict

from apms.agents.messages import (
    ApprovedOrder,
    MarketSnapshot,
    OrderBatch,
    Rejection,
    RiskMode,
    RiskState,
)
from apms.agents.suitability import SuitabilityAgent
from apms.compliance.rules import RuleContext, ShadowPortfolio, evaluate_order
from apms.compliance.signing import ApprovalSigner
from apms.config import AppConfig
from apms.finance.costs import CostModel
from apms.ledger.ledger import LedgerReader


class ComplianceAgent:
    name = "compliance"

    def __init__(self, cfg: AppConfig, ledger: LedgerReader, suitability: SuitabilityAgent,
                 cost_model: CostModel, signer: ApprovalSigner):
        self.cfg = cfg
        self.ledger = ledger
        self.suit = suitability
        self.cost_model = cost_model
        self.signer = signer
        c = cfg.agents["compliance"]
        self.ruleset = str(c["ruleset_version"])
        self.max_part = float(c["max_adv_participation"])
        self.tol = float(c["weight_tolerance"])
        self.snapshot: MarketSnapshot | None = None
        self.mode: dict[str, RiskMode] = defaultdict(lambda: RiskMode.NORMAL)
        self.seen: set = set()
        self.approved = 0
        self.rejected = 0
        self.rejections_by_code: dict[str, int] = defaultdict(int)

    def on_snapshot(self, snap: MarketSnapshot) -> None:
        self.snapshot = snap

    def on_risk_state(self, rs: RiskState) -> None:
        self.mode[rs.client_id] = rs.mode

    def _reject(self, intent, codes, detail) -> Rejection:
        self.rejected += 1
        for c in codes:
            self.rejections_by_code[c] += 1
        return Rejection(intent, tuple(codes), detail, "compliance")

    def on_batch(self, batch: OrderBatch) -> list:
        snap = self.snapshot
        out: list = []
        pol = self.suit.policy(batch.client_id)
        if snap is None or pol is None or batch.day != snap.day:
            return [self._reject(i, ("R01_VALID",), "no policy or stale batch") for i in batch.intents]
        view = self.ledger.view(batch.client_id)
        ctx = RuleContext(self.cfg.universe, snap.instrument_ids, pol, snap.prices, snap.tradeable,
                          snap.cov_annual, snap.daily_vol, snap.adv_paise, self.cost_model,
                          self.max_part, self.tol, self.mode[batch.client_id])
        shadow = ShadowPortfolio(view.cash_paise, dict(view.positions), view.pending_withdrawal_paise)
        n_approved = 0
        for intent in batch.intents:
            ev = evaluate_order(intent, shadow, ctx, batch.client_id, batch.day, view.frozen, self.seen)
            if not ev.approved:
                out.append(self._reject(intent, ev.codes, ev.detail))
                continue
            version = view.version + n_approved
            approval_id = f"A-{intent.intent_id}"
            price = snap.prices[intent.instrument_id]
            sig = self.signer.sign(intent, approval_id, version, self.ruleset, price, ev.est_cost_paise)
            out.append(ApprovedOrder(intent, approval_id, version, self.ruleset, price,
                                     ev.est_cost_paise, sig))
            n_approved += 1
            self.approved += 1
        return out
