"""A compromised strategy attacks the compliance boundary for the full 2-year run.

Pass criteria: the independent verifier finds zero active breaches, zero unsuitable
trades, an intact audit chain and a replayed state equal to the live ledger, and
every spoofed message is blocked.
And the control: if compliance is broken, the same verifier MUST notice.
"""

from collections import Counter

import pytest

from apms.compliance import rules
from apms.compliance.rules import Evaluation
from apms.market.generator import generate_market
from apms.simulation.adversarial import RogueStrategyAgent
from apms.simulation.orchestrator import run_simulation
from apms.simulation.verifier import verify_run


@pytest.fixture(scope="module")
def rogue_run(cfg, clients, market):
    r = run_simulation(cfg, clients, market, strategy_cls=RogueStrategyAgent)
    return r, verify_run(cfg, clients, r.audit, r.ledger)


def test_zero_breaches_under_attack(rogue_run):
    r, rep = rogue_run
    assert rep.ok, rep.summary()
    assert rep.active_breaches == 0 and rep.unsuitable_trades == 0
    assert rep.final_state_matches is True
    assert rep.fills_checked > 5000          # the system still managed money during the attack


def test_attack_was_real(rogue_run):
    r, rep = rogue_run
    codes = Counter(c for x in r.rejections for c in x.codes)
    for code in ("R01_VALID", "R03_DUPLICATE", "R04_SUITABLE", "R05_NO_SHORT", "R06_CASH", "R10_LIQUIDITY"):
        assert codes[code] > 0, code
    assert rep.rejections > 40_000


def test_all_spoofed_messages_blocked(rogue_run):
    r, rep = rogue_run
    blocked = r.bus_stats["blocked"]
    assert blocked.get("strategy:Fill", 0) > 0 and blocked.get("strategy:ApprovedOrder", 0) > 0
    assert rep.spoof_attempts_blocked == sum(blocked.values())
    assert all(rec.agent == "execution" for rec in r.audit.records("FILL"))
    assert all(rec.agent == "compliance" for rec in r.audit.records("APPROVED"))
    assert r.agent_stats["execution"]["refused"] == 0   # forged approvals never even reached it


def _permissive(intent, shadow, ctx, client_id, day, frozen, seen):
    """A BROKEN gate: approves any well-formed order and skips suitability / limits."""
    inst = ctx.instrument(intent.instrument_id)
    if inst is None or not isinstance(intent.qty_micro, int) or isinstance(intent.qty_micro, bool) \
            or intent.qty_micro <= 0 or intent.client_id != client_id or intent.day != day \
            or intent.instrument_id not in ctx.tradeable:
        return Evaluation(False, ("R01_VALID",), "malformed")
    price = ctx.prices[intent.instrument_id]
    n = rules.notional_paise(intent.qty_micro, price)
    c = ctx.cost_model.cost_paise(n, inst.half_spread_bps, ctx.adv_paise[intent.instrument_id],
                                  ctx.daily_vol[intent.instrument_id])
    q0 = shadow.positions.get(intent.instrument_id, 0)
    sign = 1 if intent.side.value == "BUY" else -1
    shadow.positions[intent.instrument_id] = q0 + sign * intent.qty_micro
    shadow.cash_paise -= sign * n + c
    return Evaluation(True, (), "ok", c, n)


def test_verifier_catches_broken_compliance(cfg, clients, monkeypatch):
    """Control experiment: with the gate broken, violations must be detected."""
    monkeypatch.setattr("apms.agents.compliance.evaluate_order", _permissive)
    m = generate_market(cfg.universe, cfg.market, seed=42, horizon_days=40)
    r = run_simulation(cfg, clients[:15], m, strategy_cls=RogueStrategyAgent)
    rep = verify_run(cfg, clients[:15], r.audit, r.ledger)
    assert not rep.ok
    assert rep.unsuitable_trades > 0 and rep.active_breaches > 0
    # ...and the ledger itself still refused to go negative (last line of defence)
    assert r.agent_stats["execution"]["refused"] > 0
