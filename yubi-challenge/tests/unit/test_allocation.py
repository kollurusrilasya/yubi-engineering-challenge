import numpy as np
import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from apms.domain.models import ASSET_CLASSES, ClientProfile
from apms.domain.policy import build_policy
from apms.finance.allocation import (
    InfeasibleAllocationError,
    effective_targets,
    needs_rebalance,
    proportional_project,
    target_weights,
)
from apms.finance.risk import portfolio_vol

EPS = 1e-9


# ---------------- projection properties ----------------

@st.composite
def projection_case(draw):
    n = draw(st.integers(2, 8))
    x = np.array(draw(st.lists(st.floats(0, 1), min_size=n, max_size=n)))
    hi = np.array(draw(st.lists(st.floats(0.05, 1), min_size=n, max_size=n)))
    lo = hi * np.array(draw(st.lists(st.floats(0, 0.3), min_size=n, max_size=n)))
    return x, lo, hi


@given(projection_case())
def test_projection_hits_total_within_bounds(case):
    x, lo, hi = case
    x = effective_targets(x)
    reach = lo[x == 0].sum() + hi[x > 0].sum()
    assume(lo.sum() <= 1.0 <= reach)
    w = proportional_project(x, lo, hi, 1.0)
    assert abs(w.sum() - 1.0) < 1e-9
    assert (w >= lo - EPS).all() and (w <= hi + EPS).all()
    assert np.allclose(w[x == 0], lo[x == 0])  # zero targets never receive weight above lo


def test_projection_regression_tiny_target():
    # Found by Hypothesis: a 5e-68 target made the old bisection bracket ~1e67 wide,
    # so it never converged and returned weights summing to 2.0.
    w = proportional_project(np.array([1.0, 1.0, 5.41181115e-68]), np.zeros(3), np.ones(3), 1.0)
    assert abs(w.sum() - 1.0) < 1e-12 and np.allclose(w, [0.5, 0.5, 0.0])


def test_projection_preserves_ratios_when_unconstrained():
    w = proportional_project(np.array([0.2, 0.3]), np.zeros(2), np.ones(2), 1.0)
    assert np.allclose(w, [0.4, 0.6])


def test_projection_infeasible():
    with pytest.raises(InfeasibleAllocationError):
        proportional_project(np.array([1.0, 1.0]), np.zeros(2), np.array([0.3, 0.3]), 1.0)


# ---------------- target weights for the whole sample book ----------------

def test_targets_satisfy_policy_for_all_clients(cfg, cov, clients):
    univ = cfg.universe
    for c in clients:
        p = build_policy(c, univ, cfg.bands, cfg.policy)
        a = target_weights(p, univ, cov, c.initial_cash_paise)
        w = a.weights
        assert abs(w.sum() - 1.0) < 1e-9
        assert (w >= 0).all()
        for k, inst in enumerate(univ):
            assert w[k] <= p.instrument_cap[inst.id] + EPS, (c.client_id, inst.id)
            if inst.id not in p.permitted:
                assert w[k] == 0.0
        for cls in ASSET_CLASSES:
            assert a.class_weights[cls] <= p.class_max[cls] + EPS
        illiq = sum(w[k] for k, inst in enumerate(univ) if inst.illiquid)
        assert illiq <= p.max_illiquid_weight + EPS
        assert a.ex_ante_vol <= p.vol_target + 1e-9 <= p.vol_budget
        assert w[list(cfg.instrument_ids).index("CASH_LIQUID")] >= p.min_cash_weight - EPS


def test_vol_targeting_engages_in_high_vol_regime(cfg, cov, clients):
    stressed = cov * 9.0  # every volatility tripled
    c = next(c for c in clients if c.risk_band == 5)
    p = build_policy(c, cfg.universe, cfg.bands, cfg.policy)
    a = target_weights(p, cfg.universe, stressed, c.initial_cash_paise)
    assert a.vol_scale < 1.0
    assert portfolio_vol(a.weights, stressed) <= p.vol_target + 1e-9


def test_buffer_exceeding_nav_is_infeasible(cfg, cov):
    c = ClientProfile(client_id="C900", display_name="t", risk_band=3, horizon_years=10,
                      initial_cash_paise=1_000_000, monthly_flow_paise=-1_000_000)
    p = build_policy(c, cfg.universe, cfg.bands, cfg.policy)
    with pytest.raises(InfeasibleAllocationError):
        target_weights(p, cfg.universe, cov, c.initial_cash_paise)


def test_non_finite_covariance_rejected(cfg, cov, clients):
    p = build_policy(clients[0], cfg.universe, cfg.bands, cfg.policy)
    bad = cov.copy()
    bad[0, 0] = np.nan
    with pytest.raises(ValueError):
        target_weights(p, cfg.universe, bad, 10**9)


def test_rebalance_trigger_absolute():
    t = np.array([0.5, 0.3, 0.2])
    assert not needs_rebalance(t, t)
    assert needs_rebalance(np.array([0.56, 0.24, 0.20]), t)   # 6pp > 5pp absolute band
    assert not needs_rebalance(np.array([0.50, 0.32, 0.18]), t)  # 2pp; 10% relative: no trigger


def test_rebalance_trigger_relative():
    t = np.array([0.6, 0.3, 0.1])
    # 4pp drift on a 10% target = 40% relative drift (> 25%), below the 5pp absolute band
    assert needs_rebalance(np.array([0.60, 0.34, 0.06]), t)
    # relative band ignored for tiny targets (< 5%)
    tiny = np.array([0.97, 0.02, 0.01])
    assert not needs_rebalance(np.array([0.97, 0.01, 0.02]), tiny)
