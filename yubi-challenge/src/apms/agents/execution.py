"""ExecutionAgent — the ONLY component that changes holdings.

It accepts ``ApprovedOrder`` messages only, and before touching the ledger it
re-verifies every condition independently:
  E1 HMAC signature valid (order not forged or altered)
  E2 approval not already used (no double execution)
  E3 order is for today, at today's price
  E4 instrument still tradeable
  E5 account version == the version the approval was granted against (no stale approval)
  E6 recomputed cost == approved cost estimate
Then it builds the Fill and asks the Ledger to apply it; the Ledger enforces
cash ≥ 0 and qty ≥ 0 as a final guard. Fills happen at the day's closing price
plus modelled costs (market-on-close assumption).
"""

from __future__ import annotations

from apms.agents.messages import ApprovedOrder, Fill, MarketSnapshot, Rejection
from apms.compliance.signing import ApprovalSigner
from apms.config import AppConfig
from apms.domain.money import notional_paise
from apms.finance.costs import CostModel
from apms.ledger.ledger import Ledger, LedgerInvariantError


class ExecutionAgent:
    name = "execution"

    def __init__(self, cfg: AppConfig, ledger: Ledger, cost_model: CostModel, signer: ApprovalSigner):
        self.ledger = ledger
        self.cost_model = cost_model
        self.signer = signer
        self.inst = {i.id: i for i in cfg.universe}
        self.snapshot: MarketSnapshot | None = None
        self.used_approvals: set[str] = set()
        self.fills = 0
        self.refused = 0

    def on_snapshot(self, snap: MarketSnapshot) -> None:
        self.snapshot = snap

    def _refuse(self, order: ApprovedOrder, code: str, detail: str) -> list:
        self.refused += 1
        return [Rejection(order.intent, (code,), detail, "execution")]

    def on_approved(self, order: ApprovedOrder) -> list:
        if not isinstance(order, ApprovedOrder):
            self.refused += 1
            return []
        if not self.signer.verify(order):
            return self._refuse(order, "E1_SIGNATURE", "invalid approval signature")
        snap, it = self.snapshot, order.intent
        if order.approval_id in self.used_approvals:
            return self._refuse(order, "E2_REPLAY", "approval already used")
        if snap is None or it.day != snap.day or order.price != snap.prices.get(it.instrument_id):
            return self._refuse(order, "E3_STALE_PRICE", "approval not for today's price")
        if it.instrument_id not in snap.tradeable:
            return self._refuse(order, "E4_UNTRADEABLE", "instrument not tradeable")
        view = self.ledger.view(it.client_id)
        if view.version != order.expected_ledger_version:
            return self._refuse(order, "E5_STALE_VERSION",
                                f"account version {view.version} != approved {order.expected_ledger_version}")
        notional = notional_paise(it.qty_micro, order.price)
        cost = self.cost_model.cost_paise(notional, self.inst[it.instrument_id].half_spread_bps,
                                          snap.adv_paise[it.instrument_id], snap.daily_vol[it.instrument_id])
        if cost != order.est_cost_paise:
            return self._refuse(order, "E6_COST_MISMATCH", "cost differs from approved estimate")
        fill = Fill(order.approval_id, it.intent_id, it.client_id, it.day, it.instrument_id, it.side,
                    it.qty_micro, order.price, notional, cost)
        try:
            self.ledger.apply_fill(fill)
        except LedgerInvariantError as exc:
            return self._refuse(order, "E7_LEDGER", str(exc))
        self.used_approvals.add(order.approval_id)
        self.fills += 1
        return [fill]
