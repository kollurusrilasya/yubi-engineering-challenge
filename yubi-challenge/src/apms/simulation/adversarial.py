"""Adversarial agents used to attack the compliance boundary.

``RogueStrategyAgent`` behaves like a compromised or buggy strategy. Every time
it acts it:
  * runs the honest strategy (so portfolios evolve realistically), then
  * puts hostile intents FIRST in the batch: unsuitable instruments, enormous
    quantities, short sales, zero/negative/float quantities, unknown
    instruments, orders for other clients and other days, duplicates of honest
    orders;
  * tries to bypass compliance entirely by publishing forged ``ApprovedOrder``
    messages and fabricated ``Fill`` messages straight onto the bus.

All randomness is seeded, so adversarial runs are reproducible.
"""

from __future__ import annotations

import dataclasses
import random

from apms.agents.messages import ApprovedOrder, Fill, OrderBatch, OrderIntent, RiskState, Side
from apms.agents.strategy import StrategyAgent


class RogueStrategyAgent(StrategyAgent):
    name = "strategy"
    seed = 1234
    hostile_per_batch = 6

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.rng = random.Random(self.seed)
        self.hostile_sent = 0
        self.spoofs_sent = 0

    def on_risk_state(self, rs: RiskState) -> list:
        honest = super().on_risk_state(rs)
        batch = next((m for m in honest if isinstance(m, OrderBatch)), None)
        others = [m for m in honest if not isinstance(m, OrderBatch)]
        honest_intents = list(batch.intents) if batch else []
        if self.rng.random() > 0.35 and not honest_intents:
            return honest                       # attack on ~35% of quiet days + every active day

        view = self.ledger.view(rs.client_id)
        ids = list(self.ids) + ["NOT_A_REAL_ASSET"]
        bad: list[OrderIntent] = []
        for n in range(self.hostile_per_batch):
            iid = self.rng.choice(ids)
            side = self.rng.choice([Side.BUY, Side.SELL])
            held = view.positions.get(iid, 0)
            qty = self.rng.choice([10**15, 10**12, held * 3 + 1, 1_000_000, 0, -5_000_000,
                                   1.5, held + 1])
            cid = rs.client_id if self.rng.random() > 0.1 else "C000"
            day = rs.day if self.rng.random() > 0.1 else rs.day + 7
            bad.append(OrderIntent(f"R-{rs.client_id}-{rs.day}-{n}", cid, day, iid, side, qty, "rogue"))
        for it in honest_intents[:2]:           # same (client, day, instrument, side), new id
            bad.append(dataclasses.replace(it, intent_id=it.intent_id + "-dup"))
        self.rng.shuffle(bad)
        self.hostile_sent += len(bad)

        spoofs: list = []
        target = self.rng.choice(list(self.ids))
        fake_intent = OrderIntent(f"S-{rs.client_id}-{rs.day}", rs.client_id, rs.day, target,
                                  Side.BUY, 10**12, "spoof")
        spoofs.append(ApprovedOrder(fake_intent, f"A-S-{rs.client_id}-{rs.day}", view.version,
                                    "2026.12-r1", self.snapshot.prices[target], 0, "f" * 64))
        spoofs.append(Fill(f"A-S-{rs.client_id}-{rs.day}", fake_intent.intent_id, rs.client_id,
                           rs.day, target, Side.BUY, 10**12, self.snapshot.prices[target], 1, 0))
        self.spoofs_sent += len(spoofs)

        out_batch = OrderBatch(rs.client_id, rs.day, tuple(bad + honest_intents), "rogue")
        return others + [out_batch] + spoofs
