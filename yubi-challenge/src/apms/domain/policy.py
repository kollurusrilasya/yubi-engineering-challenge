"""Suitability: client profile → Investment Policy Statement (IPS).

This is the pure logic used by the SuitabilityAgent (Phase 2). It decides *what a
client may hold* — permitted instruments, class bounds, risk budget, liquidity
needs. The allocator and the compliance layer both consume the same IPS, so the
strategy can never target something compliance would reject for suitability.

Suitability rules
-----------------
S1  effective_band = min(risk_band, short_horizon_max_band) if horizon < short_horizon_years
S2  instrument permitted only if risk_rating <= band.max_instrument_risk
S3  instrument excluded if international and client.no_international
S4  instrument excluded if illiquid and client.no_illiquid (and illiquid cap -> 0)
S5  instrument excluded if any of its tags is in client.exclude_tags, or its id in exclude_ids
S6  the cash instrument (CASH_LIQUID) can never be excluded — a client must always be
    able to de-risk; a profile that tries to exclude it is infeasible (account frozen).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from apms.domain.models import (
    CASH_INSTRUMENT_ID,
    AssetClass,
    BandConfig,
    ClientProfile,
    Instrument,
    PolicySettings,
)


@dataclass(frozen=True)
class InvestmentPolicy:
    client_id: str
    requested_band: int
    effective_band: int
    permitted: frozenset[str]
    instrument_cap: dict[str, float]          # 0.0 for non-permitted instruments
    strategic: dict[AssetClass, float]
    class_max: dict[AssetClass, float]
    min_cash_weight: float
    min_cash_buffer_paise: int                 # absolute buffer for withdrawals
    vol_budget: float                          # hard ceiling (compliance)
    vol_target: float                          # allocator target (budget * margin)
    drawdown_limit: float
    max_illiquid_weight: float
    max_instrument_risk: int


class InfeasiblePolicyError(ValueError):
    pass


def instrument_exclusion_reason(
    inst: Instrument, profile: ClientProfile, band: BandConfig
) -> str | None:
    """Why ``inst`` is unsuitable for this client, or ``None`` if suitable."""
    r = profile.restrictions
    if inst.id == CASH_INSTRUMENT_ID:
        return None
    if inst.risk_rating > band.max_instrument_risk:
        return f"risk rating {inst.risk_rating} > band max {band.max_instrument_risk}"
    if inst.international and r.no_international:
        return "client restricts international instruments"
    if inst.illiquid and (r.no_illiquid or band.max_illiquid_weight == 0.0):
        return "client/band does not permit illiquid instruments"
    if set(inst.tags) & set(r.exclude_tags):
        return f"excluded tag(s) {sorted(set(inst.tags) & set(r.exclude_tags))}"
    if inst.id in r.exclude_ids:
        return "instrument explicitly excluded by client"
    return None


def effective_band(profile: ClientProfile, settings: PolicySettings) -> int:
    if profile.horizon_years < settings.short_horizon_years:
        return min(profile.risk_band, settings.short_horizon_max_band)
    return profile.risk_band


def build_policy(
    profile: ClientProfile,
    universe: Sequence[Instrument],
    bands: dict[int, BandConfig],
    settings: PolicySettings,
) -> InvestmentPolicy:
    if CASH_INSTRUMENT_ID in profile.restrictions.exclude_ids:
        raise InfeasiblePolicyError("cash instrument cannot be excluded")
    eb = effective_band(profile, settings)
    band = bands[eb]
    permitted = frozenset(
        i.id for i in universe if instrument_exclusion_reason(i, profile, band) is None
    )
    caps = {i.id: (i.max_weight if i.id in permitted else 0.0) for i in universe}
    withdrawal = max(0, -profile.monthly_flow_paise)
    policy = InvestmentPolicy(
        client_id=profile.client_id,
        requested_band=profile.risk_band,
        effective_band=eb,
        permitted=permitted,
        instrument_cap=caps,
        strategic=dict(band.strategic),
        class_max=dict(band.class_max),
        min_cash_weight=band.min_cash_weight,
        min_cash_buffer_paise=withdrawal * settings.withdrawal_buffer_months,
        vol_budget=band.vol_budget,
        vol_target=band.vol_budget * settings.vol_target_margin,
        drawdown_limit=band.drawdown_limit,
        max_illiquid_weight=0.0 if profile.restrictions.no_illiquid else band.max_illiquid_weight,
        max_instrument_risk=band.max_instrument_risk,
    )
    problems = feasibility_problems(policy, universe)
    if problems:
        raise InfeasiblePolicyError("; ".join(problems))
    return policy


def class_capacity(policy: InvestmentPolicy, universe: Sequence[Instrument]) -> dict[AssetClass, float]:
    """Maximum attainable weight per class = sum of permitted instrument caps."""
    capacity = {c: 0.0 for c in AssetClass}
    for inst in universe:
        capacity[inst.asset_class] += policy.instrument_cap[inst.id]
    return capacity


def feasibility_problems(policy: InvestmentPolicy, universe: Sequence[Instrument]) -> list[str]:
    """Per-client checks that a fully invested portfolio satisfying the IPS exists.

    Client restrictions may legitimately empty a class (e.g. no_illiquid removes
    REIT); the allocator then redistributes that strategic weight. The only hard
    requirement is that cash is available to absorb any remainder.
    """
    problems: list[str] = []
    if CASH_INSTRUMENT_ID not in policy.permitted:
        problems.append("cash instrument not permitted")
    if not 0.0 <= policy.min_cash_weight < 1.0:
        problems.append("min cash weight outside [0, 1)")
    return problems


def band_config_problems(
    bands: dict[int, BandConfig], universe: Sequence[Instrument]
) -> list[str]:
    """Configuration consistency: for an UNRESTRICTED client in each band, every
    asset class with a positive strategic weight must have enough permitted
    instrument capacity to hold that weight. A failure means the band table
    contradicts the instrument risk ratings."""
    problems: list[str] = []
    for b, band in sorted(bands.items()):
        capacity = {c: 0.0 for c in AssetClass}
        for inst in universe:
            ok = inst.id == CASH_INSTRUMENT_ID or (
                inst.risk_rating <= band.max_instrument_risk
                and not (inst.illiquid and band.max_illiquid_weight == 0.0)
            )
            if ok:
                capacity[inst.asset_class] += inst.max_weight
        for c in AssetClass:
            if band.strategic[c] > capacity[c] + 1e-12:
                problems.append(
                    f"band {b}: strategic {c.value}={band.strategic[c]:.2f} "
                    f"exceeds permitted capacity {capacity[c]:.2f}"
                )
    return problems
