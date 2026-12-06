import numpy as np
import pytest

from apms.clients.generator import generate_clients, load_clients, save_clients
from apms.domain.account import Account, ZeroNavError
from apms.domain.money import notional_paise
from apms.market.generator import STRESS, generate_market
from apms.market.validation import validate_prices

# ---------------- market generator ----------------


def test_market_deterministic(cfg):
    a = generate_market(cfg.universe, cfg.market, seed=123)
    b = generate_market(cfg.universe, cfg.market, seed=123)
    assert np.array_equal(a.prices, b.prices) and np.array_equal(a.regimes, b.regimes)


def test_market_seed_sensitivity(cfg):
    a = generate_market(cfg.universe, cfg.market, seed=1)
    b = generate_market(cfg.universe, cfg.market, seed=2)
    assert not np.array_equal(a.prices, b.prices)


def test_market_shapes_and_sanity(cfg, market):
    n = len(cfg.universe)
    assert market.prices.shape == (754 + 1, n)
    assert market.returns.shape == (754, n)
    assert market.horizon == 504 and market.burn_in == 250
    assert np.isfinite(market.prices).all() and (market.prices > 0).all()
    cash = market.returns[:, list(market.instrument_ids).index("CASH_LIQUID")]
    assert (cash > 0).all()  # cash accrues, never loses


def test_forced_stress_raises_equity_vol(cfg):
    T = 250 + 504
    calm = generate_market(cfg.universe, cfg.market, seed=5, forced_regimes=np.zeros(T))
    stress = generate_market(cfg.universe, cfg.market, seed=5, forced_regimes=np.full(T, STRESS))
    k = list(calm.instrument_ids).index("EQ_LARGE")
    assert stress.returns[:, k].std() > 1.8 * calm.returns[:, k].std()
    assert (stress.adv_inr < calm.adv_inr).all()


def test_volatility_ordering_matches_risk_ratings(cfg):
    """Over a long sample, higher-rated instruments should be more volatile on average."""
    m = generate_market(cfg.universe, cfg.market, seed=99, horizon_days=5000)
    vol = m.returns.std(axis=0)
    ratings = np.array([i.risk_rating for i in cfg.universe])
    for lo, hi in [(1, 3), (2, 4), (3, 5)]:
        assert vol[ratings == lo].mean() < vol[ratings == hi].mean()


# ---------------- data validation ----------------


def test_validation_flags_bad_prices():
    prev = np.array([100.0, 100.0, 100.0, 100.0, 100.0])
    p = np.array([101.0, np.nan, -1.0, 170.0, 100.0])
    res = validate_prices(p, prev, stale_days=np.array([0, 0, 0, 0, 5]))
    assert res.tradeable.tolist() == [True, False, False, False, False]
    assert set(res.reasons) == {1, 2, 3, 4}


# ---------------- clients ----------------


def test_client_book(clients):
    assert len(clients) == 50
    assert len({c.client_id for c in clients}) == 50
    assert {c.risk_band for c in clients} == {1, 2, 3, 4, 5}
    assert generate_clients(50, 7) == clients
    assert generate_clients(50, 8) != clients


def test_client_roundtrip_and_duplicates(tmp_path, clients):
    path = tmp_path / "clients.json"
    save_clients(clients, path)
    assert load_clients(path) == clients
    save_clients(clients[:2] + clients[:1], path)
    with pytest.raises(ValueError):
        load_clients(path)


# ---------------- account ----------------


def test_account_nav_and_weights():
    prices = {"A": 100.0, "B": 50.0}
    acc = Account("C001", cash_paise=50_000, positions={"A": 2_000_000, "B": 1_000_000})
    assert acc.nav_paise(prices) == 50_000 + 20_000 + 5_000
    w, cw = acc.weights(prices, ["A", "B"])
    assert np.isclose(w.sum() + cw, 1.0)
    assert np.allclose(w, [20_000 / 75_000, 5_000 / 75_000])
    assert acc.market_values(prices)["A"] == notional_paise(2_000_000, 100.0)


def test_account_edge_cases():
    with pytest.raises(ZeroNavError):
        Account("C001", 0).weights({}, [])
    with pytest.raises(KeyError):
        Account("C001", 10, {"X": 1}).weights({"X": 1.0}, ["A"])
