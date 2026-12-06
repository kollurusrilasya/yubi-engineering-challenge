"""End-to-end: 50 clients × 504 days, checked against system invariants."""

import numpy as np
import pytest

from apms.agents.messages import Side
from apms.domain.policy import build_policy
from apms.market.generator import generate_market
from apms.simulation.orchestrator import run_simulation


@pytest.fixture(scope="module")
def sim(cfg, clients, market):
    return run_simulation(cfg, clients, market)


def test_full_run_completes(sim):
    assert sim.nav_paise.shape == (505, 50)
    assert len(sim.fills) > 1000
    assert sim.timings["total_s"] < 60


def test_audit_chain_valid_and_complete(sim):
    assert sim.audit.verify() == (True, None)
    intents = {r.payload["intent_id"] for r in sim.audit.records("INTENT")}
    approved = {r.payload["intent_id"] for r in sim.audit.records("APPROVED")}
    rejected = {r.payload["intent_id"] for r in sim.audit.records("REJECTED")
                if r.agent == "compliance"}
    # every intent reaches exactly one compliance outcome
    assert approved | rejected == intents and not (approved & rejected)


def test_every_fill_has_exactly_one_approval(sim):
    ids = [f.approval_id for f in sim.fills]
    assert len(ids) == len(set(ids))
    approved = {r.payload["approval_id"] for r in sim.audit.records("APPROVED")}
    assert set(ids) <= approved


def test_no_unsuitable_buy_was_executed(cfg, clients, sim):
    permitted = {c.client_id: build_policy(c, cfg.universe, cfg.bands, cfg.policy).permitted
                 for c in clients}
    bad = [f for f in sim.fills if f.side is Side.BUY and f.instrument_id not in permitted[f.client_id]]
    assert bad == []


def test_final_ledger_state_is_sane(sim):
    for cid in sim.client_ids:
        v = sim.ledger.view(cid)
        assert v.cash_paise >= 0
        assert all(q > 0 for q in v.positions.values())
    assert (sim.nav_paise > 0).all()


def test_execution_never_refused_a_compliant_order(sim):
    assert sim.agent_stats["execution"]["refused"] == 0


def test_deterministic(cfg, clients):
    m = generate_market(cfg.universe, cfg.market, seed=11, horizon_days=60)
    a = run_simulation(cfg, clients[:10], m)
    b = run_simulation(cfg, clients[:10], m)            # different random HMAC key
    assert np.array_equal(a.nav_paise, b.nav_paise)
    assert a.audit.head == b.audit.head                  # identical decision history


def test_out_of_sample_seeds_run_clean(cfg, clients):
    for seed in (101, 202):
        m = generate_market(cfg.universe, cfg.market, seed=seed, horizon_days=120)
        r = run_simulation(cfg, clients, m)
        assert r.audit.verify()[0] and r.agent_stats["execution"]["refused"] == 0
