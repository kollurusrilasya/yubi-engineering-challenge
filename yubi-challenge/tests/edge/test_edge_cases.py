"""Edge conditions: corrupt or missing data, market halts, crashes, infeasible and
tiny clients. The system must keep running, never trade on bad data, and still
verify clean."""

import numpy as np
import pytest

from apms.domain.models import ClientProfile, Restrictions
from apms.market.generator import STRESS, generate_market
from apms.simulation.orchestrator import run_simulation
from apms.simulation.verifier import verify_run

H = 126  # half-year runs keep the suite fast


@pytest.fixture(scope="module")
def short_market(cfg):
    return generate_market(cfg.universe, cfg.market, seed=31, horizon_days=H)


def _check(cfg, profiles, r):
    rep = verify_run(cfg, profiles, r.audit, r.ledger)
    assert rep.ok, rep.summary()
    return rep


def test_corrupted_feed(cfg, clients, short_market):
    feed = short_market.prices.copy()
    rng = np.random.default_rng(0)
    b = short_market.burn_in
    cells = [(b + int(rng.integers(1, H)), int(rng.integers(0, feed.shape[1]))) for _ in range(60)]
    for n, (t, i) in enumerate(cells):
        feed[t, i] = [np.nan, -1.0, 0.0, np.inf, feed[t, i] * 3.0][n % 5]
    r = run_simulation(cfg, clients, short_market, feed=feed)
    assert r.agent_stats["market_data"]["days_with_invalid_prices"] > 0
    bad = {(t - b, short_market.instrument_ids[i]) for t, i in cells}
    assert not any((f.day, f.instrument_id) in bad for f in r.fills)    # never traded bad data
    _check(cfg, clients, r)


def test_full_market_halt(cfg, clients, short_market):
    feed = short_market.prices.copy()
    b = short_market.burn_in
    feed[b + 30: b + 35, :] = np.nan                       # 5-day total outage
    r = run_simulation(cfg, clients, short_market, feed=feed)
    assert not any(30 <= f.day < 35 for f in r.fills)
    assert (r.nav_paise > 0).all()
    _check(cfg, clients, r)


def test_stale_prices_become_untradeable(cfg, clients, short_market):
    feed = short_market.prices.copy()
    b = short_market.burn_in
    k = list(short_market.instrument_ids).index("EQ_LARGE")
    feed[b + 20: b + 40, k] = feed[b + 19, k]               # frozen quote for 20 days
    r = run_simulation(cfg, clients, short_market, feed=feed)
    assert not any(f.instrument_id == "EQ_LARGE" and 24 <= f.day < 40 for f in r.fills)
    _check(cfg, clients, r)


def test_crash_triggers_de_risk_and_stays_compliant(cfg, clients):
    T = 250 + H
    regimes = np.zeros(T, dtype=int)
    regimes[250 + 10:] = STRESS                             # permanent stress after day 10
    m = generate_market(cfg.universe, cfg.market, seed=13, horizon_days=H, forced_regimes=regimes)
    feed = m.prices.copy()
    eq = [k for k, i in enumerate(cfg.universe) if i.asset_class.value in ("EQUITY", "REAL_ESTATE")]
    feed[250 + 15:, eq] *= 0.65                             # -35% gap on day 15, persistent
    r = run_simulation(cfg, clients, m, feed=feed)
    assert r.derisk.sum() > 0, "DE_RISK never triggered under a 35% crash"
    # While de-risking, every executed BUY must be in the cash instrument.
    derisk_days = {(d, r.client_ids[j]) for d, j in zip(*np.nonzero(r.derisk))}
    risky_buys = [f for f in r.fills if f.side.value == "BUY" and f.instrument_id != "CASH_LIQUID"
                  and (f.day, f.client_id) in derisk_days]
    assert risky_buys == []
    _check(cfg, clients, r)                                  # verifier V08 checks the same, independently


def test_infeasible_and_tiny_clients(cfg, clients, short_market):
    odd = [
        ClientProfile(client_id="C901", display_name="Excludes cash", risk_band=3, horizon_years=10,
                      initial_cash_paise=10**9, restrictions=Restrictions(exclude_ids=("CASH_LIQUID",))),
        ClientProfile(client_id="C902", display_name="Withdraws everything", risk_band=4, horizon_years=10,
                      initial_cash_paise=10**8, monthly_flow_paise=-10**8),
        ClientProfile(client_id="C903", display_name="One rupee", risk_band=5, horizon_years=10,
                      initial_cash_paise=100),
    ]
    profiles = clients[:5] + odd
    r = run_simulation(cfg, profiles, short_market)
    assert "C901" in r.agent_stats["suitability"]["frozen"]
    assert not any(f.client_id == "C901" for f in r.fills)
    assert any(e.kind == "ALLOCATION_INFEASIBLE" and e.client_id == "C902" for e in r.events)
    assert r.ledger.withdrawals_paid["C902"] > 0             # still paid out, in capped instalments
    assert (r.nav_paise[:, :5] > 0).all()
    _check(cfg, profiles, r)


def test_single_client_and_single_day(cfg, clients):
    m = generate_market(cfg.universe, cfg.market, seed=3, horizon_days=1)
    r = run_simulation(cfg, clients[:1], m)
    assert r.nav_paise.shape == (2, 1)
    _check(cfg, clients[:1], r)
