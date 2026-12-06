"""Pre-trade compliance rules — pure functions, no agent state.

Used by the ComplianceAgent (gate) and the RiskAgent (passive-excursion detection).
The replay verifier (simulation/verifier.py) deliberately does NOT import this
module: it re-implements the checks so that a bug here cannot hide itself.

Hard rules (an order failing any of these is rejected outright)
---------------------------------------------------------------
R01 VALID        known instrument, integer qty > 0, valid side, account not frozen,
                 intent belongs to this client and day
R02 TRADEABLE    instrument has a valid price today
R03 DUPLICATE    (client, day, instrument, side) or intent_id already seen
R04 SUITABLE     BUY only in permitted instruments (selling an unsuitable holding is allowed)
R05 NO_SHORT     post-trade quantity >= 0
R06 CASH         post-trade settlement cash >= 0 (after estimated costs)
R10 LIQUIDITY    order notional <= max_adv_participation × ADV
R11 DE_RISK      in DE_RISK mode only SELLs or BUYs of the cash instrument

Limit rules (monotone-cure principle)
-------------------------------------
L07 POSITION_CAP   Σ max(0, w_i − cap_i)          (cap_i = 0 for non-permitted)
L08 CLASS_MAX      Σ max(0, w_k − class_max_k)
L09 RISK_BUDGET    max(0, σ_p − vol_budget)
L10 ILLIQUID       max(0, Σ_illiquid w_i − max_illiquid)
L12 CASH_FLOOR     max(0, min_cash_w − w_cash) + max(0, (buffer + pending) − cash_value)/NAV

Each limit has a violation amount v ≥ 0. An order passes iff for every limit:
    v_pre ≤ tol  ⇒  v_post ≤ tol           (never create a new breach)
    v_pre > tol  ⇒  v_post ≤ v_pre + tol   (never worsen an existing excursion)
So a portfolio pushed over a limit by the market can always trade back toward
compliance, but no trade can move it further out.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np

from apms.agents.messages import OrderIntent, RiskMode, Side
from apms.domain.models import CASH_INSTRUMENT_ID, ASSET_CLASSES, AssetClass, Instrument
from apms.domain.money import notional_paise
from apms.domain.policy import InvestmentPolicy
from apms.finance.costs import CostModel

LIMIT_CODES = ("L07_POSITION_CAP", "L08_CLASS_MAX", "L09_RISK_BUDGET", "L10_ILLIQUID", "L12_CASH_FLOOR")


@dataclass
class ShadowPortfolio:
    """Mutable copy of an account used to evaluate orders in sequence."""

    cash_paise: int
    positions: dict[str, int]
    pending_withdrawal_paise: int = 0


@dataclass(frozen=True)
class RuleContext:
    universe: Sequence[Instrument]
    ids: tuple[str, ...]
    policy: InvestmentPolicy
    prices: Mapping[str, float]
    tradeable: frozenset[str]
    cov_annual: np.ndarray
    daily_vol: Mapping[str, float]
    adv_paise: Mapping[str, float]
    cost_model: CostModel
    max_adv_participation: float
    tol: float = 1e-9
    risk_mode: RiskMode = RiskMode.NORMAL
    _index: dict[str, int] = field(default_factory=dict)
    _inst: dict[str, Instrument] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_index", {i: k for k, i in enumerate(self.ids)})
        object.__setattr__(self, "_inst", {i.id: i for i in self.universe})

    def instrument(self, iid: str) -> Instrument | None:
        return self._inst.get(iid)


@dataclass(frozen=True)
class Exposures:
    nav_paise: int
    weights: np.ndarray               # instrument weights aligned to ctx.ids
    class_weights: dict[AssetClass, float]
    cash_class_value_paise: int       # settlement cash + cash instrument
    illiquid_weight: float
    vol: float


def exposures(p: ShadowPortfolio, ctx: RuleContext) -> Exposures:
    mv = np.zeros(len(ctx.ids))
    for iid, q in p.positions.items():
        if q:
            mv[ctx._index[iid]] = notional_paise(q, ctx.prices[iid])
    nav = int(p.cash_paise + mv.sum())
    if nav <= 0:
        return Exposures(nav, np.zeros(len(ctx.ids)), {c: 0.0 for c in ASSET_CLASSES}, 0, 0.0, 0.0)
    w = mv / nav
    cw = {c: 0.0 for c in ASSET_CLASSES}
    illiq = 0.0
    for k, inst in enumerate(ctx.universe):
        cw[inst.asset_class] += w[k]
        if inst.illiquid:
            illiq += w[k]
    cw[AssetClass.CASH] += p.cash_paise / nav
    cash_value = int(p.cash_paise + mv[ctx._index[CASH_INSTRUMENT_ID]])
    var = float(w @ ctx.cov_annual @ w)
    return Exposures(nav, w, cw, cash_value, illiq, float(np.sqrt(max(var, 0.0))))


def limit_violations(e: Exposures, p: ShadowPortfolio, ctx: RuleContext) -> dict[str, float]:
    pol = ctx.policy
    if e.nav_paise <= 0:
        return {"L12_CASH_FLOOR": 1.0} if p.pending_withdrawal_paise > 0 else {}
    caps = np.array([pol.instrument_cap[i] for i in ctx.ids])
    v = {
        "L07_POSITION_CAP": float(np.maximum(e.weights - caps, 0.0).sum()),
        "L08_CLASS_MAX": float(sum(max(0.0, e.class_weights[c] - pol.class_max[c]) for c in ASSET_CLASSES)),
        "L09_RISK_BUDGET": max(0.0, e.vol - pol.vol_budget),
        "L10_ILLIQUID": max(0.0, e.illiquid_weight - pol.max_illiquid_weight),
        "L12_CASH_FLOOR": max(0.0, pol.min_cash_weight - e.class_weights[AssetClass.CASH])
        + max(0.0, pol.min_cash_buffer_paise + p.pending_withdrawal_paise - e.cash_class_value_paise)
        / e.nav_paise,
    }
    return v


def active_excursions(v: Mapping[str, float], tol: float) -> tuple[str, ...]:
    return tuple(k for k in LIMIT_CODES if v.get(k, 0.0) > tol)


@dataclass(frozen=True)
class Evaluation:
    approved: bool
    codes: tuple[str, ...]
    detail: str
    est_cost_paise: int = 0
    notional_paise: int = 0


def evaluate_order(
    intent: OrderIntent,
    shadow: ShadowPortfolio,
    ctx: RuleContext,
    client_id: str,
    day: int,
    frozen: bool,
    seen_keys: set,
) -> Evaluation:
    """Evaluate one intent against the shadow portfolio. On approval, MUTATES ``shadow``
    to the projected post-trade state (so the next intent is checked against it)."""
    codes: list[str] = []
    inst = ctx.instrument(intent.instrument_id)

    # R01 VALID ---------------------------------------------------------------
    if (inst is None or not isinstance(intent.qty_micro, int) or isinstance(intent.qty_micro, bool)
            or intent.qty_micro <= 0 or not isinstance(intent.side, Side) or frozen
            or intent.client_id != client_id or intent.day != day):
        return Evaluation(False, ("R01_VALID",), "malformed intent, unknown instrument or frozen account")

    # R03 DUPLICATE -----------------------------------------------------------
    key = (intent.client_id, intent.day, intent.instrument_id, intent.side)
    if key in seen_keys or ("id", intent.intent_id) in seen_keys:
        return Evaluation(False, ("R03_DUPLICATE",), "duplicate order")
    seen_keys.add(key)
    seen_keys.add(("id", intent.intent_id))

    # R02 TRADEABLE -----------------------------------------------------------
    if intent.instrument_id not in ctx.tradeable:
        return Evaluation(False, ("R02_TRADEABLE",), "no valid price today")

    price = ctx.prices[intent.instrument_id]
    notional = notional_paise(intent.qty_micro, price)
    if notional <= 0:
        return Evaluation(False, ("R01_VALID",), "order notional rounds to zero")
    adv = ctx.adv_paise[intent.instrument_id]
    cost = ctx.cost_model.cost_paise(notional, inst.half_spread_bps, adv, ctx.daily_vol[intent.instrument_id])

    # R04 SUITABLE ------------------------------------------------------------
    if intent.side is Side.BUY and intent.instrument_id not in ctx.policy.permitted:
        codes.append("R04_SUITABLE")
    # R11 DE_RISK -------------------------------------------------------------
    if ctx.risk_mode is RiskMode.DE_RISK and intent.side is Side.BUY \
            and intent.instrument_id != CASH_INSTRUMENT_ID:
        codes.append("R11_DE_RISK")
    # R10 LIQUIDITY -----------------------------------------------------------
    if notional > ctx.max_adv_participation * adv:
        codes.append("R10_LIQUIDITY")

    # Project the post-trade state --------------------------------------------
    q0 = shadow.positions.get(intent.instrument_id, 0)
    if intent.side is Side.BUY:
        new_q, new_cash = q0 + intent.qty_micro, shadow.cash_paise - notional - cost
    else:
        new_q, new_cash = q0 - intent.qty_micro, shadow.cash_paise + notional - cost
    if new_q < 0:
        codes.append("R05_NO_SHORT")
    if new_cash < 0:
        codes.append("R06_CASH")
    if codes:
        return Evaluation(False, tuple(codes), "hard rule failed", cost, notional)

    post = ShadowPortfolio(new_cash, dict(shadow.positions), shadow.pending_withdrawal_paise)
    if new_q:
        post.positions[intent.instrument_id] = new_q
    else:
        post.positions.pop(intent.instrument_id, None)

    v_pre = limit_violations(exposures(shadow, ctx), shadow, ctx)
    v_post = limit_violations(exposures(post, ctx), post, ctx)
    for k in LIMIT_CODES:
        pre, after = v_pre.get(k, 0.0), v_post.get(k, 0.0)
        if (pre <= ctx.tol and after > ctx.tol) or (pre > ctx.tol and after > pre + ctx.tol):
            codes.append(k)
    if codes:
        return Evaluation(False, tuple(codes), "limit would be breached or worsened", cost, notional)

    shadow.cash_paise, shadow.positions = post.cash_paise, post.positions
    return Evaluation(True, (), "ok", cost, notional)
