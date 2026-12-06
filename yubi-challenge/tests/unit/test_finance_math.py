"""Hand-checkable tests for risk, cost, bond and metric formulas."""

import math

import numpy as np
import pytest

from apms.finance.bonds import bond_return, ou_step
from apms.finance.costs import CostModel
from apms.finance.metrics import annualised_return, sharpe, summarise, twr_returns
from apms.finance.risk import (
    EWMACovariance,
    drawdown_series,
    historical_var_cvar,
    max_drawdown,
    portfolio_vol,
)

# ---------------- risk ----------------


def test_ewma_recursion_matches_hand_calculation():
    ew = EWMACovariance(2, lam=0.9)
    ew.initialize(np.array([[0.01, 0.0], [-0.01, 0.0]]))  # second moment: [[1e-4,0],[0,0]]
    ew.update(np.array([0.02, 0.01]))
    expected = 0.9 * np.array([[1e-4, 0], [0, 0]]) + 0.1 * np.array([[4e-4, 2e-4], [2e-4, 1e-4]])
    assert np.allclose(ew.daily(), expected)
    assert np.allclose(ew.annual(), expected * 252)


def test_ewma_rejects_bad_input():
    ew = EWMACovariance(2)
    with pytest.raises(ValueError):
        ew.update(np.array([np.nan, 0.0]))
    with pytest.raises(ValueError):
        ew.update(np.array([0.0, 0.0, 0.0]))
    with pytest.raises(RuntimeError):
        EWMACovariance(2).annual()


def test_ewma_has_no_lookahead(market):
    """State after t updates must not change when future data is appended."""
    r = market.returns
    a, b = EWMACovariance(r.shape[1]), EWMACovariance(r.shape[1])
    a.initialize(r[:100]); b.initialize(r[:100])
    for t in range(100, 150):
        a.update(r[t])
    for t in range(100, 150):
        b.update(r[t])
    snapshot = b.daily()
    for t in range(150, 200):
        b.update(r[t])          # future data
    assert np.array_equal(a.daily(), snapshot)


def test_portfolio_vol_two_assets():
    # σ1=10%, σ2=20%, ρ=0.5, w=(0.5,0.5): var = .25*.01 + .25*.04 + 2*.25*.5*.1*.2 = .0175
    cov = np.array([[0.01, 0.01], [0.01, 0.04]])
    assert math.isclose(portfolio_vol(np.array([0.5, 0.5]), cov), math.sqrt(0.0175))


def test_var_cvar():
    r = np.linspace(-0.10, 0.09, 20)   # -10%, -9%, ..., +9%
    var, cvar = historical_var_cvar(r, 0.95)
    q = np.quantile(r, 0.05)
    assert math.isclose(var, -q)
    assert math.isclose(cvar, -r[r <= q].mean())
    assert cvar >= var


def test_drawdown():
    nav = np.array([100, 120, 90, 130, 65])
    assert np.allclose(drawdown_series(nav), [0, 0, 0.25, 0, 0.5])
    assert max_drawdown(nav) == 0.5
    with pytest.raises(ValueError):
        drawdown_series(np.array([100, 0]))


# ---------------- costs ----------------


def test_cost_hand_calculation():
    m = CostModel(commission_bps=3.0, impact_coefficient=0.7)
    # N = ₹1,00,000 = 1e7 paise, spread 5bp, ADV = 1e11 paise, σ_daily = 1%
    linear = 1e7 * 8 / 1e4                              # 8,000 paise
    impact = 0.7 * 0.01 * math.sqrt(1e7 / 1e11) * 1e7    # 700 paise
    assert m.cost_paise(10_000_000, 5.0, 1e11, 0.01) == math.ceil(linear + impact)


def test_cost_properties():
    m = CostModel(3.0, 0.7)
    assert m.cost_paise(0, 5.0, 1e11, 0.01) == 0
    small, big = m.cost_paise(10**7, 5, 1e9, 0.02), m.cost_paise(10**8, 5, 1e9, 0.02)
    assert big > 10 * small   # square-root impact => super-linear cost
    with pytest.raises(ValueError):
        m.cost_paise(10**7, 5, 0.0, 0.01)
    with pytest.raises(ValueError):
        m.cost_paise(-1, 5, 1e9, 0.01)
    with pytest.raises(ValueError):
        CostModel(-1.0, 0.7)


# ---------------- bonds ----------------


def test_bond_return_carry_only():
    assert math.isclose(bond_return(0.0756, 0.0756, 5.0, 30.0, 1 / 252), 0.0756 / 252)


def test_bond_return_rate_shock():
    # +100bp on D=5, C=30: -5% + 0.5*30*0.0001 = -4.85% (+ carry)
    r = bond_return(0.07, 0.08, 5.0, 30.0, 1 / 252)
    assert math.isclose(r, 0.07 / 252 - 0.05 + 0.0015)


def test_ou_mean_reverts():
    assert ou_step(0.10, 0.06, 1.0, 0.01, 1 / 252, 0.0) < 0.10
    assert ou_step(0.02, 0.06, 1.0, 0.01, 1 / 252, 0.0) > 0.02
    assert ou_step(0.06, 0.06, 1.0, 0.01, 1 / 252, 0.0) == 0.06


# ---------------- metrics ----------------


def test_twr_removes_flows():
    nav = np.array([100.0, 200.0])          # NAV doubled only because of a 100 contribution
    assert np.allclose(twr_returns(nav, np.array([100.0])), [0.0])
    nav2 = np.array([100.0, 55.0])           # withdrew 50, then lost 10% on the remaining 50
    assert np.allclose(twr_returns(nav2, np.array([-50.0])), [0.10])


def test_annualised_return_constant_daily():
    r = np.full(252, (1.10) ** (1 / 252) - 1)
    assert math.isclose(annualised_return(r), 0.10, rel_tol=1e-12)


def test_sharpe_sign_and_zero_vol():
    rng = np.random.default_rng(1)
    r = rng.normal(0.001, 0.01, 1000)
    assert sharpe(r) > 0 > sharpe(-r)
    assert sharpe(np.full(10, 0.001)) == 0.0


def test_summarise_runs(market):
    nav = market.prices[:, 5]
    s = summarise(nav)
    assert s.ann_vol > 0 and 0 <= s.max_drawdown < 1 and s.cvar_95 >= s.var_95
