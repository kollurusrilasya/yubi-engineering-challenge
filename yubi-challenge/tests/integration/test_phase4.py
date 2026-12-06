"""Phase 4: baselines, scenarios, de-risk regressions and benchmark helpers."""

from pathlib import Path

import numpy as np
import pytest

from apms.clients.generator import generate_clients, load_clients
from apms.market.generator import generate_market
from apms.simulation.baselines import VARIANTS, BuyAndHold, CalendarOnly, FullAgent
from apms.simulation.benchmark import _episodes, _ms, analyse
from apms.simulation.orchestrator import run_simulation
from apms.simulation.scenarios import SCENARIOS, build_scenario
from apms.simulation.verifier import verify_run

ROOT = Path(__file__).resolve().parents[2]
BURN = 250


# ---------------- baselines ----------------


def test_variant_trigger_sets():
    assert BuyAndHold.allowed_triggers == {"initial", "withdrawal"}
    assert CalendarOnly.allowed_triggers == {"initial", "withdrawal", "calendar"}
    assert FullAgent.allowed_triggers is None
    assert set(VARIANTS) == {"buy_and_hold", "calendar_only", "full_agent"}


@pytest.mark.parametrize("name,allowed", [("buy_and_hold", {"initial", "withdrawal"}),
                                          ("calendar_only", {"initial", "withdrawal", "calendar"})])
def test_baselines_only_use_their_triggers_and_stay_compliant(cfg, clients, name, allowed):
    m = generate_market(cfg.universe, cfg.market, seed=77, horizon_days=100)
    r = run_simulation(cfg, clients[:15], m, strategy_cls=VARIANTS[name])
    assert set(r.agent_stats["strategy"]["triggers"]) <= allowed
    assert verify_run(cfg, clients[:15], r.audit, r.ledger).ok      # same gate, same invariants


def test_active_management_cures_excursions(cfg, clients):
    """Full agent must spend far less time in passive excursion than buy-and-hold."""
    m = generate_market(cfg.universe, cfg.market, seed=78, horizon_days=252)
    bh = run_simulation(cfg, clients[:20], m, strategy_cls=BuyAndHold)
    fa = run_simulation(cfg, clients[:20], m, strategy_cls=FullAgent)
    assert (fa.excursions > 0).sum() < 0.25 * (bh.excursions > 0).sum()


# ---------------- scenarios ----------------


def test_scenarios_deterministic_and_validated(cfg):
    for sc in SCENARIOS:
        a, fa = build_scenario(cfg, sc, 123, horizon_days=300)
        b, fb = build_scenario(cfg, sc, 123, horizon_days=300)
        assert np.array_equal(a.prices, b.prices) and np.array_equal(fa, fb, equal_nan=True)
        assert fa.shape == a.prices.shape
    with pytest.raises(ValueError):
        build_scenario(cfg, "not_a_scenario", 1)


def _cols(cfg, pred):
    return [k for k, i in enumerate(cfg.universe) if pred(i)]


def test_shocks_land_on_the_documented_days(cfg):
    eq = _cols(cfg, lambda i: i.asset_class.value in ("EQUITY", "REAL_ESTATE") or i.id == "CORP_HY")
    m, f = build_scenario(cfg, "flash_crash", 5, horizon_days=300)
    assert np.allclose(f[BURN + 199, eq], m.prices[BURN + 199, eq])           # untouched before
    assert np.allclose(f[BURN + 200, eq] / m.prices[BURN + 200, eq], 0.85)    # -15% gap
    assert np.allclose(f[BURN + 201, eq] / m.prices[BURN + 201, eq], 0.85 * 1.05)

    m, f = build_scenario(cfg, "rate_shock", 5, horizon_days=300)
    gl = list(m.instrument_ids).index("GSEC_LONG")
    cash = list(m.instrument_ids).index("CASH_LIQUID")
    assert f[BURN + 99, gl] == m.prices[BURN + 99, gl]
    assert f[BURN + 102, gl] / m.prices[BURN + 102, gl] < 0.85                # D=7.5 × 300bp ≈ −19%
    assert f[BURN + 102, cash] == m.prices[BURN + 102, cash]                  # cash unaffected

    m, f = build_scenario(cfg, "liquidity_freeze", 5, horizon_days=300)
    base, _ = build_scenario(cfg, "base", 5, horizon_days=300)
    assert np.allclose(m.adv_inr[BURN + 149: BURN + 249], base.adv_inr[BURN + 149: BURN + 249] / 10)
    assert np.allclose(m.adv_inr[BURN + 100], base.adv_inr[BURN + 100])

    m, f = build_scenario(cfg, "corrupt_feed", 5, horizon_days=300)
    bad = ~np.isfinite(f) | (f <= 0)
    assert bad.sum() > 0 and not bad[: BURN + 1].any()                        # burn-in stays clean

    m, f = build_scenario(cfg, "crisis", 5, horizon_days=504)
    assert m.regimes[BURN + 60: BURN + 260].all() and not m.regimes[BURN: BURN + 60].any()


# ---------------- DE_RISK regressions (B10, B11) ----------------


@pytest.fixture(scope="module")
def crisis(cfg):
    clients = load_clients(ROOT / "data" / "sample" / "clients.json")
    m, feed = build_scenario(cfg, "crisis", 5000)
    r = run_simulation(cfg, clients, m, feed=feed)
    return clients, r


def test_strategy_does_not_spam_blocked_orders_in_de_risk(crisis):
    _, r = crisis
    assert r.derisk.sum() > 1000                                   # the crisis really triggered it
    assert r.agent_stats["compliance"]["by_code"].get("R11_DE_RISK", 0) == 0   # B10: was 80,541
    assert len(r.rejections) < 200


def test_clients_re_enter_after_cooldown(crisis):
    _, r = crisis
    assert r.derisk.any(axis=0).sum() > 20
    assert r.derisk[-1].sum() == 0                                  # B11: was 39 of 50 stuck


def test_crisis_run_verifies_clean(cfg, crisis):
    clients, r = crisis
    rep = verify_run(cfg, clients, r.audit, r.ledger)
    assert rep.ok and rep.active_breaches == 0


# ---------------- benchmark helpers ----------------


def test_episode_lengths():
    mask = np.array([[1, 0], [1, 1], [0, 1], [1, 1], [1, 0]], dtype=bool)
    assert sorted(_episodes(mask)) == [2, 2, 3]
    assert _episodes(np.zeros((4, 2), dtype=bool)) == []


def test_ms_summary():
    s = _ms([1.0, 2.0, 3.0])
    assert s["mean"] == 2.0 and s["min"] == 1.0 and s["max"] == 3.0 and abs(s["std"] - 1.0) < 1e-12


def test_analyse_reports_consistent_numbers(cfg):
    profiles = generate_clients(8, 3)
    m = generate_market(cfg.universe, cfg.market, seed=3, horizon_days=80)
    r = run_simulation(cfg, profiles, m)
    rep = verify_run(cfg, profiles, r.audit, r.ledger)
    a = analyse(cfg, profiles, m, r, rep)
    assert a["clients"] == 8 and a["fills"] == len(r.fills)
    assert a["verification"]["ok"] and a["excursion_client_days"] == int((r.excursions > 0).sum())
    assert 0.0 <= a["median"]["max_drawdown"] < 1.0 and a["annual_turnover"] > 0
