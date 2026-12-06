import pytest
from pydantic import ValidationError

from apms.domain.models import AssetClass, BandConfig, ClientProfile, Restrictions
from apms.domain.policy import (
    InfeasiblePolicyError,
    band_config_problems,
    build_policy,
    effective_band,
)


def _client(**kw):
    base = dict(client_id="C999", display_name="Test", risk_band=3, horizon_years=10.0,
                initial_cash_paise=10**9)
    base.update(kw)
    return ClientProfile(**base)


# ---------------- input validation (fail-safe at the boundary) ----------------

@pytest.mark.parametrize("bad", [
    dict(risk_band=0), dict(risk_band=6), dict(horizon_years=float("nan")),
    dict(horizon_years=-1.0), dict(initial_cash_paise=0), dict(initial_cash_paise=-5),
    dict(initial_cash_paise=1.5), dict(client_id="X1"), dict(display_name=""),
    dict(unexpected_field=1),
])
def test_invalid_client_rejected(bad):
    with pytest.raises(ValidationError):
        _client(**bad)


def test_band_config_must_sum_to_one(cfg):
    raw = cfg.bands[3].model_dump()
    raw["strategic"] = {**raw["strategic"], AssetClass.EQUITY: 0.9}
    with pytest.raises(ValidationError):
        BandConfig(**raw)


# ---------------- configuration consistency ----------------

def test_shipped_band_config_is_consistent(cfg):
    assert band_config_problems(cfg.bands, cfg.universe) == []


def test_detects_band_rating_contradiction(cfg):
    # Regression: the Phase-0 draft gave band 1 a 10% equity target while capping
    # instrument risk at 2 — but every equity instrument is rated >= 3.
    raw = cfg.bands[1].model_dump()
    raw["strategic"] = {**raw["strategic"], AssetClass.EQUITY: 0.10, AssetClass.CASH: 0.10}
    raw["class_max"] = {**raw["class_max"], AssetClass.EQUITY: 0.10}
    bands = {**cfg.bands, 1: BandConfig(**raw)}
    problems = band_config_problems(bands, cfg.universe)
    assert any("band 1" in p and "EQUITY" in p for p in problems)


# ---------------- suitability rules ----------------

def test_conservative_excludes_all_equity(cfg):
    p = build_policy(_client(risk_band=1), cfg.universe, cfg.bands, cfg.policy)
    by_id = {i.id: i for i in cfg.universe}
    assert all(by_id[i].risk_rating <= 2 for i in p.permitted)
    assert not any(by_id[i].asset_class is AssetClass.EQUITY for i in p.permitted)


def test_risk_rating_gate(cfg):
    for band in range(1, 6):
        p = build_policy(_client(risk_band=band), cfg.universe, cfg.bands, cfg.policy)
        for inst in cfg.universe:
            if inst.id in p.permitted and inst.id != "CASH_LIQUID":
                assert inst.risk_rating <= cfg.bands[band].max_instrument_risk


def test_restrictions(cfg):
    r = Restrictions(no_international=True, no_illiquid=True, exclude_tags=("esg_flagged",),
                     exclude_ids=("GOLD",))
    p = build_policy(_client(risk_band=5, restrictions=r), cfg.universe, cfg.bands, cfg.policy)
    assert "EQ_INTL" not in p.permitted
    assert not ({"CORP_HY", "EQ_SMALL", "REIT", "SPEC_GROWTH", "GOLD"} & p.permitted)
    assert p.max_illiquid_weight == 0.0
    assert all(p.instrument_cap[i] == 0.0 for i in ("EQ_INTL", "GOLD", "REIT"))


def test_cash_cannot_be_excluded(cfg):
    with pytest.raises(InfeasiblePolicyError):
        build_policy(_client(restrictions=Restrictions(exclude_ids=("CASH_LIQUID",))),
                     cfg.universe, cfg.bands, cfg.policy)


def test_short_horizon_caps_band(cfg):
    assert effective_band(_client(risk_band=5, horizon_years=1.0), cfg.policy) == 2
    assert effective_band(_client(risk_band=1, horizon_years=1.0), cfg.policy) == 1
    assert effective_band(_client(risk_band=5, horizon_years=10.0), cfg.policy) == 5


def test_withdrawal_buffer(cfg):
    p = build_policy(_client(monthly_flow_paise=-1_000_000), cfg.universe, cfg.bands, cfg.policy)
    assert p.min_cash_buffer_paise == 3_000_000
    p2 = build_policy(_client(monthly_flow_paise=1_000_000), cfg.universe, cfg.bands, cfg.policy)
    assert p2.min_cash_buffer_paise == 0
