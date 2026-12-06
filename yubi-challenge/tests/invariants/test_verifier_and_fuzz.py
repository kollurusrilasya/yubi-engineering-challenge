"""Invariant evidence: independent replay on honest out-of-sample runs, tamper
detection, and property-based fuzzing of the compliance gate checked against the
verifier's independent limit implementation."""

import dataclasses

import numpy as np
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from apms.agents.messages import DayStart, OrderIntent, Side
from apms.agents.market_data import MarketDataAgent
from apms.compliance.rules import RuleContext, ShadowPortfolio, evaluate_order
from apms.domain.policy import build_policy
from apms.finance.costs import CostModel
from apms.market.generator import generate_market
from apms.simulation.orchestrator import run_simulation
from apms.simulation.verifier import _Acct, _limits_for, _violations, verify_run

# ---------------- honest runs on unseen data ----------------


@pytest.mark.parametrize("market_seed,client_seed", [(101, 501), (202, 502)])
def test_out_of_sample_full_runs_verify_clean(cfg, market_seed, client_seed):
    from apms.clients.generator import generate_clients
    cl = generate_clients(50, client_seed)
    m = generate_market(cfg.universe, cfg.market, seed=market_seed)
    r = run_simulation(cfg, cl, m)
    rep = verify_run(cfg, cl, r.audit, r.ledger)
    assert rep.ok, rep.summary()
    assert rep.fills_checked > 3000


# ---------------- the verifier detects tampering ----------------


@pytest.fixture(scope="module")
def small_run(cfg, clients):
    m = generate_market(cfg.universe, cfg.market, seed=9, horizon_days=30)
    return run_simulation(cfg, clients[:5], m)


def test_verifier_detects_edited_record(cfg, clients, small_run):
    audit = small_run.audit
    i = next(k for k, r in enumerate(audit) if r.kind == "FILL")
    rec = audit._records[i]
    tampered = dataclasses.replace(rec, payload={**rec.payload, "qty_micro": rec.payload["qty_micro"] * 2})
    audit._records[i] = tampered
    try:
        rep = verify_run(cfg, clients[:5], audit, small_run.ledger)
        assert "AUDIT_CHAIN_BROKEN" in rep.counts and not rep.ok
    finally:
        audit._records[i] = rec


def test_verifier_detects_unapproved_fill_and_state_mismatch(cfg, clients, small_run):
    from apms.ledger.audit import AuditLog
    log = AuditLog()
    for r in small_run.audit:                    # rebuild a VALID chain with one fake fill appended
        log.append(r.day, r.kind, r.agent, r.payload)
    fill = next(r for r in small_run.audit if r.kind == "FILL")
    log.append(fill.day, "FILL", "execution", {**fill.payload, "approval_id": "A-FAKE"})
    rep = verify_run(cfg, clients[:5], log, small_run.ledger)
    assert rep.counts.get("NO_APPROVAL") == 1
    assert rep.final_state_matches is False


# ---------------- property-based fuzzing of the gate ----------------


@pytest.fixture(scope="module")
def gate(cfg, clients, market):
    snap = MarketDataAgent(market).on_day(DayStart(0))[0]
    prof = next(c for c in clients if c.risk_band == 3)
    pol = build_policy(prof, cfg.universe, cfg.bands, cfg.policy)
    ctx = RuleContext(cfg.universe, snap.instrument_ids, pol, snap.prices, snap.tradeable,
                      snap.cov_annual, snap.daily_vol, snap.adv_paise, CostModel(3.0, 0.7), 0.10, 1e-9)
    return cfg, prof, ctx


ids_strategy = st.sampled_from(["CASH_LIQUID", "GSEC_SHORT", "GSEC_LONG", "CORP_AAA", "CORP_HY",
                                "EQ_LARGE", "EQ_MID", "EQ_SMALL", "EQ_INTL", "GOLD", "REIT", "SPEC_GROWTH"])


@settings(max_examples=400, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    cash=st.integers(0, 10**10),
    holdings=st.dictionaries(ids_strategy, st.integers(1, 5 * 10**9), max_size=6),
    iid=ids_strategy, side=st.sampled_from([Side.BUY, Side.SELL]),
    qty=st.integers(1, 10**11),
)
def test_fuzz_gate_never_approves_a_breach(gate, cash, holdings, iid, side, qty):
    cfg, prof, ctx = gate
    shadow = ShadowPortfolio(cash, dict(holdings))
    pre_acct = _Acct(cash)
    pre_acct.pos = dict(holdings)
    lim = _limits_for(prof, cfg)
    pre = _violations(pre_acct, lim, ctx.prices, ctx.cov_annual, cfg)
    intent = OrderIntent("f", prof.client_id, 0, iid, side, qty, "fuzz")
    ev = evaluate_order(intent, shadow, ctx, prof.client_id, 0, False, set())
    if not ev.approved:
        return
    # Independent re-check of the approved post-trade state
    assert shadow.cash_paise >= 0
    assert all(q >= 0 for q in shadow.positions.values())
    if side is Side.BUY:
        assert iid in lim.permitted
    post_acct = _Acct(shadow.cash_paise)
    post_acct.pos = dict(shadow.positions)
    post = _violations(post_acct, lim, ctx.prices, ctx.cov_annual, cfg)
    for k, after in post.items():
        before = pre.get(k, 0.0)
        assert not (before <= 1e-9 < after), f"{k} newly breached"
        assert not (before > 1e-9 and after > before + 1e-9), f"{k} worsened"
